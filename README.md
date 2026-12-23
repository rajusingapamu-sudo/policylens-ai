# PolicyLens AI — Intelligent Policy Change Detection

A Streamlit web app that compares two versions of a policy document (`.pdf`, `.docx`, or `.txt`), calculates similarity, classifies clauses as **Modified**, **Added**, **Removed**, or **Unchanged**, and exports a downloadable **PDF** and **CSV** report.

- **GitHub Repository:** https://github.com/rajusingapamu-sudo/policylens-ai
- **Live Demo:** *[Add your Streamlit Community Cloud URL here after deploying]*
- **Documentation:** [Project Report](docs/PROJECT_REPORT.md) · [Viva Q&A](docs/VIVA_QA.md) · [Presentation PPT](PolicyLens_AI_Presentation.pptx)

## Features

- **Multi-format upload:** PDF, DOCX (paragraphs and tables), and TXT with clear error handling (empty files, scanned PDFs, password-protected PDFs, corrupted files, file-size limit).
- **Clause-level detection:** Separates **Modified** (with inline word-level diff), **Added**, **Removed**, and **Unchanged** clauses, plus automatic category tags (*Timeline / %*, *Financial*, *Obligation*, *Data / privacy*, *Wording*).
- **Two similarity engines:**
  - **TF-IDF cosine (fast, offline):** Works immediately without downloading any model.
  - **Sentence-Transformers (`all-MiniLM-L6-v2`):** AI semantic embeddings with automatic offline fallback.
- **Interactive dashboard:** Responsive KPI cards, ECharts bar chart and similarity gauge, filterable tables, and side-by-side diffs persisted in `st.session_state`.
- **Report export:** Pure-Python multi-page **PDF report** (`policy_change_report.pdf`) and **CSV** summary (`policy_changes.csv`) with zero extra PDF dependencies.
- **One-click demo:** Built-in `samples/old_policy.txt` and `samples/new_policy.txt` via the **Try sample policies** button.

## Project Structure

```text
streamlit_app/
├── app.py                           # FastAPI backend (Vercel entrypoint)
├── public/
│   └── index.html                   # Modern responsive web UI (Vercel CDN)
├── streamlit_app.py                 # Original Streamlit dashboard UI
├── comparison.py                    # Text extraction, clause splitting, similarity & diff logic
├── report.py                        # Pure-Python PDF report generator
├── requirements.txt                 # Lightweight Vercel/FastAPI dependencies
├── requirements-streamlit.txt       # Full Streamlit local/cloud dependencies
├── PolicyLens_AI_Presentation.pptx  # 12-slide project presentation
├── .streamlit/config.toml           # Streamlit theme configuration
├── docs/
│   ├── PROJECT_REPORT.md            # Full project report & abstract
│   └── VIVA_QA.md                   # Viva / presentation Q&A sheet
└── samples/
    ├── old_policy.txt               # Demo old policy
    └── new_policy.txt               # Demo new policy
```

## Deploy to Vercel (FastAPI + Static UI)

`app.py` exports a zero-config FastAPI ASGI instance (`app = FastAPI(...)`) and `public/index.html` is served directly by Vercel's CDN.

1. Push this folder to your GitHub repo (`https://github.com/rajusingapamu-sudo/policylens-ai`).
2. Import or redeploy the repo in **Vercel**.
3. Vercel automatically detects **FastAPI**, installs `requirements.txt`, and deploys with zero `vercel.json` needed.
4. *(Optional, for permanent history)* In your Vercel project, go to **Storage → Create Database** and connect **Neon** or **Supabase** Postgres. It automatically sets `DATABASE_URL` / `POSTGRES_URL` and PolicyLens AI switches from temporary SQLite to PostgreSQL with zero code changes!

> Note: Vercel serverless functions have a 4.5 MB request body limit, so the web UI enforces a 4 MB combined upload limit.

## Database & Comparison History

`database.py` automatically saves every comparison so users can reopen, review, re-export (PDF/CSV), or delete past runs:

- **Vercel / Production:** Automatically uses **PostgreSQL** (`psycopg`) when any of `DATABASE_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, or `POSTGRES_URL_NON_POOLING` is set.
- **Local Development:** Automatically falls back to **SQLite** (`policylens.db`) when no Postgres URL is set (or `/tmp/policylens.db` on Vercel if no database is attached yet).
- **API Endpoints:** `GET /api/health` (shows active DB backend), `GET /api/history`, `GET /api/history/{id}`, and `DELETE /api/history/{id}`.

## How to Run Locally

### Option 1: Vercel / FastAPI version
```powershell
pip install -r requirements.txt
uvicorn app:app --reload
```

### Option 2: Streamlit version
```powershell
# 1. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 2. (Only on a new machine) Install dependencies
pip install -r requirements-streamlit.txt

# 3. Start the Streamlit app
streamlit run streamlit_app.py
```

Open the URL printed in the terminal (usually `http://localhost:8501`).

## Quick Demo Steps

1. Click **Try sample policies** (or upload your own Old and New policy files).
2. Review the **Semantic similarity** score, KPI cards, and charts.
3. Open the **Modified**, **Added**, **Removed**, and **Unchanged** tabs to inspect changes.
4. Click **Download PDF report** or **Download CSV** to save the summary.

## Known Limitations

- Scanned (image-only) PDFs require OCR before uploading.
- The first time you select **Sentence-Transformers (AI)**, internet access is needed to download `all-MiniLM-L6-v2`. Use **TF-IDF cosine (fast, offline)** for offline demos.
