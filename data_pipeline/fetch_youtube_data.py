"""Collect real public Indian creator upload histories via YouTube Data API v3."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from dotenv import load_dotenv

from data_pipeline.schema import RAW_DIR, ensure_data_dirs, normalize_format

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

# ~18 search.list calls across 5 Indian creator niches (English + Hinglish)
NICHE_SEARCH_QUERIES: dict[str, list[str]] = {
    "skincare_beauty": [
        "indian skincare review",
        "sunscreen review india",
        "dermatologist skincare india",
        "skincare routine hindi",
    ],
    "college_lifestyle": [
        "indian college vlog",
        "hostel day in my life india",
        "budget fashion college india",
        "college vlog hindi",
    ],
    "fitness_wellness": [
        "indian fitness workout vlog",
        "protein diet student india",
        "home workout india",
        "desi diet workout vlog",
    ],
    "tech_gadgets": [
        "budget tech review india",
        "laptop review students india",
        "smartphone camera test india",
    ],
    "personal_finance": [
        "personal finance students india",
        "mutual funds beginners india",
        "student money saving india",
    ],
}

_NEWS_AND_NETWORK_KEYWORDS = (
    "aaj tak",
    "ndtv",
    "abp news",
    "abp live",
    "zee news",
    "zee business",
    "republic",
    "india today",
    "times now",
    "news18",
    "wion",
    "ani news",
    "bbc",
    "cnn",
    "tv9",
    "firstpost",
    "cnbc",
    "et now",
    "moneycontrol",
    "lallantop",
    "livemint",
    "hindustan times",
    "indian express",
    "dainik",
    "dd news",
    "news24",
    "brute india",
)

_BRAND_CHANNEL_KEYWORDS = (
    "official",
    "pvt ltd",
    "private limited",
    "mamaearth",
    "minimalist",
    "nykaa",
    "loreal",
    "l'oreal",
    "nivea",
    "lakme",
    "garnier",
    "dot & key",
    "plum goodness",
    "derma co",
    "cetaphil",
    "samsung",
    "apple",
    "oneplus",
    "xiaomi",
    "realme",
    "vivo india",
    "iqoo",
    "hp india",
    "lenovo",
    "dell india",
    "asus india",
    "zerodha",
    "groww",
    "upstox",
    "angel one",
    "paytm",
    "cred",
    "hdfc",
    "icici",
    "sbi",
    "muscleblaze",
    "myprotein",
    "optimum nutrition",
    "decathlon",
    "cult.fit",
    "nike",
    "adidas",
    "amazon india",
    "flipkart",
)

_ISO_DUR_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


class YouTubeApiError(RuntimeError):
    """Explicit YouTube Data API error (never silently fall back to bootstrap)."""


def parse_iso8601_duration(duration: str) -> int:
    """Convert YouTube ISO-8601 duration (e.g., PT12M30S) into seconds."""
    match = _ISO_DUR_RE.match(duration or "")
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def _is_excluded_channel(title: str, custom_url: str = "", description: str = "") -> bool:
    """Skip Topic/Vevo channels, news networks, and official brand channels."""
    t_low = (title or "").strip().lower()
    c_low = (custom_url or "").strip().lower()
    d_low = (description or "").strip().lower()

    if not t_low:
        return True
    if t_low.endswith(" - topic") or "vevo" in t_low or "vevo" in c_low:
        return True
    if any(kw in t_low or kw in c_low for kw in _NEWS_AND_NETWORK_KEYWORDS):
        return True
    if any(kw in t_low or kw in c_low for kw in _BRAND_CHANNEL_KEYWORDS):
        return True
    if "official channel of" in d_low or "official youtube channel of" in d_low:
        return True
    return False


def _yt_get(
    client: httpx.Client,
    endpoint: str,
    params: dict[str, Any],
    call_counts: dict[str, int],
    allow_404: bool = False,
) -> dict[str, Any] | None:
    call_counts[endpoint] = call_counts.get(endpoint, 0) + 1
    try:
        resp = client.get(f"{YOUTUBE_API_BASE}/{endpoint}", params=params, timeout=25.0)
    except httpx.HTTPError as exc:
        raise YouTubeApiError(f"Network error calling YouTube {endpoint}: {exc}") from exc

    if resp.status_code == 404 and allow_404:
        return None

    if resp.status_code >= 400:
        detail = ""
        try:
            err_body = resp.json().get("error", {})
            detail = err_body.get("message") or json.dumps(err_body)
        except Exception:  # noqa: BLE001
            detail = resp.text[:300]
        raise YouTubeApiError(
            f"YouTube API error on {endpoint}: HTTP {resp.status_code} — {detail}"
        )
    return resp.json()


def fetch_youtube_public_dataset(
    api_key: str,
    target_creators: int = 115,
    max_playlist_pages: int = 4,
    output_raw_csv: Path | None = None,
    output_raw_json: Path | None = None,
) -> dict[str, Any]:
    """
    Discover ~100–120 Indian creators across 5 niches and collect up to 200 recent public videos each.

    Never falls back to bootstrap data on API failure.
    """
    ensure_data_dirs()
    call_counts: dict[str, int] = {
        "search": 0,
        "channels": 0,
        "playlistItems": 0,
        "videos": 0,
    }

    candidate_channels: dict[str, dict[str, str]] = {}  # channel_id -> {niche, title}
    niche_candidates: dict[str, list[str]] = {n: [] for n in NICHE_SEARCH_QUERIES}

    with httpx.Client() as client:
        # 1. Discover candidates via ~18 search.list calls
        for niche, queries in NICHE_SEARCH_QUERIES.items():
            for q in queries:
                res = _yt_get(
                    client,
                    "search",
                    {
                        "part": "snippet",
                        "q": q,
                        "type": "video",
                        "regionCode": "IN",
                        "maxResults": 50,
                        "relevanceLanguage": "en",
                        "key": api_key,
                    },
                    call_counts,
                )
                for item in (res or {}).get("items", []):
                    sn = item.get("snippet", {})
                    cid = sn.get("channelId")
                    ctitle = sn.get("channelTitle", "")
                    if not cid or cid in candidate_channels:
                        continue
                    if _is_excluded_channel(ctitle):
                        continue
                    candidate_channels[cid] = {"niche": niche, "title": ctitle}
                    niche_candidates[niche].append(cid)

        # 2. Batch channels.list (50 IDs/call) to verify subscribers >= 5000, videos >= 25, non-brand/news
        all_cids = list(candidate_channels.keys())
        qualified_channels: dict[str, dict[str, Any]] = {}
        for i in range(0, len(all_cids), 50):
            batch = all_cids[i : i + 50]
            ch_res = _yt_get(
                client,
                "channels",
                {
                    "part": "snippet,statistics,contentDetails",
                    "id": ",".join(batch),
                    "key": api_key,
                },
                call_counts,
            )
            for item in (ch_res or {}).get("items", []):
                cid = item["id"]
                sn = item.get("snippet", {})
                st = item.get("statistics", {})
                cd = item.get("contentDetails", {})

                title = sn.get("title", "")
                custom_url = sn.get("customUrl", "")
                desc = sn.get("description", "")
                if _is_excluded_channel(title, custom_url=custom_url, description=desc):
                    continue
                if st.get("hiddenSubscriberCount"):
                    continue
                subs = int(st.get("subscriberCount", 0) or 0)
                vid_count = int(st.get("videoCount", 0) or 0)
                uploads_id = cd.get("relatedPlaylists", {}).get("uploads")
                if subs < 5000 or vid_count < 25 or not uploads_id:
                    continue

                qualified_channels[cid] = {
                    "channel_id": cid,
                    "niche": candidate_channels[cid]["niche"],
                    "channel_title": title,
                    "custom_url": custom_url,
                    "subscribers": subs,
                    "video_count": vid_count,
                    "uploads_playlist": uploads_id,
                }

        # Select balanced target pool (~100-120 creators across 5 niches)
        selected_cids: list[str] = []
        per_niche_quota = max(20, target_creators // len(NICHE_SEARCH_QUERIES))
        for niche in NICHE_SEARCH_QUERIES:
            pool = [cid for cid in niche_candidates[niche] if cid in qualified_channels]
            for cid in pool[:per_niche_quota]:
                if cid not in selected_cids:
                    selected_cids.append(cid)
        if len(selected_cids) < target_creators:
            for cid in qualified_channels:
                if cid not in selected_cids:
                    selected_cids.append(cid)
                if len(selected_cids) >= target_creators:
                    break
        selected_channels = {cid: qualified_channels[cid] for cid in selected_cids[:target_creators]}

        # 3. Fetch upload playlist items (max 4 pages x 50 = up to 200 uploads per creator)
        video_to_channel: dict[str, str] = {}
        skipped_playlists = 0
        for cid, meta in selected_channels.items():
            pl_id = meta["uploads_playlist"]
            page_token: str | None = None
            for _ in range(max_playlist_pages):
                params: dict[str, Any] = {
                    "part": "contentDetails",
                    "playlistId": pl_id,
                    "maxResults": 50,
                    "key": api_key,
                }
                if page_token:
                    params["pageToken"] = page_token
                pl_res = _yt_get(client, "playlistItems", params, call_counts, allow_404=True)
                if pl_res is None:
                    skipped_playlists += 1
                    break
                for item in pl_res.get("items", []):
                    vid = item.get("contentDetails", {}).get("videoId")
                    if vid and vid not in video_to_channel:
                        video_to_channel[vid] = cid
                page_token = pl_res.get("nextPageToken")
                if not page_token:
                    break

        # 4. Batch videos.list (50 IDs/call)
        all_vids = list(video_to_channel.keys())
        raw_video_items: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        for i in range(0, len(all_vids), 50):
            batch = all_vids[i : i + 50]
            vid_res = _yt_get(
                client,
                "videos",
                {
                    "part": "snippet,contentDetails,statistics",
                    "id": ",".join(batch),
                    "key": api_key,
                },
                call_counts,
            )
            for item in (vid_res or {}).get("items", []):
                raw_video_items.append(item)
                vid = item["id"]
                sn = item.get("snippet", {})
                cd = item.get("contentDetails", {})
                st = item.get("statistics", {})

                cid = sn.get("channelId") or video_to_channel.get(vid, "")
                if cid not in selected_channels:
                    continue
                published_at = sn.get("publishedAt")
                if not published_at or "viewCount" not in st:
                    continue

                views = int(st.get("viewCount", 0) or 0)
                likes = int(st.get("likeCount", 0) or 0)
                comments = int(st.get("commentCount", 0) or 0)
                if views < 0:
                    continue

                dur_sec = parse_iso8601_duration(cd.get("duration", ""))
                title = sn.get("title", "") or ""
                tags = sn.get("tags") or []
                desc = (sn.get("description") or "")[:450]
                if tags:
                    desc = f"{desc} | tags: {', '.join(tags[:12])}".strip()
                text_hint = f"{title} {' '.join(tags[:12])} {desc}"
                fmt = normalize_format("", duration_sec=float(dur_sec), text_hint=text_hint)

                ch_meta = selected_channels[cid]
                rows.append(
                    {
                        "post_id": vid,
                        "creator_id": cid,
                        "channel_title": ch_meta["channel_title"],
                        "custom_url": ch_meta["custom_url"],
                        "published_at": published_at,
                        "niche": ch_meta["niche"],
                        "format": fmt,
                        "title": title,
                        "caption": desc,
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "subscriber_count_snapshot": ch_meta["subscribers"],
                        "duration_sec": dur_sec,
                        "topic_tag": ch_meta["niche"],
                    }
                )

    fetched_at = datetime.now(timezone.utc).isoformat()
    quota_units = (
        call_counts["search"] * 100
        + call_counts["channels"]
        + call_counts["playlistItems"]
        + call_counts["videos"]
    )
    fetch_meta = {
        "source": "YouTube Data API v3",
        "fetched_at": fetched_at,
        "api_calls_used": {**call_counts, "estimated_quota_units": quota_units},
        "candidate_channels_discovered": len(candidate_channels),
        "qualified_channels": len(qualified_channels),
        "selected_channels": len(selected_channels),
        "skipped_playlists_404": skipped_playlists,
        "raw_videos_fetched": len(rows),
    }

    raw_json_path = output_raw_json or (RAW_DIR / "youtube_raw.json")
    raw_csv_path = output_raw_csv or (RAW_DIR / "youtube_public_posts.csv")
    fetch_meta_path = RAW_DIR / "youtube_fetch_meta.json"

    raw_json_path.write_text(
        json.dumps(
            {
                "meta": fetch_meta,
                "channels": list(selected_channels.values()),
                "videos": raw_video_items,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    pd.DataFrame(rows).to_csv(raw_csv_path, index=False)
    fetch_meta_path.write_text(json.dumps(fetch_meta, indent=2), encoding="utf-8")
    return fetch_meta


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Fetch real public Indian creator videos via YouTube Data API v3.")
    parser.add_argument("--target-creators", type=int, default=115, help="Target creator count (~100-120).")
    parser.add_argument("--max-pages", type=int, default=4, help="Max upload playlist pages per creator (50/page).")
    args = parser.parse_args()

    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key or api_key == "your_youtube_api_key_here":
        raise SystemExit("YOUTUBE_API_KEY is missing in .env or environment.")

    summary = fetch_youtube_public_dataset(
        api_key=api_key,
        target_creators=args.target_creators,
        max_playlist_pages=args.max_pages,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
