"""Generate clearly flagged bootstrap fixture data ONLY for initial verification."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from data_pipeline.prepare_dataset import prepare_dataset
from data_pipeline.schema import BOOTSTRAP_DIR, ensure_data_dirs

BOOTSTRAP_RAW_PATH = BOOTSTRAP_DIR / "bootstrap_raw_posts.csv"


def generate_bootstrap_raw_posts(output_path: Path = BOOTSTRAP_RAW_PATH, seed: int = 42) -> Path:
    """
    Create a deterministic, realistic multi-niche bootstrap fixture (DATA_MODE=bootstrap).

    Includes distinct creator patterns (rising skincare/college creators, thin-topic-history
    creators, high-follower stale channels, audit anomaly check cases, cooling-topic channels,
    and off-brand/avoided-theme creators) so all agents, conflict rules, conformal calibration,
    and portfolio backtests operate on authentic behavioral signals rather than hardcoded rules.
    """
    ensure_data_dirs()
    rng = np.random.default_rng(seed)

    start_dt = datetime(2026, 3, 15, 10, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc)
    total_days = (end_dt - start_dt).days  # ~280 days; 75% cutoff ~ Oct 11

    # Creator definitions (synthetic placeholders that prepare_dataset strips & anonymizes)
    # Fields: raw_id, niche, topic_tag, fmt, subs, base_views, growth_rate, eng_rate, cv, n_posts, archetype
    profiles = [
        # --- Rising Skincare / Sunscreen + College creators (core strong picks) ---
        ("raw_skincare_alpha", "skincare_beauty", "sunscreen_spf", "tutorial", 340_000, 175_000, 0.28, 0.062, 0.26, 30, "rising_core"),
        ("raw_skincare_beta", "skincare_beauty", "sunscreen_spf", "review", 290_000, 148_000, 0.24, 0.058, 0.25, 29, "rising_core"),
        ("raw_college_skincare_1", "college_lifestyle", "college_sunscreen", "short", 260_000, 162_000, 0.22, 0.068, 0.28, 32, "rising_core"),
        ("raw_college_skincare_2", "college_lifestyle", "campus_skincare", "vlog", 210_000, 125_000, 0.20, 0.061, 0.27, 28, "rising_core"),
        ("raw_skincare_gamma", "skincare_beauty", "budget_skincare", "short", 185_000, 118_000, 0.25, 0.065, 0.29, 28, "rising_core"),
        ("raw_college_daily", "college_lifestyle", "hostel_routine", "vlog", 310_000, 140_000, 0.16, 0.054, 0.30, 30, "rising_core"),

        # --- Rising Trend + Audit Check Flag (engagement spike / view spike on 2 recent pre-cutoff posts) ---
        ("raw_skincare_audit_check", "skincare_beauty", "sunscreen_spf", "tutorial", 275_000, 155_000, 0.22, 0.055, 0.28, 28, "audit_check"),
        ("raw_college_audit_high", "college_lifestyle", "campus_skincare", "short", 230_000, 132_000, 0.18, 0.052, 0.32, 26, "audit_high"),

        # --- Thin Topic History / Wide 80% Uncertainty Band ---
        ("raw_skincare_thin", "skincare_beauty", "sunscreen_spf", "tutorial", 240_000, 135_000, 0.14, 0.052, 0.62, 25, "thin_topic"),
        ("raw_college_thin", "college_lifestyle", "college_sunscreen", "review", 195_000, 110_000, 0.10, 0.049, 0.58, 24, "thin_topic"),

        # --- High Views + Cooling Topic / Format (e.g. unboxing_hauls or cooling lifestyle format) ---
        ("raw_cooling_unboxing", "fitness", "unboxing_hauls", "long_form", 520_000, 230_000, -0.26, 0.039, 0.30, 28, "cooling_high"),
        ("raw_cooling_lifestyle", "college_lifestyle", "unboxing_hauls", "long_form", 480_000, 215_000, -0.22, 0.036, 0.31, 28, "cooling_high"),

        # --- High-Follower Legacy Mega Channels (naive 'Most-Followed' picks; high fee/decaying post-cutoff) ---
        ("raw_mega_beauty", "skincare_beauty", "luxury_makeup", "long_form", 2_650_000, 385_000, -0.34, 0.021, 0.34, 28, "mega_stale"),
        ("raw_mega_lifestyle", "college_lifestyle", "campus_vlog", "vlog", 2_300_000, 360_000, -0.36, 0.020, 0.35, 28, "mega_stale"),
        ("raw_mega_tech", "tech", "flagship_phones", "review", 2_900_000, 410_000, -0.28, 0.019, 0.32, 27, "mega_stale"),
        ("raw_mega_fitness", "fitness", "gym_supplements", "long_form", 1_950_000, 340_000, -0.30, 0.023, 0.33, 27, "mega_stale"),

        # --- Off-brand / Avoided Themes (skin whitening, steroid cream, betting/crypto hype) ---
        ("raw_offbrand_whitening", "skincare_beauty", "skin_whitening", "review", 390_000, 195_000, 0.15, 0.056, 0.30, 27, "offbrand_whitening"),
        ("raw_offbrand_betting", "college_lifestyle", "betting_promo", "short", 350_000, 185_000, 0.12, 0.048, 0.32, 26, "offbrand_betting"),

        # --- Solid Tech Creators (for tech campaign prompts) ---
        ("raw_tech_alpha", "tech", "budget_laptops", "review", 410_000, 190_000, 0.22, 0.049, 0.24, 29, "tech_core"),
        ("raw_tech_beta", "tech", "mechanical_keyboards", "tutorial", 260_000, 145_000, 0.26, 0.058, 0.25, 28, "tech_core"),
        ("raw_tech_gamma", "tech", "coding_setup", "short", 320_000, 165_000, 0.18, 0.051, 0.28, 28, "tech_core"),
        ("raw_tech_delta", "tech", "ai_tools", "tutorial", 295_000, 158_000, 0.24, 0.056, 0.27, 27, "tech_core"),

        # --- Solid Finance Creators (for finance/student money prompts) ---
        ("raw_finance_alpha", "finance", "student_budgeting", "tutorial", 380_000, 165_000, 0.20, 0.052, 0.24, 29, "finance_core"),
        ("raw_finance_beta", "finance", "upi_fintech", "short", 280_000, 138_000, 0.24, 0.059, 0.26, 28, "finance_core"),
        ("raw_finance_gamma", "finance", "credit_cards_101", "review", 340_000, 148_000, 0.14, 0.046, 0.29, 27, "finance_core"),

        # --- Fitness Creators (moderate / cooling mix + 1 rising) ---
        ("raw_fitness_alpha", "fitness", "home_workouts", "short", 310_000, 150_000, 0.08, 0.051, 0.28, 28, "fitness_core"),
        ("raw_fitness_beta", "fitness", "running_endurance", "vlog", 225_000, 118_000, 0.11, 0.054, 0.30, 27, "fitness_core"),
        ("raw_fitness_gamma", "fitness", "protein_reviews", "review", 270_000, 132_000, -0.14, 0.038, 0.34, 27, "cooling_high"),
    ]

    title_bank = {
        "sunscreen_spf": [
            "Zero White Cast Sunscreen Test for Indian Summers",
            "SPF 50 Gel vs Matte Sunscreen Under UV Camera",
            "Morning Skincare Routine for College Commutes (SPF Guide)",
            "Sweat-Proof Sunscreen Review After 6 Hours on Campus",
            "Affordable Pharmacy Sunscreens Under ₹500 Tested",
        ],
        "college_sunscreen": [
            "5-Minute Morning Skincare Before 8 AM Lectures",
            "Hostel Skincare & SPF Essentials on a Student Budget",
            "Why College Students Skip Sunscreen (And Lightweight Fixes)",
            "Campus Bag Must-Haves: Lip Balm, SPF Stick, Mist",
        ],
        "campus_skincare": [
            "My Hostel Desk Skincare Shelf Tour + Honest Picks",
            "Surviving Humid Campus Days Without Greasy Skin",
            "Day-in-the-Life Engineering Student + Skincare Reset",
            "Affordable Skincare Routine for College Freshers",
        ],
        "budget_skincare": [
            "Under ₹499 Skincare Hits That Actually Work",
            "Minimalist 3-Step Routine: Cleanser, Moisturizer, SPF",
            "Testing Viral Indian Skincare Dupes Honest Verdict",
        ],
        "hostel_routine": [
            "College Hostel Morning Routine + Study Vlog",
            "How I Balance Internships, Classes & Daily Habits",
            "Real Hostel Survival Guide + Everyday Essentials",
        ],
        "unboxing_hauls": [
            "Massive PR Box Haul & Supplement Unboxing",
            "10 Random Packages Unboxing Challenge",
            "Monthly Lifestyle Haul & Gear Roundup",
        ],
        "luxury_makeup": [
            "High-End Bridal Glam & Designer Beauty Haul",
            "Luxury Serum Collection Worth ₹45,000",
        ],
        "campus_vlog": [
            "Fest Week Behind the Scenes Vlog",
            "Weekend Road Trip With Friends Vlog",
        ],
        "skin_whitening": [
            "Instant Skin Whitening Fairness Cream Overnight Challenge",
            "Bleach & Fairness Peel Review for Rapid Glow",
        ],
        "betting_promo": [
            "Campus Fest Giveaway + Fantasy Betting App Picks",
            "Easy Cash Predict & Win Sports App Breakdown",
        ],
        "budget_laptops": [
            "Best Student Laptops Under ₹55,000 Tested",
            "M-Series vs Ryzen College Coding Benchmark",
        ],
        "mechanical_keyboards": [
            "Quiet Tactile Keyboards for Hostel & Library Coding",
            "Building a Budget Custom Mechanical Keyboard Under ₹4,000",
        ],
        "coding_setup": [
            "Clean Hostel Desk Setup Tour for CS Students",
            "Top 5 Productivity Accessories for Developers",
        ],
        "ai_tools": [
            "How I Use Local AI Workflows for Research Projects",
            "Developer Hardware & Monitor Color Calibration Guide",
        ],
        "student_budgeting": [
            "How to Manage ₹12,000/Month in College Without Stress",
            "Student UPI Expense Tracker & Zero-Fee Savings Setup",
        ],
        "upi_fintech": [
            "Best Zero-Balance Student Bank Accounts Compared",
            "Automating Monthly SIPs From Internship Stipends",
        ],
        "credit_cards_101": [
            "Secured Student Credit Cards Explained Honestly",
            "Hidden Fees in Cashback Apps You Should Watch",
        ],
        "home_workouts": [
            "20-Minute Dorm Room Bodyweight Routine",
            "Posture Reset for Students Sitting 8 Hours",
        ],
        "running_endurance": [
            "Outdoor 5K Training in Humid Weather + Hydration",
            "Morning Campus Run + Sun Protection Tips",
        ],
        "protein_reviews": [
            "Lab-Tested Budget Whey Protein Brands Compared",
            "Bulk Mass Gainer Unboxing & Taste Test",
        ],
        "flagship_phones": [
            "₹1,40,000 Flagship Smartphone Camera Shootout",
            "Ultra Premium Foldable Long-Term Review",
        ],
        "gym_supplements": [
            "Full Pre-Workout Stack & Heavy Lifting Split",
            "Pro Bodybuilding Bulk Grocery Haul",
        ],
    }

    rows = []
    post_counter = 0
    for (
        raw_id,
        niche,
        topic_tag,
        fmt,
        subs,
        base_views,
        growth_rate,
        base_eng_rate,
        cv,
        n_posts,
        archetype,
    ) in profiles:
        # Spread posts evenly with small jitter across the 280-day window
        day_offsets = np.linspace(2, total_days - 2, n_posts) + rng.uniform(-2.2, 2.2, size=n_posts)
        day_offsets = np.clip(np.sort(day_offsets), 1, total_days - 1)
        cutoff_day = total_days * 0.75

        for j, d_off in enumerate(day_offsets):
            post_counter += 1
            pub_dt = start_dt + timedelta(days=float(d_off), hours=int(rng.integers(0, 10)))
            t_frac = float(d_off) / float(total_days)  # 0.0 -> 1.0

            # Growth trajectory across time (carries cleanly through cutoff into held-out window)
            trend_factor = float(np.exp(growth_rate * (t_frac - 0.5)))

            # Thin-topic creators posted mostly general vlogs early and only ~4-5 topic posts pre-cutoff
            post_niche = niche
            post_topic = topic_tag
            post_fmt = fmt
            if archetype == "thin_topic":
                if d_off <= cutoff_day:
                    # Only last 2 pre-cutoff posts are in sunscreen/skincare topic; earlier ones are general lifestyle/tech
                    pre_count_estimate = int(np.sum(day_offsets <= cutoff_day))
                    if j < pre_count_estimate - 2:
                        post_niche = "tech" if j % 2 == 0 else "college_lifestyle"
                        post_topic = "coding_setup" if j % 2 == 0 else "hostel_routine"
                        post_fmt = "vlog"

            # View realization with log-normal noise (+ occasional natural viral outlier ~4% chance)
            sigma = float(np.sqrt(np.log(1.0 + cv ** 2)))
            noise = float(rng.lognormal(mean=-0.5 * sigma ** 2, sigma=sigma))
            if rng.random() < 0.035:
                noise *= float(rng.uniform(2.1, 3.0))  # Honest unpredictable viral outlier

            # Format slight lift
            fmt_boost = {"tutorial": 1.08, "review": 1.04, "short": 1.06, "vlog": 0.96, "long_form": 0.94}.get(post_fmt, 1.0)
            views = int(max(3500, round(base_views * trend_factor * fmt_boost * noise)))

            eng_rate = float(np.clip(base_eng_rate * rng.normal(1.0, 0.12), 0.008, 0.25))
            # Audit anomalies in the final few pre-cutoff posts
            if archetype == "audit_check" and (cutoff_day - 24 <= d_off <= cutoff_day):
                # Sudden 3.6x engagement-to-view ratio on 2-3 recent pre-cutoff posts
                eng_rate = float(np.clip(base_eng_rate * 3.8, 0.18, 0.28))
            elif archetype == "audit_high" and (cutoff_day - 45 <= d_off <= cutoff_day):
                # Extreme anomaly: 5x engagement + artificial 4.8x view spike
                views = int(views * 4.2)
                eng_rate = 0.31

            total_eng = max(25, int(round(views * eng_rate)))
            comment_share = float(np.clip(rng.normal(0.085, 0.02), 0.03, 0.18))
            if archetype in ("audit_check", "audit_high") and d_off <= cutoff_day and eng_rate > 0.15:
                comment_share = 0.015  # Suspiciously low comments per like

            comments = max(3, int(round(total_eng * comment_share)))
            likes = max(10, total_eng - comments)

            titles = title_bank.get(post_topic, ["Creator Update & Honest Review"])
            title = titles[j % len(titles)]
            caption = (
                f"Sharing {post_topic.replace('_', ' ')} notes for {post_niche.replace('_', ' ')} "
                f"viewers. Format: {post_fmt}. Honest take without hype."
            )
            if archetype == "offbrand_whitening":
                caption += " Rapid skin whitening bleach results in 3 days."
            elif archetype == "offbrand_betting":
                caption += " Join fantasy betting gambling predictions link in bio."

            dur = int(rng.integers(32, 58)) if post_fmt == "short" else (
                int(rng.integers(720, 1250)) if post_fmt == "long_form" else int(rng.integers(240, 540))
            )

            rows.append(
                {
                    "post_id": f"boot_post_{post_counter:05d}",
                    "creator_id": raw_id,
                    "published_at": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "niche": post_niche,
                    "format": post_fmt,
                    "title": title,
                    "caption": caption,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "subscriber_count_snapshot": subs,
                    "duration_sec": dur,
                    "topic_tag": post_topic,
                }
            )

    df = pd.DataFrame(rows).sort_values("published_at").reset_index(drop=True)
    df.to_csv(output_path, index=False)
    return output_path


def main() -> None:
    raw_path = generate_bootstrap_raw_posts()
    meta = prepare_dataset(input_path=raw_path, data_mode="bootstrap")
    print("Generated clearly flagged bootstrap fixture (DATA_MODE=bootstrap):")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
