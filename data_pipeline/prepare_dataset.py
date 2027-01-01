"""Dataset preparation: quality gates, strict anonymization, co-view flag, cutoff, and simulated pricing."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from data_pipeline.schema import (
    CANONICAL_COLUMNS,
    COVIEW_CHANGE_DATE,
    OPTIONAL_COLUMNS,
    PRIVATE_MAP_PATH,
    PROCESSED_DIR,
    RAW_DIR,
    compute_cutoff_date,
    compute_simulated_fee_inr,
    ensure_data_dirs,
    normalize_format,
    normalize_niche,
    resolve_data_mode,
    sanitize_text,
    stable_creator_sort_key,
)


def _expand_identity_tokens(raw_id: str, extra_values: list[str]) -> set[str]:
    """Build thorough token set (handle, customUrl, title, spaced/collapsed variants) to redact."""
    tokens: set[str] = {raw_id}
    for val in extra_values:
        s = str(val or "").strip()
        if not s:
            continue
        tokens.add(s)
        clean_no_at = s.lstrip("@")
        if len(clean_no_at) >= 3:
            tokens.add(clean_no_at)
        collapsed = re.sub(r"[^A-Za-z0-9]", "", clean_no_at)
        if len(collapsed) >= 4:
            tokens.add(collapsed)
    return tokens


def prepare_dataset(
    input_path: Optional[Path] = None,
    data_mode: Optional[str] = None,
    cutoff_date: Optional[str] = None,
    cutoff_quantile: float = 0.75,
    min_posts_per_creator: int = 20,
    output_dir: Path = PROCESSED_DIR,
    private_map_path: Path = PRIVATE_MAP_PATH,
) -> dict:
    """
    Normalize, enforce >= 20 valid posts/creator (in real mode), strip real names/handles/URLs,
    flag post-2026-11-16 uploads, compute pre-cutoff simulated pricing, and save processed data.
    """
    ensure_data_dirs()
    output_dir.mkdir(parents=True, exist_ok=True)
    private_map_path.parent.mkdir(parents=True, exist_ok=True)

    resolved_mode = data_mode or resolve_data_mode("real")
    if input_path is None:
        default_yt = RAW_DIR / "youtube_public_posts.csv"
        default_csv = RAW_DIR / "ingested_canonical_posts.csv"
        if default_yt.exists():
            input_path = default_yt
        elif default_csv.exists():
            input_path = default_csv
        else:
            raise FileNotFoundError(
                f"No input dataset specified and neither {default_yt} nor {default_csv} exists."
            )

    if str(input_path).endswith(".parquet"):
        df = pd.read_parquet(input_path)
    else:
        df = pd.read_csv(input_path)

    missing = [c for c in CANONICAL_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Input dataset is missing canonical columns: {missing}")

    df = df.copy()
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["published_at", "creator_id"]).reset_index(drop=True)

    for col in ("views", "likes", "comments", "subscriber_count_snapshot"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[df["views"].notna() & (df["views"] >= 0)].reset_index(drop=True)
    for col in ("views", "likes", "comments", "subscriber_count_snapshot"):
        df[col] = df[col].fillna(0).clip(lower=0).astype(float)

    if "duration_sec" in df.columns:
        df["duration_sec"] = pd.to_numeric(df["duration_sec"], errors="coerce")
    else:
        df["duration_sec"] = np.nan

    # Enforce >= 20 valid public videos per creator on real datasets
    effective_min_posts = min_posts_per_creator if resolved_mode == "real" else 5
    counts_by_creator = df["creator_id"].astype(str).value_counts()
    eligible_raw_creators = set(counts_by_creator[counts_by_creator >= effective_min_posts].index)
    df = df[df["creator_id"].astype(str).isin(eligible_raw_creators)].reset_index(drop=True)
    if df.empty:
        raise ValueError(f"No creators satisfied >= {effective_min_posts} valid videos gate.")

    # Collect raw identity tokens to scrub from titles/captions
    raw_ids = df["creator_id"].astype(str).str.strip()
    extra_identity_cols = [
        c
        for c in (
            "creator_name",
            "channel_title",
            "channel_name",
            "custom_url",
            "handle",
            "author",
            "url",
            "channel_url",
        )
        if c in df.columns
    ]
    creator_forbidden_tokens: dict[str, set[str]] = {}
    channel_title_by_raw: dict[str, str] = {}
    for idx, raw_id in enumerate(raw_ids):
        extras = []
        for col in extra_identity_cols:
            val = df.at[idx, col]
            if pd.notna(val) and str(val).strip():
                s = str(val).strip()
                extras.append(s)
                if col in ("channel_title", "channel_name", "creator_name") and raw_id not in channel_title_by_raw:
                    channel_title_by_raw[raw_id] = s
        toks = creator_forbidden_tokens.setdefault(raw_id, set())
        toks.update(_expand_identity_tokens(raw_id, extras))

    # Deterministic anonymized mapping (Creator_001, Creator_002, ...)
    unique_raw_creators = sorted(raw_ids.unique(), key=stable_creator_sort_key)
    width = max(3, len(str(len(unique_raw_creators))))
    raw_to_anon = {raw: f"Creator_{i + 1:0{width}d}" for i, raw in enumerate(unique_raw_creators)}

    # Save private lookup ONLY in gitignored private_creator_map.json
    private_map_payload = {
        "warning": "PRIVATE MAPPING ONLY - GITIGNORED - DO NOT SHARE OR LOG",
        "data_mode": resolved_mode,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "raw_to_anonymized": raw_to_anon,
        "anonymized_to_raw": {v: k for k, v in raw_to_anon.items()},
        "anonymized_to_channel_title": {
            raw_to_anon[raw]: channel_title_by_raw[raw]
            for raw in unique_raw_creators
            if raw in channel_title_by_raw
        },
    }
    private_map_path.write_text(json.dumps(private_map_payload, indent=2), encoding="utf-8")

    # Apply anonymization and scrub text fields
    df["raw_creator_tmp"] = raw_ids
    df["creator_id"] = df["raw_creator_tmp"].map(raw_to_anon)
    df["niche"] = df["niche"].apply(normalize_niche)
    df["format"] = [
        normalize_format(fmt, dur if pd.notna(dur) else None, f"{t} {c}")
        for fmt, dur, t, c in zip(df["format"], df["duration_sec"], df["title"], df["caption"])
    ]
    df["title"] = [
        sanitize_text(t, creator_forbidden_tokens.get(rid, ()))
        for t, rid in zip(df["title"], df["raw_creator_tmp"])
    ]
    df["caption"] = [
        sanitize_text(c, creator_forbidden_tokens.get(rid, ()))
        for c, rid in zip(df["caption"], df["raw_creator_tmp"])
    ]
    if "topic_tag" in df.columns:
        df["topic_tag"] = df["topic_tag"].fillna("").astype(str).apply(lambda s: sanitize_text(s))
    else:
        df["topic_tag"] = df["niche"]

    # Flag videos published on/after 2026-11-16 (YouTube TV co-views shift)
    coview_ts = pd.to_datetime(COVIEW_CHANGE_DATE, utc=True)
    df["post_coview_change"] = df["published_at"] >= coview_ts

    # Anonymize post_id deterministically so video IDs never leak channel identity
    df = df.sort_values(["published_at", "creator_id", "post_id"]).reset_index(drop=True)
    df["post_id"] = [f"post_{i + 1:06d}" for i in range(len(df))]

    keep_cols = CANONICAL_COLUMNS + [c for c in OPTIONAL_COLUMNS if c in df.columns]
    df = df[keep_cols].copy()

    # Chronological cutoff (75% mark across posts)
    if cutoff_date:
        cutoff_ts = pd.to_datetime(cutoff_date, utc=True)
    else:
        cutoff_ts = compute_cutoff_date(df["published_at"], quantile=cutoff_quantile)

    pre_df = df[df["published_at"] <= cutoff_ts].copy()
    if pre_df.empty:
        raise ValueError("No posts exist on or before CUTOFF_DATE.")
    val_start_ts = compute_cutoff_date(pre_df["published_at"], quantile=0.73)

    # Build creator summary strictly from pre-cutoff posts + simulated pricing
    creator_rows = []
    for creator_id, cdf in df.groupby("creator_id", sort=True):
        c_pre = cdf[cdf["published_at"] <= cutoff_ts].sort_values("published_at")
        c_post = cdf[cdf["published_at"] > cutoff_ts].sort_values("published_at")
        if len(c_pre) < 3:
            continue
        pre_median_views = float(c_pre["views"].median())
        pre_mean_views = float(c_pre["views"].mean())
        pre_eng_rates = (c_pre["likes"] + c_pre["comments"]) / np.maximum(c_pre["views"], 1.0)
        pre_median_eng_rate = float(pre_eng_rates.median())
        primary_niche = str(c_pre["niche"].mode().iloc[0])
        primary_format = str(c_pre["format"].mode().iloc[0])
        sim_fee, cpm_tier, fmt_mult = compute_simulated_fee_inr(
            pre_cutoff_median_views=pre_median_views,
            niche=primary_niche,
            primary_format=primary_format,
        )
        sub_snapshot = float(c_pre["subscriber_count_snapshot"].max())
        creator_rows.append(
            {
                "creator_id": creator_id,
                "primary_niche": primary_niche,
                "primary_format": primary_format,
                "pre_cutoff_post_count": int(len(c_pre)),
                "post_cutoff_post_count": int(len(c_post)),
                "pre_cutoff_median_views": round(pre_median_views, 2),
                "pre_cutoff_mean_views": round(pre_mean_views, 2),
                "pre_cutoff_median_eng_rate": round(pre_median_eng_rate, 6),
                "subscriber_count_snapshot": int(round(sub_snapshot)),
                "simulated_fee_per_post_inr": int(sim_fee),
                "cpm_tier_inr": float(cpm_tier),
                "format_multiplier": float(fmt_mult),
                "is_simulated_price": True,
                "price_formula": "round_5000(clamp(pre_cutoff_median_views / 1000 * cpm_tier * format_mult, 15000, 450000))",
            }
        )

    creators_df = pd.DataFrame(creator_rows).sort_values("creator_id").reset_index(drop=True)
    valid_creators = set(creators_df["creator_id"])
    df = df[df["creator_id"].isin(valid_creators)].reset_index(drop=True)

    df_out = df.copy()
    df_out["published_at"] = df_out["published_at"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    posts_out_path = output_dir / "posts.csv"
    creators_out_path = output_dir / "creators.csv"
    meta_out_path = output_dir / "dataset_meta.json"

    df_out.to_csv(posts_out_path, index=False)
    creators_df.to_csv(creators_out_path, index=False)

    fetch_meta_path = RAW_DIR / "youtube_fetch_meta.json"
    yt_fetch_meta = (
        json.loads(fetch_meta_path.read_text(encoding="utf-8"))
        if resolved_mode == "real" and fetch_meta_path.exists()
        else {}
    )

    niche_split = {str(k): int(v) for k, v in df_out["niche"].value_counts().items()}
    format_split = {str(k): int(v) for k, v in df_out["format"].value_counts().items()}
    date_min = df["published_at"].min().strftime("%Y-%m-%d")
    date_max = df["published_at"].max().strftime("%Y-%m-%d")

    meta = {
        "data_mode": resolved_mode,
        "is_bootstrap": resolved_mode == "bootstrap",
        "source": yt_fetch_meta.get("source", "Bootstrap fixture" if resolved_mode == "bootstrap" else "CSV ingestion"),
        "fetched_at": yt_fetch_meta.get("fetched_at"),
        "api_calls_used": yt_fetch_meta.get("api_calls_used"),
        "cutoff_date": cutoff_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "val_start_date": val_start_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date_span": {"start": date_min, "end": date_max},
        "coview_change_date": "2026-11-16",
        "post_coview_change_count": int(df["post_coview_change"].sum()),
        "total_posts": int(len(df_out)),
        "pre_cutoff_posts": int((df["published_at"] <= cutoff_ts).sum()),
        "post_cutoff_posts": int((df["published_at"] > cutoff_ts).sum()),
        "total_creators": int(len(creators_df)),
        "niches": sorted(df_out["niche"].unique().tolist()),
        "niche_split": niche_split,
        "format_split": format_split,
        "is_simulated_price": True,
        "static_snapshot_caveat": (
            "subscriber_count_snapshot is a point-in-time snapshot from data collection, "
            "NOT a historical time series. It is excluded from the primary ML model to avoid "
            "temporal leakage and used only as a naive benchmark for the 'Most-Followed' baseline."
        ),
        "anonymized": True,
        "private_map_location": str(private_map_path.relative_to(private_map_path.parent.parent)),
        "prepared_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_out_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare and anonymize public creator post data.")
    parser.add_argument("--input", type=Path, default=None, help="Canonical CSV or Parquet path.")
    parser.add_argument("--data-mode", default=None, choices=["real", "bootstrap"], help="Dataset mode flag.")
    parser.add_argument("--cutoff-date", default=None, help="Optional ISO cutoff date override.")
    parser.add_argument("--cutoff-quantile", type=float, default=0.75, help="Chronological cutoff quantile.")
    args = parser.parse_args()

    meta = prepare_dataset(
        input_path=args.input,
        data_mode=args.data_mode,
        cutoff_date=args.cutoff_date,
        cutoff_quantile=args.cutoff_quantile,
    )
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
