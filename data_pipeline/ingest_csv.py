"""Ingest public Kaggle CSV or Parquet post datasets into canonical Spend It Right schema."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from data_pipeline.prepare_dataset import prepare_dataset
from data_pipeline.schema import RAW_DIR, ensure_data_dirs, normalize_format, normalize_niche

COMMON_ALIASES = {
    "post_id": ["post_id", "video_id", "id", "aweme_id", "shortcode"],
    "creator_id": ["creator_id", "channel_id", "channel_title", "channel", "author", "username", "creator", "handle"],
    "published_at": ["published_at", "publish_time", "publishedat", "upload_date", "created_at", "date", "timestamp"],
    "niche": ["niche", "category", "category_name", "topic", "vertical"],
    "format": ["format", "post_type", "content_type", "video_type"],
    "title": ["title", "video_title", "headline"],
    "caption": ["caption", "description", "text", "body", "tags"],
    "views": ["views", "view_count", "play_count", "impressions"],
    "likes": ["likes", "like_count", "digg_count"],
    "comments": ["comments", "comment_count"],
    "subscriber_count_snapshot": [
        "subscriber_count_snapshot",
        "subscriber_count",
        "subscribers",
        "follower_count",
        "followers",
    ],
    "duration_sec": ["duration_sec", "duration", "length_sec"],
}


def _find_col(df: pd.DataFrame, target: str, explicit_map: dict[str, str]) -> str | None:
    if target in explicit_map and explicit_map[target] in df.columns:
        return explicit_map[target]
    lower_map = {c.lower().strip(): c for c in df.columns}
    for alias in COMMON_ALIASES.get(target, [target]):
        if alias.lower() in lower_map:
            return lower_map[alias.lower()]
    return None


def ingest_csv_or_parquet(
    input_path: Path,
    explicit_map: dict[str, str] | None = None,
    default_niche: str = "college_lifestyle",
    output_raw_path: Path | None = None,
    run_prepare: bool = True,
    cutoff_date: str | None = None,
) -> Path:
    """Normalize a public CSV/Parquet dataset to the exact canonical schema."""
    ensure_data_dirs()
    explicit_map = explicit_map or {}
    if str(input_path).endswith(".parquet"):
        raw = pd.read_parquet(input_path)
    else:
        raw = pd.read_csv(input_path)

    normalized = pd.DataFrame()
    for target in (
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
        "duration_sec",
    ):
        src = _find_col(raw, target, explicit_map)
        if src is not None:
            normalized[target] = raw[src]
        else:
            if target == "post_id":
                normalized[target] = [f"csv_post_{i + 1:06d}" for i in range(len(raw))]
            elif target == "niche":
                normalized[target] = default_niche
            elif target == "format":
                normalized[target] = "vlog"
            elif target in ("title", "caption"):
                normalized[target] = ""
            elif target in ("likes", "comments", "subscriber_count_snapshot"):
                normalized[target] = 0
            elif target == "duration_sec":
                normalized[target] = np.nan
            else:
                raise ValueError(
                    f"Could not locate required column '{target}' in {input_path}. "
                    f"Pass --map {target}=<column_name>."
                )

    normalized["niche"] = normalized["niche"].apply(normalize_niche)
    normalized["format"] = [
        normalize_format(f, d if pd.notna(d) else None)
        for f, d in zip(normalized["format"], normalized["duration_sec"])
    ]
    normalized["published_at"] = pd.to_datetime(normalized["published_at"], utc=True, errors="coerce")
    normalized = normalized.dropna(subset=["published_at", "creator_id"]).reset_index(drop=True)
    normalized["published_at"] = normalized["published_at"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    out_path = output_raw_path or (RAW_DIR / "ingested_canonical_posts.csv")
    normalized.to_csv(out_path, index=False)

    if run_prepare:
        meta = prepare_dataset(input_path=out_path, data_mode="real", cutoff_date=cutoff_date)
        print(json.dumps(meta, indent=2))
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a public Kaggle CSV/Parquet file into Spend It Right.")
    parser.add_argument("--input", type=Path, required=True, help="Path to CSV or Parquet dataset.")
    parser.add_argument("--map", action="append", default=[], help="Column overrides like target=source_col")
    parser.add_argument("--default-niche", default="college_lifestyle", help="Fallback niche if missing.")
    parser.add_argument("--cutoff-date", default=None, help="Optional ISO cutoff date override.")
    parser.add_argument("--no-prepare", action="store_true", help="Only write normalized raw CSV without preparing.")
    args = parser.parse_args()

    col_map: dict[str, str] = {}
    for item in args.map:
        if "=" in item:
            k, v = item.split("=", 1)
            col_map[k.strip()] = v.strip()

    ingest_csv_or_parquet(
        input_path=args.input,
        explicit_map=col_map,
        default_niche=args.default_niche,
        run_prepare=not args.no_prepare,
        cutoff_date=args.cutoff_date,
    )


if __name__ == "__main__":
    main()
