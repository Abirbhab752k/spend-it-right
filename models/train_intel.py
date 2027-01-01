"""Train quantile HistGradientBoostingRegressor models + split conformal calibration."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

from data_pipeline.schema import ARTIFACTS_DIR, PROCESSED_DIR, ensure_data_dirs
from models.features import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    NUMERIC_FEATURES,
    build_historical_feature_frame,
)


def _make_quantile_pipeline(alpha: float, random_state: int = 42) -> Pipeline:
    """Create scikit-learn quantile pipeline without native OpenMP dependency."""
    pre = ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUMERIC_FEATURES),
            (
                "cat",
                OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1),
                CATEGORICAL_FEATURES,
            ),
        ],
        remainder="drop",
    )
    model = HistGradientBoostingRegressor(
        loss="quantile",
        quantile=alpha,
        learning_rate=0.05,
        max_iter=220,
        max_depth=4,
        min_samples_leaf=12,
        l2_regularization=1.0,
        random_state=random_state,
    )
    return Pipeline([("prep", pre), ("reg", model)])


def enforce_monotonic_quantiles(
    q10: np.ndarray, q50: np.ndarray, q90: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sort quantile predictions per row to avoid quantile crossing."""
    stacked = np.vstack([q10, q50, q90])
    stacked.sort(axis=0)
    return stacked[0], stacked[1], stacked[2]


def log_lift_to_views(log_lift: np.ndarray | float, prior_median_views: np.ndarray | float) -> np.ndarray | float:
    """Exact inverse transform of y = log((views + 1) / (prior_median + 1))."""
    clipped = np.clip(log_lift, -3.5, 3.5)
    raw = (np.asarray(prior_median_views, dtype=float) + 1.0) * np.exp(clipped) - 1.0
    return np.maximum(0.0, raw)


def train_and_calibrate(
    posts_path: Path = PROCESSED_DIR / "posts.csv",
    meta_path: Path = PROCESSED_DIR / "dataset_meta.json",
    artifacts_dir: Path = ARTIFACTS_DIR,
) -> dict[str, Any]:
    """Train q10/q50/q90 models on oldest slice, conformal-calibrate on validation slice."""
    ensure_data_dirs()
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    posts_df = pd.read_csv(posts_path)
    dataset_meta = json.loads(meta_path.read_text(encoding="utf-8"))

    cutoff_ts = pd.to_datetime(dataset_meta["cutoff_date"], utc=True)
    val_start_ts = pd.to_datetime(dataset_meta["val_start_date"], utc=True)

    feat_df = build_historical_feature_frame(posts_df)
    feat_df["published_at"] = pd.to_datetime(feat_df["published_at"], utc=True)

    # Require >= 2 prior posts in training/calibration so lift targets are well-defined
    train_mask = (feat_df["published_at"] <= val_start_ts) & (feat_df["creator_prior_post_count"] >= 2)
    val_mask = (feat_df["published_at"] > val_start_ts) & (feat_df["published_at"] <= cutoff_ts) & (
        feat_df["creator_prior_post_count"] >= 2
    )
    test_mask = feat_df["published_at"] > cutoff_ts

    train_df = feat_df[train_mask].reset_index(drop=True)
    val_df = feat_df[val_mask].reset_index(drop=True)
    test_df = feat_df[test_mask].reset_index(drop=True)

    if len(train_df) < 30 or len(val_df) < 15:
        raise ValueError(
            f"Insufficient temporal rows for training/calibration: train={len(train_df)}, val={len(val_df)}."
        )

    X_train = train_df[FEATURE_COLUMNS]
    y_train = train_df["target_log_lift"].to_numpy(dtype=float)

    X_val = val_df[FEATURE_COLUMNS]
    y_val = val_df["target_log_lift"].to_numpy(dtype=float)

    models = {
        "q10": _make_quantile_pipeline(0.10),
        "q50": _make_quantile_pipeline(0.50),
        "q90": _make_quantile_pipeline(0.90),
    }
    for m in models.values():
        m.fit(X_train, y_train)

    val_q10 = models["q10"].predict(X_val)
    val_q50 = models["q50"].predict(X_val)
    val_q90 = models["q90"].predict(X_val)
    val_q10, val_q50, val_q90 = enforce_monotonic_quantiles(val_q10, val_q50, val_q90)

    # Split Conformalized Quantile Regression (CQR) for 80% target coverage (alpha=0.20)
    nonconformity = np.maximum(val_q10 - y_val, y_val - val_q90)
    n_cal = len(nonconformity)
    cal_level = min(1.0, float(np.ceil((n_cal + 1) * 0.80) / n_cal))
    conformal_q_hat = float(np.quantile(nonconformity, cal_level, method="higher" if hasattr(np, "quantile") else "linear"))

    val_low_cal = val_q10 - conformal_q_hat
    val_high_cal = val_q90 + conformal_q_hat
    val_cov = float(np.mean((y_val >= val_low_cal) & (y_val <= val_high_cal)))

    # Engagement rate conformal spread computed strictly from pre-cutoff validation residuals
    val_eng_actual = val_df["actual_eng_rate"].to_numpy(dtype=float)
    val_eng_pred = val_df["creator_recent5_eng_rate"].to_numpy(dtype=float)
    eng_rel_err = np.abs(val_eng_actual - val_eng_pred) / np.maximum(val_eng_pred, 0.005)
    eng_q80_rel_margin = float(np.clip(np.quantile(eng_rel_err, 0.80), 0.12, 0.65))

    bundle = {
        "models": models,
        "feature_columns": FEATURE_COLUMNS,
        "conformal_q_hat": conformal_q_hat,
        "eng_q80_rel_margin": eng_q80_rel_margin,
        "target_coverage": 0.80,
    }
    bundle_path = artifacts_dir / "intel_bundle.joblib"
    joblib.dump(bundle, bundle_path)

    metadata = {
        "model_type": "HistGradientBoostingRegressor(loss='quantile')",
        "quantiles": [0.10, 0.50, 0.90],
        "conformal_method": "split_cqr_80pct",
        "conformal_q_hat": round(conformal_q_hat, 6),
        "eng_q80_rel_margin": round(eng_q80_rel_margin, 6),
        "val_empirical_coverage": round(val_cov, 4),
        "data_mode": dataset_meta["data_mode"],
        "is_bootstrap": dataset_meta["is_bootstrap"],
        "cutoff_date": dataset_meta["cutoff_date"],
        "val_start_date": dataset_meta["val_start_date"],
        "train_rows": int(len(train_df)),
        "val_rows": int(len(val_df)),
        "test_rows": int(len(test_df)),
        "feature_count": len(FEATURE_COLUMNS),
        "static_snapshot_caveat": dataset_meta.get("static_snapshot_caveat", ""),
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_out = artifacts_dir / "metadata.json"
    meta_out.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main() -> None:
    meta = train_and_calibrate()
    print("Trained and conformal-calibrated Influencer Intel:")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
