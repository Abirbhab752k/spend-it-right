"""Influencer Intel Agent: calibrated 80% prediction intervals using past-only ML."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from data_pipeline.schema import ARTIFACTS_DIR
from models.features import FEATURE_COLUMNS, build_inference_features_for_creator
from models.train_intel import enforce_monotonic_quantiles, log_lift_to_views


@dataclass
class IntelPrediction:
    creator_id: str
    pred_low_views: int
    pred_median_views: int
    pred_high_views: int
    pred_low_eng: int
    pred_median_eng: int
    pred_high_eng: int
    creator_prior_median_views: int
    creator_recent5_median_views: int
    creator_prior_post_count: int
    creator_prior_niche_count: int
    creator_prior_topic_count: int
    recent_eng_rate: float
    uncertainty_width_ratio: float
    conformal_q_hat: float


class InfluencerIntelAgent:
    """Produces split-conformal-calibrated 80% prediction ranges strictly <= CUTOFF_DATE."""

    def __init__(
        self,
        bundle_path: Path = ARTIFACTS_DIR / "intel_bundle.joblib",
        meta_path: Path = ARTIFACTS_DIR / "metadata.json",
    ) -> None:
        self.bundle = joblib.load(bundle_path)
        self.metadata: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
        self.models = self.bundle["models"]
        self.conformal_q_hat = float(self.bundle["conformal_q_hat"])
        self.eng_q80_rel_margin = float(self.bundle.get("eng_q80_rel_margin", 0.25))

    def predict_creator(
        self,
        posts_df: pd.DataFrame,
        creator_id: str,
        target_niche: str,
        target_format: str,
        target_topic_tag: str = "",
        cutoff_date: str | pd.Timestamp | None = None,
    ) -> IntelPrediction:
        cutoff = cutoff_date or self.metadata["cutoff_date"]
        X_row, diag = build_inference_features_for_creator(
            posts_df=posts_df,
            creator_id=creator_id,
            target_niche=target_niche,
            target_format=target_format,
            target_topic_tag=target_topic_tag,
            as_of_cutoff=cutoff,
        )

        q10 = np.asarray(self.models["q10"].predict(X_row[FEATURE_COLUMNS]), dtype=float)
        q50 = np.asarray(self.models["q50"].predict(X_row[FEATURE_COLUMNS]), dtype=float)
        q90 = np.asarray(self.models["q90"].predict(X_row[FEATURE_COLUMNS]), dtype=float)
        q10, q50, q90 = enforce_monotonic_quantiles(q10, q50, q90)

        cal_low_log = float(q10[0] - self.conformal_q_hat)
        cal_med_log = float(q50[0])
        cal_high_log = float(q90[0] + self.conformal_q_hat)

        prior_med = float(diag["creator_prior_median_views"])
        v_low = int(round(float(log_lift_to_views(cal_low_log, prior_med))))
        v_med = int(round(float(log_lift_to_views(cal_med_log, prior_med))))
        v_high = int(round(float(log_lift_to_views(cal_high_log, prior_med))))

        v_low = max(100, min(v_low, v_med))
        v_high = max(v_med, v_high)

        eng_rate = float(diag["creator_recent5_eng_rate"])
        e_med = int(round(v_med * eng_rate))
        e_low = max(10, int(round(v_low * eng_rate * max(0.35, 1.0 - 0.5 * self.eng_q80_rel_margin))))
        e_high = max(e_med, int(round(v_high * eng_rate * (1.0 + 0.5 * self.eng_q80_rel_margin))))

        width_ratio = float((v_high - v_low) / max(v_med, 1))

        return IntelPrediction(
            creator_id=creator_id,
            pred_low_views=v_low,
            pred_median_views=v_med,
            pred_high_views=v_high,
            pred_low_eng=e_low,
            pred_median_eng=e_med,
            pred_high_eng=e_high,
            creator_prior_median_views=int(round(prior_med)),
            creator_recent5_median_views=int(round(diag["creator_recent5_median_views"])),
            creator_prior_post_count=int(diag["creator_prior_post_count"]),
            creator_prior_niche_count=int(diag["creator_prior_niche_count"]),
            creator_prior_topic_count=int(diag["creator_prior_topic_count"]),
            recent_eng_rate=round(eng_rate, 5),
            uncertainty_width_ratio=round(width_ratio, 3),
            conformal_q_hat=round(self.conformal_q_hat, 4),
        )
