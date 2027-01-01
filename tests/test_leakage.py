"""Tests verifying strict past-only features, simultaneous timestamp isolation, and anonymization."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from data_pipeline.schema import PRIVATE_MAP_PATH, PROCESSED_DIR
from models.features import FEATURE_COLUMNS, build_historical_feature_frame


def test_no_future_timestamp_leakage() -> None:
    posts_df = pd.read_csv(PROCESSED_DIR / "posts.csv")
    ts = pd.to_datetime(posts_df["published_at"], utc=True)
    midpoint = ts.quantile(0.6)

    baseline = build_historical_feature_frame(posts_df)

    # Mutate all posts >= midpoint with extreme views, likes, comments, and durations
    mutated = posts_df.copy()
    mask_future = pd.to_datetime(mutated["published_at"], utc=True) >= midpoint
    assert mask_future.sum() > 10
    mutated.loc[mask_future, "views"] = 999_999_999.0
    mutated.loc[mask_future, "likes"] = 50_000_000.0
    mutated.loc[mask_future, "comments"] = 5_000_000.0
    mutated.loc[mask_future, "duration_sec"] = 3500.0

    perturbed = build_historical_feature_frame(mutated)

    # Every row strictly BEFORE midpoint must remain bit-for-bit identical
    pre_mask = pd.to_datetime(baseline["published_at"], utc=True) < midpoint
    assert pre_mask.sum() > 50

    num_cols = [c for c in FEATURE_COLUMNS if c not in ("niche", "format")]
    np.testing.assert_allclose(
        baseline.loc[pre_mask, num_cols].to_numpy(dtype=float),
        perturbed.loc[pre_mask, num_cols].to_numpy(dtype=float),
        rtol=0.0,
        atol=0.0,
    )


def test_simultaneous_posts_do_not_leak_into_each_other() -> None:
    same_ts = "2026-08-01T12:00:00Z"
    df = pd.DataFrame(
        [
            {
                "post_id": "p1",
                "creator_id": "Creator_001",
                "published_at": "2026-07-01T12:00:00Z",
                "niche": "skincare_beauty",
                "format": "short",
                "title": "Prior post",
                "caption": "Prior",
                "views": 100_000,
                "likes": 5_000,
                "comments": 400,
                "subscriber_count_snapshot": 200_000,
            },
            {
                "post_id": "p2",
                "creator_id": "Creator_001",
                "published_at": same_ts,
                "niche": "skincare_beauty",
                "format": "short",
                "title": "Same timestamp A",
                "caption": "A",
                "views": 120_000,
                "likes": 6_000,
                "comments": 500,
                "subscriber_count_snapshot": 200_000,
            },
            {
                "post_id": "p3",
                "creator_id": "Creator_001",
                "published_at": same_ts,
                "niche": "skincare_beauty",
                "format": "short",
                "title": "Same timestamp B",
                "caption": "B",
                "views": 9_999_999,
                "likes": 999_999,
                "comments": 99_999,
                "subscriber_count_snapshot": 200_000,
            },
        ]
    )
    feats = build_historical_feature_frame(df)
    p2_row = feats[feats["post_id"] == "p2"].iloc[0]
    p3_row = feats[feats["post_id"] == "p3"].iloc[0]

    # Neither p2 nor p3 may count the other in prior post count or median views
    assert p2_row["creator_prior_post_count"] == 1.0
    assert p3_row["creator_prior_post_count"] == 1.0
    assert np.isclose(p2_row["creator_prior_median_views"], 100_000.0)
    assert np.isclose(p3_row["creator_prior_median_views"], 100_000.0)


def test_static_subscriber_snapshot_excluded_from_ml_features() -> None:
    assert "subscriber_count_snapshot" not in FEATURE_COLUMNS
    assert "views" not in FEATURE_COLUMNS
    assert "likes" not in FEATURE_COLUMNS
    assert "comments" not in FEATURE_COLUMNS


def test_strict_anonymization_no_raw_names_in_processed_outputs() -> None:
    assert PRIVATE_MAP_PATH.exists()
    private_map = json.loads(PRIVATE_MAP_PATH.read_text(encoding="utf-8"))
    raw_ids = list(private_map["raw_to_anonymized"].keys())
    posts_text = (PROCESSED_DIR / "posts.csv").read_text(encoding="utf-8")
    creators_text = (PROCESSED_DIR / "creators.csv").read_text(encoding="utf-8")

    for raw in raw_ids:
        assert raw not in posts_text
        assert raw not in creators_text
