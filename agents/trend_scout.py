"""Trend Scout Agent: aggregates weekly post metrics <= CUTOFF_DATE and forecasts momentum."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class TopicTrend:
    topic_key: str
    kind: str  # "niche" or "topic_tag"
    label: str  # "Rising" | "Stable" | "Cooling"
    forecast_growth_pct: float
    momentum_score: float
    trend_multiplier: float
    recent_4w_median_views: float
    prior_8w_median_views: float
    weekly_post_volume: float
    median_eng_rate: float


def _exponential_smoothing_and_slope(weekly_series: pd.Series, alpha: float = 0.35) -> tuple[float, float]:
    """Compute exponentially smoothed forecast growth % and normalized slope over recent weeks."""
    vals = weekly_series.dropna().to_numpy(dtype=float)
    if len(vals) < 3:
        return 0.0, 0.0

    # Simple exponential smoothing
    smoothed = [vals[0]]
    for v in vals[1:]:
        smoothed.append(alpha * v + (1.0 - alpha) * smoothed[-1])
    smoothed_arr = np.array(smoothed, dtype=float)

    # Recent window slope (last up to 10 weeks)
    recent = smoothed_arr[-min(10, len(smoothed_arr)) :]
    x = np.arange(len(recent), dtype=float)
    if len(recent) >= 2 and np.std(x) > 0:
        slope = float(np.polyfit(x, recent, 1)[0])
    else:
        slope = 0.0

    # Compare last 4 weeks smoothed vs preceding window
    if len(vals) >= 8:
        recent_4 = float(np.median(vals[-4:]))
        prior_8 = float(np.median(vals[-12:-4])) if len(vals) >= 12 else float(np.median(vals[:-4]))
    else:
        mid = len(vals) // 2
        recent_4 = float(np.median(vals[mid:]))
        prior_8 = float(np.median(vals[:mid]))

    ratio_growth = ((recent_4 + 1.0) / (prior_8 + 1.0) - 1.0) * 100.0
    slope_4w_pct = (4.0 * slope / max(float(np.mean(recent)), 1.0)) * 100.0
    blended_growth = 0.65 * ratio_growth + 0.35 * slope_4w_pct
    return float(np.clip(blended_growth, -45.0, 55.0)), float(slope_4w_pct)


def _classify_trend(growth_pct: float) -> tuple[str, float, float]:
    if growth_pct >= 5.0:
        label = "Rising"
    elif growth_pct <= -5.0:
        label = "Cooling"
    else:
        label = "Stable"
    momentum_score = float(np.clip(0.50 + growth_pct / 60.0, 0.08, 0.95))
    multiplier = float(np.clip(1.0 + growth_pct / 150.0, 0.76, 1.24))
    return label, round(momentum_score, 4), round(multiplier, 4)


class TrendScoutAgent:
    """Computes weekly pre-cutoff topic trajectories and matches creators/campaigns to trends."""

    def __init__(self, posts_df: pd.DataFrame, cutoff_date: str | pd.Timestamp) -> None:
        df = posts_df.copy()
        df["published_at"] = pd.to_datetime(df["published_at"], utc=True)
        self.cutoff_ts = pd.to_datetime(cutoff_date, utc=True)
        self.pre_df = df[df["published_at"] <= self.cutoff_ts].copy()
        if "topic_tag" not in self.pre_df.columns:
            self.pre_df["topic_tag"] = self.pre_df["niche"]
        self.pre_df["eng_rate"] = (self.pre_df["likes"] + self.pre_df["comments"]) / np.maximum(
            self.pre_df["views"], 1.0
        )
        self.niche_trends: dict[str, TopicTrend] = {}
        self.topic_trends: dict[str, TopicTrend] = {}
        self._fit()

    def _fit_group(self, col: str, kind: str) -> dict[str, TopicTrend]:
        trends: dict[str, TopicTrend] = {}
        for key, g in self.pre_df.groupby(col):
            g_sorted = g.sort_values("published_at").set_index("published_at")
            weekly_views = g_sorted["views"].resample("7D").median().ffill()
            weekly_counts = g_sorted["post_id"].resample("7D").count()
            growth_pct, _ = _exponential_smoothing_and_slope(weekly_views)
            label, mom_score, mult = _classify_trend(growth_pct)

            vals = weekly_views.dropna().to_numpy(dtype=float)
            recent_4 = float(np.median(vals[-4:])) if len(vals) >= 4 else float(np.median(vals))
            prior_8 = (
                float(np.median(vals[-12:-4]))
                if len(vals) >= 12
                else (float(np.median(vals[:-4])) if len(vals) > 4 else recent_4)
            )

            trends[str(key)] = TopicTrend(
                topic_key=str(key),
                kind=kind,
                label=label,
                forecast_growth_pct=round(growth_pct, 1),
                momentum_score=mom_score,
                trend_multiplier=mult,
                recent_4w_median_views=round(recent_4, 1),
                prior_8w_median_views=round(prior_8, 1),
                weekly_post_volume=round(float(weekly_counts.tail(4).mean()) if len(weekly_counts) else 0.0, 2),
                median_eng_rate=round(float(g["eng_rate"].median()), 5),
            )
        return trends

    def _fit(self) -> None:
        self.niche_trends = self._fit_group("niche", "niche")
        self.topic_trends = self._fit_group("topic_tag", "topic_tag")

    def get_niche_summary(self) -> list[dict[str, Any]]:
        return [vars(t) for t in sorted(self.niche_trends.values(), key=lambda x: -x.forecast_growth_pct)]

    def get_topic_summary(self) -> list[dict[str, Any]]:
        return [vars(t) for t in sorted(self.topic_trends.values(), key=lambda x: -x.forecast_growth_pct)]

    def assess_creator_trend(self, creator_id: str, primary_niche: str) -> TopicTrend:
        """Assess momentum for a creator's recent pre-cutoff content topic & niche."""
        c_pre = self.pre_df[self.pre_df["creator_id"] == creator_id].sort_values("published_at")
        if not c_pre.empty:
            recent_topic = str(c_pre.tail(6)["topic_tag"].mode().iloc[0])
            if recent_topic in self.topic_trends and len(self.pre_df[self.pre_df["topic_tag"] == recent_topic]) >= 12:
                return self.topic_trends[recent_topic]
        return self.niche_trends.get(
            primary_niche,
            TopicTrend(
                topic_key=primary_niche,
                kind="niche",
                label="Stable",
                forecast_growth_pct=0.0,
                momentum_score=0.5,
                trend_multiplier=1.0,
                recent_4w_median_views=100_000.0,
                prior_8w_median_views=100_000.0,
                weekly_post_volume=1.0,
                median_eng_rate=0.045,
            ),
        )
