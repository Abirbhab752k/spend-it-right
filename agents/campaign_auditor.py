"""Campaign Auditor Agent: neutral anomaly checks + TF-IDF brand fit & safety screening."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DEFAULT_SAFETY_AVOID_KEYWORDS = [
    "skin whitening",
    "bleach cream",
    "fairness cream",
    "steroid",
    "betting",
    "gambling",
    "casino",
    "crypto pump",
]

NICHE_AFFINITY_MAP: dict[str, set[str]] = {
    "skincare_beauty": {"skincare_beauty", "college_lifestyle"},
    "college_lifestyle": {
        "college_lifestyle",
        "skincare_beauty",
        "tech_gadgets",
        "tech",
        "personal_finance",
        "finance",
        "fitness_wellness",
        "fitness",
    },
    "tech_gadgets": {"tech_gadgets", "tech", "college_lifestyle", "personal_finance", "finance"},
    "tech": {"tech", "tech_gadgets", "college_lifestyle", "personal_finance", "finance"},
    "personal_finance": {"personal_finance", "finance", "college_lifestyle", "tech_gadgets", "tech"},
    "finance": {"finance", "personal_finance", "college_lifestyle", "tech_gadgets", "tech"},
    "fitness_wellness": {"fitness_wellness", "fitness", "college_lifestyle", "skincare_beauty"},
    "fitness": {"fitness", "fitness_wellness", "college_lifestyle", "skincare_beauty"},
}


@dataclass
class AuditReport:
    creator_id: str
    audit_status: str  # "clear" | "check" | "high_caution"
    audit_flags: list[str] = field(default_factory=list)
    eng_peer_ratio: float = 1.0
    view_spike_ratio: float = 1.0
    isolation_anomaly: bool = False
    brand_fit_score: float = 0.5
    matched_themes: list[str] = field(default_factory=list)
    off_brand_flags: list[str] = field(default_factory=list)


class CampaignAuditorAgent:
    """Runs IsolationForest + MAD robust z-scores and TF-IDF brand-fit scoring strictly <= CUTOFF_DATE."""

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
        self.pre_df["comment_like_ratio"] = self.pre_df["comments"] / np.maximum(self.pre_df["likes"], 1.0)

        self._creator_stats: dict[str, dict[str, Any]] = {}
        self._creator_docs: dict[str, str] = {}
        self._tfidf = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", min_df=1)
        self._doc_matrix = None
        self._creator_ids: list[str] = []
        self._fit()

    def _fit(self) -> None:
        # Niche peer medians & MADs
        niche_med_eng = self.pre_df.groupby("niche")["eng_rate"].median().to_dict()
        niche_med_cl = self.pre_df.groupby("niche")["comment_like_ratio"].median().to_dict()
        niche_mad_cl = (
            self.pre_df.groupby("niche")["comment_like_ratio"]
            .apply(lambda s: float(np.median(np.abs(s - np.median(s)))) + 1e-4)
            .to_dict()
        )

        feature_rows = []
        creator_ids = sorted(self.pre_df["creator_id"].unique())
        self._creator_ids = creator_ids

        docs = []
        for cid in creator_ids:
            cdf = self.pre_df[self.pre_df["creator_id"] == cid].sort_values("published_at")
            primary_niche = str(cdf["niche"].mode().iloc[0])
            peer_eng = float(niche_med_eng.get(primary_niche, 0.045))
            peer_cl = float(niche_med_cl.get(primary_niche, 0.08))
            mad_cl = float(niche_mad_cl.get(primary_niche, 0.02))

            recent = cdf.tail(4)
            med_views = float(cdf["views"].median())
            recent_eng = float(recent["eng_rate"].median())
            recent_max_views = float(recent["views"].max())
            recent_cl = float(recent["comment_like_ratio"].median())

            eng_peer_ratio = recent_eng / max(peer_eng, 0.005)
            view_spike_ratio = recent_max_views / max(med_views, 1.0)
            cl_robust_z = abs(recent_cl - peer_cl) / max(1.4826 * mad_cl, 0.01)

            anomalous_eng_posts = int((recent["eng_rate"] > 2.6 * peer_eng).sum())
            anomalous_spike_posts = int((recent["views"] > 3.2 * med_views).sum())

            feature_rows.append([np.log1p(eng_peer_ratio), np.log1p(view_spike_ratio), cl_robust_z])
            self._creator_stats[cid] = {
                "primary_niche": primary_niche,
                "eng_peer_ratio": round(eng_peer_ratio, 2),
                "view_spike_ratio": round(view_spike_ratio, 2),
                "cl_robust_z": round(cl_robust_z, 2),
                "anomalous_eng_posts": anomalous_eng_posts,
                "anomalous_spike_posts": anomalous_spike_posts,
                "topics": sorted(cdf["topic_tag"].fillna("").astype(str).unique().tolist()),
                "niches": sorted(cdf["niche"].fillna("").astype(str).unique().tolist()),
            }

            doc_parts = (
                cdf["niche"].fillna("").astype(str).tolist()
                + cdf["topic_tag"].fillna("").astype(str).str.replace("_", " ").tolist()
                + cdf["title"].fillna("").astype(str).tolist()
                + cdf["caption"].fillna("").astype(str).tolist()
            )
            doc_text = " ".join(str(p) for p in doc_parts if pd.notna(p))
            self._creator_docs[cid] = doc_text.lower()
            docs.append(doc_text.lower())

        X = np.asarray(feature_rows, dtype=float)
        if len(X) >= 5:
            iso = IsolationForest(contamination=0.14, random_state=42)
            preds = iso.fit_predict(X)
        else:
            preds = np.ones(len(X))

        for cid, pred in zip(creator_ids, preds):
            self._creator_stats[cid]["isolation_anomaly"] = bool(pred == -1)

        if docs:
            self._doc_matrix = self._tfidf.fit_transform(docs)

    def audit_creator(
        self,
        creator_id: str,
        product: str,
        target_audience: str,
        inferred_topics: list[str],
        avoid_topics: list[str],
    ) -> AuditReport:
        stats = self._creator_stats[creator_id]
        doc = self._creator_docs.get(creator_id, "")
        flags: list[str] = []

        eng_ratio = float(stats["eng_peer_ratio"])
        spike_ratio = float(stats["view_spike_ratio"])
        cl_z = float(stats["cl_robust_z"])
        n_eng_anom = int(stats["anomalous_eng_posts"])
        n_spike_anom = int(stats["anomalous_spike_posts"])
        iso_anom = bool(stats["isolation_anomaly"])

        # Frame flags neutrally as checks — NEVER accusations of fraud
        if n_eng_anom >= 2 and eng_ratio >= 2.6:
            flags.append(
                f"Signal to check: engagement-to-view ratio is {eng_ratio:.1f}× peer median on {n_eng_anom} recent posts"
            )
        if n_spike_anom >= 1 and spike_ratio >= 3.2:
            flags.append(
                f"Signal to check: recent post views reached {spike_ratio:.1f}× creator's own baseline median"
            )
        if cl_z >= 3.2 and (n_eng_anom >= 1 or n_spike_anom >= 1):
            flags.append(
                f"Signal to check: comment-to-like variance sits {cl_z:.1f}σ from niche peers on recent uploads"
            )

        if (iso_anom and len(flags) >= 2 and (eng_ratio >= 3.8 or spike_ratio >= 3.8)) or (
            n_eng_anom >= 2 and n_spike_anom >= 1 and spike_ratio >= 3.5
        ):
            audit_status = "high_caution"
        elif len(flags) >= 1 or (iso_anom and (eng_ratio >= 2.4 or spike_ratio >= 2.6)):
            audit_status = "check"
            if not flags:
                flags.append(
                    f"Signal to check: IsolationForest flagged multi-metric variance (eng {eng_ratio:.1f}× peer, spike {spike_ratio:.1f}×)"
                )
        else:
            audit_status = "clear"

        # Brand fit & avoid_topics screening
        avoid_terms = list(dict.fromkeys([t.lower().strip() for t in avoid_topics if t.strip()] + DEFAULT_SAFETY_AVOID_KEYWORDS))
        off_brand: list[str] = []
        for term in avoid_terms:
            if re.search(rf"\b{re.escape(term)}\b", doc):
                off_brand.append(term)

        query_parts = [product, target_audience] + inferred_topics
        query_text = " ".join(p.replace("_", " ") for p in query_parts if p).lower().strip()

        cos_sim = 0.0
        if self._doc_matrix is not None and query_text:
            idx = self._creator_ids.index(creator_id)
            q_vec = self._tfidf.transform([query_text])
            cos_sim = float(cosine_similarity(q_vec, self._doc_matrix[idx])[0, 0])

        # Keyword & niche affinity scoring
        tokens = {tok for tok in re.findall(r"[a-z0-9]+", query_text) if len(tok) >= 3}
        matched_themes = sorted({tok for tok in tokens if tok in doc})[:6]
        token_hit_ratio = min(1.0, len(matched_themes) / max(min(len(tokens), 5), 1))

        # Check niche alignment
        target_niches = {t for t in inferred_topics if t in NICHE_AFFINITY_MAP}
        creator_niches = set(stats["niches"])
        if not target_niches:
            niche_bonus = 0.25
        elif target_niches & creator_niches:
            niche_bonus = 0.42
        elif any(creator_niches & NICHE_AFFINITY_MAP.get(tn, set()) for tn in target_niches):
            niche_bonus = 0.22
        else:
            niche_bonus = 0.0

        raw_fit = 0.45 * min(1.0, cos_sim * 2.8) + 0.35 * token_hit_ratio + niche_bonus
        if off_brand:
            raw_fit = min(0.14, raw_fit * 0.2)

        brand_fit = round(float(np.clip(raw_fit, 0.0, 1.0)), 3)

        return AuditReport(
            creator_id=creator_id,
            audit_status=audit_status,
            audit_flags=flags,
            eng_peer_ratio=eng_ratio,
            view_spike_ratio=spike_ratio,
            isolation_anomaly=iso_anom,
            brand_fit_score=brand_fit,
            matched_themes=matched_themes,
            off_brand_flags=off_brand,
        )
