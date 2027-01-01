"""Strict past-only feature engineering for Influencer Intel quantile prediction.

Guarantee: For any post at timestamp `t`, every historical statistic is computed
strictly from posts with `published_at < t`. The static `subscriber_count_snapshot`
column is intentionally excluded from model features to prevent temporal leakage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

NUMERIC_FEATURES = [
    "creator_prior_post_count",
    "creator_prior_log_median_views",
    "creator_recent5_log_median_views",
    "creator_recent3_to_all_ratio",
    "creator_prior_cv_views",
    "creator_prior_iqr_log_views",
    "creator_prior_median_eng_rate",
    "creator_recent5_eng_rate",
    "days_since_last_post",
    "posting_cadence_30d",
    "creator_prior_niche_count",
    "creator_prior_topic_count",
    "creator_prior_format_count",
    "creator_niche_lift_ratio",
    "topic_momentum_score",
    "topic_weekly_volume_recent",
    "duration_sec_clean",
    "title_length",
    "is_tutorial_or_review",
    "month_sin",
    "month_cos",
    "day_of_week",
]

CATEGORICAL_FEATURES = ["niche", "format"]

FEATURE_COLUMNS = NUMERIC_FEATURES + CATEGORICAL_FEATURES

DEFAULT_PRIOR_MEDIAN_VIEWS = 100_000.0
DEFAULT_PRIOR_ENG_RATE = 0.045


@dataclass
class _PostRecord:
    ts_sec: float
    niche: str
    topic_tag: str
    fmt: str
    views: float
    eng_rate: float
    duration_sec: float


def _compute_features_from_history(
    target_ts: pd.Timestamp,
    target_niche: str,
    target_format: str,
    target_topic_tag: str,
    target_duration_sec: float | None,
    target_title: str,
    creator_hist: list[_PostRecord],
    niche_hist: list[_PostRecord],
    global_views_hist: list[float],
) -> tuple[dict[str, Any], float]:
    """Compute strict past-only features for a single target post from `< t` records."""
    t_sec = target_ts.timestamp()

    # Fallback baseline prior if creator has 0 prior posts
    if creator_hist:
        c_views = np.array([r.views for r in creator_hist], dtype=float)
        c_eng = np.array([r.eng_rate for r in creator_hist], dtype=float)
        prior_median_views = float(np.median(c_views))
        prior_mean_views = float(np.mean(c_views))
        prior_std_views = float(np.std(c_views))
        recent5_median = float(np.median(c_views[-5:]))
        recent3_median = float(np.median(c_views[-3:]))
        recent5_eng = float(np.median(c_eng[-5:]))
        prior_med_eng = float(np.median(c_eng))
        log_views = np.log1p(c_views)
        iqr_log = float(np.percentile(log_views, 75) - np.percentile(log_views, 25)) if len(log_views) >= 2 else 0.5
        days_since = max(0.1, (t_sec - creator_hist[-1].ts_sec) / 86400.0)
        cutoff_30d = t_sec - 30.0 * 86400.0
        cadence_30d = float(sum(1 for r in creator_hist if r.ts_sec >= cutoff_30d))
        niche_views = [r.views for r in creator_hist if r.niche == target_niche]
        topic_views = [
            r.views
            for r in creator_hist
            if (r.topic_tag == target_topic_tag and target_topic_tag) or r.niche == target_niche
        ]
        fmt_count = sum(1 for r in creator_hist if r.fmt == target_format)
        niche_lift = (float(np.median(niche_views)) + 1.0) / (prior_median_views + 1.0) if niche_views else 1.0
        c_durs = [r.duration_sec for r in creator_hist if not math.isnan(r.duration_sec)]
        fallback_dur = float(np.median(c_durs)) if c_durs else 300.0
    else:
        if niche_hist:
            prior_median_views = float(np.median([r.views for r in niche_hist]))
            prior_med_eng = float(np.median([r.eng_rate for r in niche_hist]))
        elif global_views_hist:
            prior_median_views = float(np.median(global_views_hist))
            prior_med_eng = DEFAULT_PRIOR_ENG_RATE
        else:
            prior_median_views = DEFAULT_PRIOR_MEDIAN_VIEWS
            prior_med_eng = DEFAULT_PRIOR_ENG_RATE
        prior_mean_views = prior_median_views
        prior_std_views = 0.3 * prior_median_views
        recent5_median = prior_median_views
        recent3_median = prior_median_views
        recent5_eng = prior_med_eng
        iqr_log = 0.65
        days_since = 14.0
        cadence_30d = 0.0
        niche_views = []
        topic_views = []
        fmt_count = 0
        niche_lift = 1.0
        fallback_dur = 300.0

    # Niche / Topic momentum strictly < t (trailing 28d vs preceding 56d)
    if niche_hist:
        t_28d = t_sec - 28.0 * 86400.0
        t_84d = t_sec - 84.0 * 86400.0
        recent_niche = [r.views for r in niche_hist if r.ts_sec >= t_28d]
        older_niche = [r.views for r in niche_hist if t_84d <= r.ts_sec < t_28d]
        if recent_niche and older_niche:
            topic_momentum = (float(np.median(recent_niche)) + 1.0) / (float(np.median(older_niche)) + 1.0)
        elif recent_niche:
            topic_momentum = (float(np.median(recent_niche)) + 1.0) / (float(np.median([r.views for r in niche_hist])) + 1.0)
        else:
            topic_momentum = 1.0
        weekly_vol = len(recent_niche) / 4.0
    else:
        topic_momentum = 1.0
        weekly_vol = 0.0

    dur_clean = (
        float(target_duration_sec)
        if target_duration_sec is not None and not math.isnan(float(target_duration_sec))
        else fallback_dur
    )

    month = target_ts.month
    angle = 2.0 * math.pi * (month - 1) / 12.0

    row_feats: dict[str, Any] = {
        "creator_prior_post_count": float(len(creator_hist)),
        "creator_prior_log_median_views": float(np.log1p(prior_median_views)),
        "creator_recent5_log_median_views": float(np.log1p(recent5_median)),
        "creator_recent3_to_all_ratio": float((recent3_median + 1.0) / (prior_median_views + 1.0)),
        "creator_prior_cv_views": float(prior_std_views / max(prior_mean_views, 1.0)),
        "creator_prior_iqr_log_views": float(iqr_log),
        "creator_prior_median_eng_rate": float(prior_med_eng),
        "creator_recent5_eng_rate": float(recent5_eng),
        "days_since_last_post": float(min(days_since, 180.0)),
        "posting_cadence_30d": float(cadence_30d),
        "creator_prior_niche_count": float(len(niche_views)),
        "creator_prior_topic_count": float(len(topic_views)),
        "creator_prior_format_count": float(fmt_count),
        "creator_niche_lift_ratio": float(np.clip(niche_lift, 0.25, 4.0)),
        "topic_momentum_score": float(np.clip(topic_momentum, 0.35, 3.0)),
        "topic_weekly_volume_recent": float(weekly_vol),
        "duration_sec_clean": float(np.clip(dur_clean, 10.0, 3600.0)),
        "title_length": float(len(str(target_title or ""))),
        "is_tutorial_or_review": 1.0 if target_format in ("tutorial", "review") else 0.0,
        "month_sin": float(math.sin(angle)),
        "month_cos": float(math.cos(angle)),
        "day_of_week": float(target_ts.day_of_week),
        "niche": str(target_niche),
        "format": str(target_format),
    }
    return row_feats, prior_median_views


def build_historical_feature_frame(posts_df: pd.DataFrame) -> pd.DataFrame:
    """
    Build strict past-only features for every row in `posts_df`.

    Rows sharing an identical timestamp `t` only observe posts strictly `< t`.
    Returns a DataFrame indexed identically to sorted chronological order with
    feature columns, `creator_prior_median_views`, and `target_log_lift`.
    """
    df = posts_df.copy()
    df["_orig_idx"] = df.index
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True)
    if "topic_tag" not in df.columns:
        df["topic_tag"] = df["niche"]
    if "duration_sec" not in df.columns:
        df["duration_sec"] = np.nan

    df = df.sort_values(["published_at", "post_id"]).reset_index(drop=True)

    creator_histories: dict[str, list[_PostRecord]] = {}
    niche_histories: dict[str, list[_PostRecord]] = {}
    global_views: list[float] = []

    feature_rows: list[dict[str, Any]] = []

    # Group strictly by identical timestamp so simultaneous posts never see each other
    for ts, group in df.groupby("published_at", sort=True):
        pending_updates: list[tuple[str, str, _PostRecord]] = []
        for _, row in group.iterrows():
            cid = str(row["creator_id"])
            niche = str(row["niche"])
            fmt = str(row["format"])
            topic_tag = str(row.get("topic_tag") or niche)
            dur = float(row["duration_sec"]) if pd.notna(row["duration_sec"]) else float("nan")
            title = str(row.get("title") or "") if pd.notna(row.get("title")) else ""

            c_hist = creator_histories.get(cid, [])
            n_hist = niche_histories.get(niche, [])

            feats, prior_med = _compute_features_from_history(
                target_ts=ts,
                target_niche=niche,
                target_format=fmt,
                target_topic_tag=topic_tag,
                target_duration_sec=dur,
                target_title=title,
                creator_hist=c_hist,
                niche_hist=n_hist,
                global_views_hist=global_views,
            )

            views = float(row["views"])
            likes = float(row["likes"])
            comments = float(row["comments"])
            eng_rate = (likes + comments) / max(views, 1.0)
            target_log_lift = float(np.log((views + 1.0) / (prior_med + 1.0)))

            feats["post_id"] = row["post_id"]
            feats["creator_id"] = cid
            feats["published_at"] = ts
            feats["views"] = views
            feats["likes"] = likes
            feats["comments"] = comments
            feats["engagement_total"] = likes + comments
            feats["actual_eng_rate"] = eng_rate
            feats["creator_prior_median_views"] = prior_med
            feats["target_log_lift"] = target_log_lift
            feats["_orig_idx"] = row["_orig_idx"]
            feature_rows.append(feats)

            pending_updates.append(
                (
                    cid,
                    niche,
                    _PostRecord(
                        ts_sec=ts.timestamp(),
                        niche=niche,
                        topic_tag=topic_tag,
                        fmt=fmt,
                        views=views,
                        eng_rate=eng_rate,
                        duration_sec=dur,
                    ),
                )
            )

        for cid, niche, rec in pending_updates:
            creator_histories.setdefault(cid, []).append(rec)
            niche_histories.setdefault(niche, []).append(rec)
            global_views.append(rec.views)

    out = pd.DataFrame(feature_rows).sort_values("_orig_idx").drop(columns=["_orig_idx"]).reset_index(drop=True)
    return out


def build_inference_features_for_creator(
    posts_df: pd.DataFrame,
    creator_id: str,
    target_niche: str,
    target_format: str,
    target_topic_tag: str = "",
    target_title: str = "Sponsored campaign integration",
    as_of_cutoff: pd.Timestamp | str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Build a 1-row feature frame for a creator's next campaign post strictly `<= as_of_cutoff`.

    Evaluated at `target_ts = as_of_cutoff + 1 second` so every pre-cutoff post is strictly `< target_ts`.
    """
    df = posts_df.copy()
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True)
    if as_of_cutoff is not None:
        cutoff_ts = pd.to_datetime(as_of_cutoff, utc=True)
        df = df[df["published_at"] <= cutoff_ts]
    else:
        cutoff_ts = df["published_at"].max()

    df = df.sort_values(["published_at", "post_id"])
    target_ts = cutoff_ts + pd.Timedelta(seconds=1)

    c_df = df[df["creator_id"] == creator_id]
    n_df = df[df["niche"] == target_niche]

    def _to_records(sub: pd.DataFrame) -> list[_PostRecord]:
        if sub.empty:
            return []
        epoch = pd.Timestamp("1970-01-01T00:00:00Z")
        ts_secs = (sub["published_at"] - epoch).dt.total_seconds().to_numpy(dtype=float)
        views_arr = sub["views"].to_numpy(dtype=float)
        likes_arr = sub["likes"].to_numpy(dtype=float)
        comments_arr = sub["comments"].to_numpy(dtype=float)
        niches = sub["niche"].fillna("").astype(str).tolist()
        topics = (
            sub["topic_tag"].fillna("").astype(str).tolist()
            if "topic_tag" in sub.columns
            else niches
        )
        formats = sub["format"].fillna("").astype(str).tolist()
        if "duration_sec" in sub.columns:
            durs = pd.to_numeric(sub["duration_sec"], errors="coerce").to_numpy(dtype=float)
        else:
            durs = np.full(len(sub), np.nan, dtype=float)

        recs: list[_PostRecord] = []
        for ts_s, n_s, t_s, f_s, v, lk, cm, dur in zip(
            ts_secs, niches, topics, formats, views_arr, likes_arr, comments_arr, durs
        ):
            v_f = float(v)
            eng = (float(lk) + float(cm)) / max(v_f, 1.0)
            recs.append(
                _PostRecord(
                    ts_sec=float(ts_s),
                    niche=n_s,
                    topic_tag=t_s or n_s,
                    fmt=f_s,
                    views=v_f,
                    eng_rate=eng,
                    duration_sec=float(dur),
                )
            )
        return recs

    c_hist = _to_records(c_df)
    n_hist = _to_records(n_df)
    g_views = df["views"].astype(float).tolist()

    feats, prior_med = _compute_features_from_history(
        target_ts=target_ts,
        target_niche=target_niche,
        target_format=target_format,
        target_topic_tag=target_topic_tag or target_niche,
        target_duration_sec=None,
        target_title=target_title,
        creator_hist=c_hist,
        niche_hist=n_hist,
        global_views_hist=g_views,
    )

    diag = {
        "creator_prior_median_views": prior_med,
        "creator_prior_post_count": int(feats["creator_prior_post_count"]),
        "creator_prior_niche_count": int(feats["creator_prior_niche_count"]),
        "creator_prior_topic_count": int(feats["creator_prior_topic_count"]),
        "creator_prior_median_eng_rate": float(feats["creator_prior_median_eng_rate"]),
        "creator_recent5_eng_rate": float(feats["creator_recent5_eng_rate"]),
        "creator_recent5_median_views": float(np.expm1(feats["creator_recent5_log_median_views"])),
        "creator_prior_cv_views": float(feats["creator_prior_cv_views"]),
    }
    return pd.DataFrame([feats])[FEATURE_COLUMNS], diag
