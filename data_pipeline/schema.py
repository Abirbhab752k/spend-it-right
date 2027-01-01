"""Canonical schema, anonymization helpers, simulated CPM pricing, and path config."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

# Directory layout
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
BOOTSTRAP_DIR = DATA_DIR / "bootstrap"
PRIVATE_MAP_PATH = DATA_DIR / "private_creator_map.json"
ARTIFACTS_DIR = BASE_DIR / "models" / "artifacts"
REPORTS_DIR = BASE_DIR / "reports"
CHARTS_DIR = REPORTS_DIR / "charts"

CANONICAL_COLUMNS = [
    "post_id",
    "creator_id",
    "published_at",
    "niche",
    "format",
    "title",
    "caption",
    "views",
    "likes",
    "comments",
    "subscriber_count_snapshot",
]

OPTIONAL_COLUMNS = [
    "duration_sec",
    "topic_tag",
    "post_coview_change",
]

COVIEW_CHANGE_DATE = "2026-11-16T00:00:00Z"

# Transparent Simulated Sponsorship Pricing Configuration (INR per 1,000 pre-cutoff median views)
NICHE_CPM_INR: dict[str, float] = {
    "personal_finance": 720.0,
    "finance": 720.0,
    "tech_gadgets": 650.0,
    "tech": 650.0,
    "skincare_beauty": 580.0,
    "fitness_wellness": 500.0,
    "fitness": 500.0,
    "college_lifestyle": 480.0,
}
DEFAULT_CPM_INR = 540.0

FORMAT_MULTIPLIER: dict[str, float] = {
    "long_form": 1.25,
    "tutorial": 1.15,
    "review": 1.15,
    "vlog": 1.00,
    "short": 0.75,
    "reel": 0.75,
}
DEFAULT_FORMAT_MULTIPLIER = 1.00

PRICE_ROUND_STEP_INR = 5000
MIN_SIMULATED_FEE_INR = 15000
MAX_SIMULATED_FEE_INR = 450000

_URL_PATTERN = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_HANDLE_PATTERN = re.compile(r"@[A-Za-z0-9_.-]+")


def ensure_data_dirs() -> None:
    """Create standard data, artifact, and report directories."""
    for d in (DATA_DIR, RAW_DIR, PROCESSED_DIR, BOOTSTRAP_DIR, ARTIFACTS_DIR, REPORTS_DIR, CHARTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def sanitize_text(text: object, forbidden_tokens: Iterable[str] = ()) -> str:
    """Strip URLs, @handles, and any known raw creator names/IDs/customUrls from text."""
    if text is None or (isinstance(text, float) and np.isnan(text)):
        return ""
    cleaned = str(text)
    cleaned = _URL_PATTERN.sub("[link_removed]", cleaned)
    cleaned = _HANDLE_PATTERN.sub("@creator", cleaned)
    # Sort longer tokens first so multi-word channel names redact before short substrings
    sorted_tokens = sorted({str(t).strip() for t in forbidden_tokens if len(str(t).strip()) >= 3}, key=len, reverse=True)
    for tok in sorted_tokens:
        cleaned = re.sub(re.escape(tok), "[creator]", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_niche(raw_niche: object) -> str:
    """Normalize niche labels into the 5 canonical categories."""
    val = str(raw_niche or "college_lifestyle").strip().lower().replace(" ", "_").replace("-", "_")
    mapping = {
        "skincare": "skincare_beauty",
        "beauty": "skincare_beauty",
        "skincare_and_beauty": "skincare_beauty",
        "skincare_beauty": "skincare_beauty",
        "cosmetics": "skincare_beauty",
        "college": "college_lifestyle",
        "lifestyle": "college_lifestyle",
        "college_lifestyle": "college_lifestyle",
        "student": "college_lifestyle",
        "technology": "tech_gadgets",
        "tech": "tech_gadgets",
        "gadgets": "tech_gadgets",
        "tech_gadgets": "tech_gadgets",
        "fitness": "fitness_wellness",
        "fitness_wellness": "fitness_wellness",
        "health": "fitness_wellness",
        "workout": "fitness_wellness",
        "finance": "personal_finance",
        "personal_finance": "personal_finance",
        "investing": "personal_finance",
    }
    return mapping.get(val, val if val else "college_lifestyle")


def normalize_format(raw_format: object, duration_sec: float | None = None, text_hint: str = "") -> str:
    """Normalize video/post format string (`short` if <=180s or #shorts, `long_form` if >180s)."""
    hint_low = (text_hint or "").lower()
    if "#shorts" in hint_low or "#short" in hint_low:
        return "short"

    val = str(raw_format or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "shorts": "short",
        "short": "short",
        "reel": "reel",
        "reels": "reel",
        "tutorial": "tutorial",
        "howto": "tutorial",
        "how_to": "tutorial",
        "review": "review",
        "vlog": "vlog",
        "long": "long_form",
        "longform": "long_form",
        "long_form": "long_form",
    }
    if val in aliases:
        return aliases[val]
    if duration_sec is not None and not np.isnan(duration_sec):
        return "short" if duration_sec <= 180 else "long_form"
    return "long_form"


def compute_simulated_fee_inr(
    pre_cutoff_median_views: float,
    niche: str,
    primary_format: str = "vlog",
) -> tuple[int, float, float]:
    """
    Compute deterministic simulated creator fee in INR from pre-cutoff median views.

    Returns (fee_inr, cpm_tier_inr, format_multiplier).
    Always labeled `is_simulated_price: True` in downstream schemas.
    """
    cpm = NICHE_CPM_INR.get(normalize_niche(niche), DEFAULT_CPM_INR)
    fmt_mult = FORMAT_MULTIPLIER.get(normalize_format(primary_format), DEFAULT_FORMAT_MULTIPLIER)
    raw_fee = (max(float(pre_cutoff_median_views), 0.0) / 1000.0) * cpm * fmt_mult
    rounded = int(round(raw_fee / PRICE_ROUND_STEP_INR) * PRICE_ROUND_STEP_INR)
    clamped = max(MIN_SIMULATED_FEE_INR, min(MAX_SIMULATED_FEE_INR, rounded))
    return clamped, cpm, fmt_mult


def compute_cutoff_date(timestamps: pd.Series, quantile: float = 0.75) -> pd.Timestamp:
    """Compute the chronological cutoff timestamp (default 75th percentile)."""
    ts = pd.to_datetime(timestamps, utc=True).sort_values()
    if ts.empty:
        raise ValueError("Cannot compute cutoff date on empty timestamps.")
    idx = int(np.floor((len(ts) - 1) * quantile))
    return ts.iloc[idx]


def stable_creator_sort_key(raw_id: str) -> str:
    """Deterministic ordering hash so anonymization IDs do not expose raw name order."""
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()


def resolve_data_mode(default: str = "bootstrap") -> str:
    """Read DATA_MODE from environment."""
    return os.getenv("DATA_MODE", default).strip().lower() or default


def format_in(amount: int | float) -> str:
    """Format integer amount in Indian numbering style without currency symbol (e.g., 10,52,935)."""
    val = int(round(amount))
    sign = "-" if val < 0 else ""
    s = str(abs(val))
    if len(s) <= 3:
        return f"{sign}{s}"
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return f"{sign}{','.join(reversed(groups))},{last3}"


def format_inr(amount: int | float) -> str:
    """Format integer amount in Indian numbering style with ₹ prefix (e.g., ₹10,00,000)."""
    formatted = format_in(amount)
    if formatted.startswith("-"):
        return f"-₹{formatted[1:]}"
    return f"₹{formatted}"
