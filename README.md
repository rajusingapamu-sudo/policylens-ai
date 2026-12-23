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
├── app.py                           # Streamlit dashboard UI
├── comparison.py                    # Text extraction, clause splitting, similarity & diff logic
├── report.py                        # Pure-Python PDF report generator
├── requirements.txt                 # Python dependencies
├── PolicyLens_AI_Presentation.pptx  # 12-slide project presentation
├── .streamlit/config.toml           # Light/dark theme configuration
├── docs/
│   ├── PROJECT_REPORT.md            # Full project report & abstract
│   └── VIVA_QA.md                   # Viva / presentation Q&A sheet
└── samples/
    ├── old_policy.txt               # Demo old policy
    └── new_policy.txt               # Demo new policy
```

## How to Run

```powershell
# 1. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 2. (Only on a new machine) Install dependencies
pip install -r requirements.txt

# 3. Start the app
streamlit run app.py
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
