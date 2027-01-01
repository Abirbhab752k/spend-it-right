# Spend It Right — AI-Native Creator Campaign Co-Pilot

Built independently for the **EnCode (IIT Guwahati) × Live2.ai "Spend It Right"** hackathon challenge.

A brand manager describes a product launch and rupee budget in plain English (e.g., *"We are launching a sunscreen for college students and we have ₹10,00,000"*)—with zero filter forms—and immediately receives **one unified, defensible spending plan**: anonymized creator allocations (`Creator_XXX`), integer post counts, simulated INR pricing, calibrated 80% forecast ranges (`low – median – high`), explicit agent conflict resolutions, and live before/after scenario diffs.

---

## System Architecture

```mermaid
flowchart TD
    UI["React + Vite + Tailwind Workspace (7-Page ≡ Navigation + Maya)"] -->|"Auth / Campaign Goal / Pushback"| API["FastAPI Backend"]
    API --> AUTH["Scrypt Auth + WebAuthn Passkeys (data/private_users.json)"]
    API --> LLM["LLM Orchestrator & Maya (google-genai + Deterministic Fallback)"]
    LLM -->|"Structured Goal / Action"| PIPE["Agent & Optimizer Pipeline (<= CUTOFF_DATE)"]
    DATA["data_pipeline (YouTube Data API v3 / Kaggle CSV / Bootstrap)"] -->|"Strict Anonymization + Simulated CPM"| PROC["data/processed (posts.csv, creators.csv)"]
    PROC --> TS["Trend Scout (Weekly Smoothing + Slope)"]
    PROC --> INTEL["Influencer Intel (HistGBM Quantiles + Split Conformal)"]
    PROC --> AUD["Campaign Auditor (IsolationForest + TF-IDF Brand Fit)"]
    TS --> CONF["Conflict Resolver"]
    INTEL --> CONF
    AUD --> CONF
    CONF --> OPT["MILP Budget Optimizer (35% Cap + Greedy Fallback)"]
    OPT --> GUARD["Numeric Grounding Guardrail"]
    GUARD -->|"Grounded Plan + Diffs + Rejection Diagnostics"| UI
```

---

## Repository Structure

- `data_pipeline/`: `schema.py`, `fetch_youtube_data.py`, `ingest_csv.py`, `prepare_dataset.py`, `create_bootstrap_data.py`
- `models/`: `features.py`, `train_intel.py`, `evaluate.py`, `artifacts/`
- `agents/`: `trend_scout.py`, `influencer_intel.py`, `campaign_auditor.py`, `conflict_resolver.py`, `optimizer.py`, `llm_orchestrator.py`, `maya_assistant.py`
- `backend/`: `main.py`, `auth.py`, `schemas.py`, `state.py`
- `frontend/`: React + Vite + Tailwind CSS + `lucide-react` + `recharts` (`vercel.json` included)
- `reports/`: `eval_summary.json`, `eval_report.md`, `charts/`
- `tests/`: Pytest suite covering leakage, optimizer invariants, conflict rules, guardrails, API endpoints, auth, and Maya

---

## Judge Quick-Start

1. **Sign Up / Sign In:**
   - Open the app URL (`http://localhost:5173` locally or the deployed Vercel URL).
   - Register any `.com` work/personal email (no spaces) and an 8+ char password matching `^[A-Za-z0-9@#$\-_]{8,}$` (letters, digits `0-9`, and `@ # $ - _`).
   - Optionally sign in with a pre-configured demo account if `DEMO_JUDGE_EMAIL` / `DEMO_JUDGE_PASSWORD` were set on the backend.
2. **Optional Fingerprint Sign-In (WebAuthn):**
   - Click **Add Fingerprint** in Chrome/Safari over `http://localhost` or `https://` to enroll Touch ID / Windows Hello, **or** tap **Skip for now** cleanly in embedded/unsupported contexts to enter immediately.
3. **Guided Walkthrough & Campaign Planning:**
   - First sign-in launches **Maya**'s 7-step spotlight tour (press `Skip tour` or `Replay Maya Tour` anytime via the `≡` menu).
   - Submit *"We are launching a sunscreen for college students and we have ₹10,00,000"* (or click any starter chip), explore **Overview**, click a row in **Creator Plan**, test *"Why not ...?"* or *"Cut the budget to ₹6,00,000"* in **Scenario Studio**, inspect **Trends & Audit** and **Model Evidence**, and finalize via **Approve Plan → Export Brief**.
   - Click **Maya** (bottom-right) anytime for text Q&A or voice chat (`Female` | `Male` voice switch).

---

## Local Setup & Reproduction Commands

### 1. Backend & ML Environment
```bash
cd spend-it-right
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

### 2. Full Real Data Pipeline, Model Training & 4-Check Evaluation
```bash
# 1) Fetch public Indian creator histories (requires YOUTUBE_API_KEY in .env)
python -m data_pipeline.fetch_youtube_data

# 2) Anonymize creators (Creator_001..), flag post-2026-11-16 uploads, compute pre-cutoff simulated INR pricing
python -m data_pipeline.prepare_dataset

# 3) Train past-only quantile models (q10/q50/q90) + split conformal calibration
python -m models.train_intel

# 4) Run all 4 validation checks (use --llm-baseline-n 40 when GEMINI_API_KEY is configured)
python -m models.evaluate --llm-baseline-n 40

# 5) Run test suite
pytest -q
```
*Alternative:* To verify cleanly without external keys, run `python -m data_pipeline.create_bootstrap_data && python -m models.train_intel && python -m models.evaluate`. To ingest a Kaggle CSV/Parquet file instead, use `python -m data_pipeline.ingest_csv --input data/raw/my_posts.csv`.

### 3. Run Locally
Terminal 1 (FastAPI Backend):
```bash
source .venv/bin/activate
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```
Terminal 2 (React Frontend):
```bash
cd frontend
npm install
npm run build
npm run dev -- --port 5173 --host
```
Open `http://localhost:5173` (preferred over `127.0.0.1` for WebAuthn passkeys).

---

## Production Deployment (Render Backend + Vercel Frontend)

1. **Backend on Render**:
   - Deploy `spend-it-right/` as a Docker Web Service using `Dockerfile` (or `render.yaml`).
   - Set environment variables: `DATA_MODE=real`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `AUTH_SECRET`, `ALLOWED_ORIGINS=https://your-app.vercel.app`, and optionally `DEMO_JUDGE_EMAIL` / `DEMO_JUDGE_PASSWORD` (accounts are persisted in memory/ephemeral disk on free tiers unless backed by persistent disk).
   - Health check endpoint: `GET /api/health`.
2. **Frontend on Vercel**:
   - Import `spend-it-right/frontend` as the root directory (`npm run build`, output `dist`, SPA routing configured in `frontend/vercel.json`).
   - Set `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` and redeploy.
   - Update `ALLOWED_ORIGINS` on Render to match your exact `https://...vercel.app` domain.

---

## Data Honesty, Anonymization & Modeling Disclosures

1. **Real Public Data vs. Simulated Fees:** Performance histories come from **110 real Indian YouTube creators (20,149 public posts, `2018-03-02` to `2026-12-31`)** via `YouTube Data API v3`. Because private brand rate cards are unavailable publicly, `simulated_fee_per_post_inr` is computed deterministically from each creator's **pre-cutoff** median views × niche CPM tier × format multiplier, always flagged `is_simulated_price: true` and marked `(sim.)` in the UI and briefs.
2. **Strict Anonymization:** Channel IDs, handles, and names are mapped persistently to `Creator_001`..`Creator_110` inside gitignored `data/private_creator_map.json` and excluded from APIs, charts, UI, and reports.
3. **Past-Only Leakage Prevention & Static Snapshot Caveat:** `models/features.py` computes features strictly using uploads prior to post timestamp `t`. `subscriber_count_snapshot` is excluded from the primary ML model and reserved solely for the naive "Most-Followed" portfolio benchmark.
4. **YouTube Co-Views Shift (`>= 2026-11-16`):** `3,016` uploads on or after `2026-11-16` are tagged `post_coview_change=true` and surfaced inside **Model Evidence**.
5. **Zero-Hallucination Grounding Guardrail:** All figures in agent and Maya explanations are checked against optimizer/evaluation JSON; any ungrounded number falls back automatically to deterministic templates (`guardrail_triggered: true`).
