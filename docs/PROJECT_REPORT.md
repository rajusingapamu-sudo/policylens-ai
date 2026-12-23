# PolicyLens AI — Project Report

**Title:** PolicyLens AI: Intelligent Policy Change Detection System  
**Submitted by:** *[Your Name / Team Members]*  
**Roll No. / Batch:** *[Your Details]*  
**Guide:** *[Guide Name]*  
**Department / College:** *[Your Department & College]*  
**GitHub Repository:** https://github.com/rajusingapamu-sudo/policylens-ai  
**Live App URL:** *[Paste Streamlit Community Cloud URL after deploying]*

---

## Abstract

Organizations such as educational institutions, banks, enterprises, and government offices regularly revise their policy documents. Comparing old and new versions manually is slow, repetitive, and prone to human error—minor edits such as updated percentages, deadlines, or fees are easily missed. **PolicyLens AI** is a web-based Intelligent Policy Change Detection System built with Python and Streamlit. It extracts text from **PDF**, **DOCX (including tables)**, and **TXT** files, splits content into clauses, computes document similarity using **pure-Python TF-IDF cosine similarity** (with optional **Sentence-Transformers** AI embeddings), and classifies every clause as **Modified**, **Added**, **Removed**, or **Unchanged**. Modified clauses display side-by-side inline word-level diffs with automatic category tags (*Timeline / %*, *Financial*, *Obligation*, *Data / privacy*, *Wording*). Results are visualized via interactive Apache ECharts dashboards and exported as downloadable multi-page **PDF** and **CSV** reports.

---

## 1. Introduction

Policies govern everyday operations—academic attendance rules, leave entitlements, refund timelines, data security requirements, and compliance obligations. Whenever a new version is issued, stakeholders need to quickly understand *what changed*, *what was added*, and *what was removed*. PolicyLens AI transforms this manual review task into an automated, visual, and auditable workflow that completes in seconds.

---

## 2. Problem Statement

Manual comparison of policy documents suffers from four major challenges:

1. **High Effort & Time Cost:** Line-by-line reading of multi-page PDFs takes hours.
2. **Missed Critical Edits:** Subtle numeric or wording updates (e.g., `75% → 80%` attendance or `7 → 10` days) are easily overlooked.
3. **Lack of Structured Classification:** Raw notes do not clearly distinguish *Modified* clauses from pure *Additions* or *Removals*.
4. **Poor Shareability:** Creating clean summaries and audit reports manually requires additional formatting effort.

---

## 3. Existing System vs. Proposed System

| Parameter | Existing / Manual Process | PolicyLens AI (Proposed System) |
| --- | --- | --- |
| Speed | Hours per document pair | Seconds |
| Supported formats | Manual copy-paste | PDF, DOCX (with tables), TXT |
| Change detection | Raw reading / basic line diff | Clause-level Modified / Added / Removed / Unchanged |
| Word-level highlights | Manual highlighting | Automatic inline Red (old) & Green (new) diff |
| Similarity metric | None | Overall similarity score (%) + gauge chart |
| Category triage | None | Auto-tags (*Timeline / %*, *Financial*, *Obligation*, *Data / privacy*) |
| Exportable reports | Created manually | One-click multi-page PDF & CSV export |

---

## 4. Objectives

1. Extract clean text from `.pdf`, `.docx` (paragraphs and tables), and `.txt` files with thorough validation.
2. Compute an accurate overall similarity score between two policy versions.
3. Classify every clause into **Modified**, **Added**, **Removed**, or **Unchanged**.
4. Highlight exact word-level changes and tag high-impact categories automatically.
5. Present results in a clean, responsive dashboard with KPI cards, charts, and filterable tabs.
6. Generate downloadable, well-formatted **PDF** and **CSV** reports with zero external PDF dependencies.
7. Handle invalid, empty, corrupted, password-protected, and scanned PDFs gracefully.

---

## 5. System Architecture

```mermaid
flowchart LR
    A["Upload Old & New Policy\n(PDF / DOCX / TXT)"] --> B["Text Extraction &\nValidation"]
    B --> C["Clause / Paragraph\nSplitting"]
    C --> D["Similarity Engine\n(TF-IDF Offline / AI Model)"]
    D --> E["Classification & Tagging\n(Modified / Added / Removed / Unchanged)"]
    E --> F["Streamlit Dashboard\n(KPIs, ECharts, Tabs, Diff)"]
    F --> G["Report Export\n(PDF & CSV)"]
```

### Module Breakdown
- **`app.py`:** Streamlit frontend dashboard — file uploaders, sidebar settings, `st.session_state` persistence, KPI cards, Apache ECharts bar chart and gauge, filterable tabs, side-by-side diffs, document preview, and download buttons.
- **`comparison.py`:** Core backend engine — PDF/DOCX/TXT extraction (`pypdf`, `python-docx`), clause splitting, pure-Python TF-IDF cosine similarity (plus optional Sentence-Transformers AI hook), greedy 1-to-1 clause matching, inline word diff generator, and smart category tagger.
- **`report.py`:** Pure-Python multi-page **PDF 1.4** generator with automatic pagination, KPI boxes, color-coded clause sections, and Unicode-safe text handling (`₹ → Rs.`).
- **`samples/`:** Built-in `old_policy.txt` and `new_policy.txt` demo policies for instant one-click evaluation.
- **`.streamlit/config.toml`:** Custom dual light/dark theme configuration.

---

## 6. Methodology & Algorithm

1. **Extraction & Validation:** Resets uploaded file pointers (`seek(0)`), checks file size (`≤ 25 MB`) and extension, detects encrypted/corrupted PDFs and empty/image-only files, and preserves DOCX table rows alongside paragraphs.
2. **Clause Segmentation:** Splits normalized text into clean paragraphs, numbered clauses, and bullet items while dropping empty or purely decorative lines.
3. **Exact-Match Pass:** Normalizes whitespace and casing to match identical clauses first as **Unchanged (`100%`)**.
4. **Pairwise Similarity:** Computes L2-normalized pure-Python TF-IDF (unigrams + bigrams, smooth IDF) cosine similarity blended with `difflib.SequenceMatcher` (or cosine similarity of `all-MiniLM-L6-v2` embeddings when AI mode is selected).
5. **Modified Clause Alignment:** Pairs remaining old and new clauses greedily above the user-configurable threshold (default `0.45`) as **Modified**. Unmatched new clauses become **Added**, and unmatched old clauses become **Removed**.
6. **Inline Word Diff & Smart Tagging:** Highlights deleted words in red and added words in green, and assigns keyword tags (*Timeline / %*, *Financial*, *Obligation*, *Data / privacy*, *Wording*).
7. **Report Generation:** Serializes comparison results directly into downloadable CSV (`pandas`) and multi-page PDF 1.4 bytes.

---

## 7. Technology Stack

| Layer | Technology |
| --- | --- |
| Language | Python 3 |
| Web UI / Dashboard | Streamlit `1.69` |
| Charts | Apache ECharts (`st.echarts_chart`) |
| PDF Extraction | `pypdf` |
| DOCX Extraction | `python-docx` (paragraphs + tables) |
| Data Handling | `pandas` |
| Similarity Engine | Pure-Python TF-IDF cosine + `difflib` (optional `sentence-transformers`) |
| PDF Export | Pure-Python PDF 1.4 generator (`report.py`) |
| Version Control | Git & GitHub |

---

## 8. Test Results & Verification

### A. Real College Policy PDF Test
- **Files:** `Old_College_Policy_2025.pdf` vs. `New_College_Policy_2026.pdf`
- **Similarity Score:** **`61.20%`**
- **Counts:** `2` Added · `1` Removed · `5` Modified · `1` Unchanged
- **Sample Detected Modifications:**
  - *Clause #1 (Library access, `72.5%`, Timeline / %):* `9:00 AM–5:00 PM Mon–Fri, 3 books / 14 days` → `8:00 AM–7:00 PM Mon–Sat, 5 books / 21 days`
  - *Clause #2 (Attendance, `88.8%`, Obligation):* `75%` → `80%` minimum attendance
  - *Clause #3 (Assignments, `89.1%`, Obligation):* `7` → `10` calendar days
  - *Clause #4 (Grievances, `91.6%`, Wording):* `10` → `5` working days
  - *Clause #5 (Version metadata, `91.6%`, Wording):* `Version 1.0 (1 July 2025)` → `Version 2.0 (1 July 2026)`

### B. Automated Functional & Error Tests

| Test Case | Expected Result | Status |
| --- | --- | --- |
| Built-in sample policies | `59.26%` similarity; `5` Mod, `2` Add, `1` Rem, `2` Unch. | Passed |
| Identical documents | `100.0%` similarity; `0` changes | Passed |
| DOCX table extraction | Table cells extracted as readable text | Passed |
| Empty / unsupported / corrupted files | Friendly `st.error` / `st.warning` without crash | Passed |
| PDF report round-trip | Valid 2-page PDF verified readable via `pypdf` | Passed |
| Headless UI verification (`AppTest`) | `0` exceptions; session state persists across reruns | Passed |

---

## 9. Storage, Security & Limitations

- **Data Storage:** Stateless, in-memory processing via `st.session_state` (no database required; sensitive documents are not retained on disk).
- **Authentication:** Not required for the stateless demo; for enterprise deployment, Streamlit OIDC (`st.login()`, `st.logout()`, `st.user`) is recommended.
- **Limitations:**
  - Scanned (image-only) PDFs require OCR preprocessing.
  - First-time download of the optional AI model (`all-MiniLM-L6-v2`) requires internet access.
  - Very complex multi-column legal PDFs may alter reading order during extraction.

---

## 10. Future Enhancements

- Built-in **OCR** (`Tesseract` / `EasyOCR`) for scanned PDFs.
- **AI executive summary** explaining major policy changes in plain English.
- **Risk severity scoring** (*Low / Medium / High*) for each modified clause.
- **Database integration** (`SQLite` / `PostgreSQL`) for comparison history and **OIDC authentication** for multi-user access.
- **Multi-language** policy comparison and automated email/team alerts.

---

## 11. Conclusion

**PolicyLens AI** successfully replaces slow, error-prone manual policy reviews with a fast, accurate, visual, and shareable comparison system. With support for multiple document formats, offline-ready pure-Python similarity and PDF export, interactive analytics, and clean error handling, the system is ready for real-world policy auditing and further production scaling.

---

## References
- Streamlit Documentation: https://docs.streamlit.io
- `pypdf` Documentation: https://pypdf.readthedocs.io
- `python-docx` Documentation: https://python-docx.readthedocs.io
- Apache ECharts Documentation: https://echarts.apache.org
- Sentence-Transformers (`all-MiniLM-L6-v2`): https://www.sbert.net
