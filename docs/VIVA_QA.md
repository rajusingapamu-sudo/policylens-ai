# PolicyLens AI — Viva & Presentation Q&A Sheet

> Simple, confident, ready-to-say answers to the most common questions asked by faculty, examiners, and judges.

---

### 1. What is your project about in one sentence?
**Answer:** *PolicyLens AI is an intelligent web application that compares two versions of a policy document, calculates their similarity score, classifies every clause as Modified, Added, Removed, or Unchanged, highlights exact word-level edits, and exports a downloadable PDF and CSV report.*

### 2. Why did you choose this problem?
**Answer:** *Organizations—colleges, banks, HR teams, and legal offices—update long policy documents every year. Manually reading two documents side by side is slow and easy to get wrong; small edits like changing attendance from `75%` to `80%` or a deadline from `7` to `10` days are frequently missed. Our tool automates this in seconds.*

### 3. Which file formats does your app support?
**Answer:** *It supports **PDF** (`.pdf` using `pypdf`), **Microsoft Word** (`.docx` using `python-docx`, including tables), and **plain text** (`.txt` with UTF-8/UTF-16/Latin-1 fallback).*

### 4. How does your comparison algorithm work?
**Answer:** *It runs in four steps:*
1. *Extracts and cleans text, then splits it into individual clauses or paragraphs.*
2. *Matches identical clauses first and marks them **Unchanged (`100%`)**.*
3. *Scores remaining clauses using **TF-IDF cosine similarity** (word unigrams and bigrams) blended with sequence matching (or optional AI embeddings). Pairs above the threshold (default `0.45`) are matched 1-to-1 as **Modified**.*
4. *Unmatched new clauses are marked **Added**, and unmatched old clauses are marked **Removed**.*

### 5. Why do you have BOTH TF-IDF and Sentence-Transformers?
**Answer:** *TF-IDF cosine works instantly, 100% offline, with zero crashes or heavy downloads—ideal for reliable local and cloud demos. Sentence-Transformers (`all-MiniLM-L6-v2`) is an optional AI embedding mode in the sidebar that captures deeper semantic meaning when internet/model access is available, with automatic offline fallback.*

### 6. Why did you implement TF-IDF in pure Python instead of `scikit-learn`?
**Answer:** *On our Windows system, Application Control blocked a compiled `scikit-learn` DLL file. Writing pure-Python TF-IDF cosine similarity removed that dependency completely, making the app faster to start, lighter to deploy, and 100% crash-free.*

### 7. What is the difference between a normal line diff and your clause-level diff?
**Answer:** *A raw line diff treats a small edit (like `75% → 80%`) as one deleted line plus one added line. Our clause-level comparison pairs them together as a single **Modified** clause, shows the similarity percentage, and highlights only the changed words in **red** (old) and **green** (new).*

### 8. How are the smart category tags generated?
**Answer:** *Using keyword and pattern detection in `comparison.py`, each changed clause is automatically tagged as **Timeline / %**, **Financial**, **Obligation**, **Data / privacy**, or **Wording** so reviewers can quickly spot high-impact updates.*

### 9. Did you use a database?
**Answer:** *Currently, PolicyLens AI is stateless and privacy-friendly—it processes uploaded documents in-memory using Streamlit `st.session_state` without permanently storing sensitive policies, and users export **PDF/CSV** reports. For future production use, we can add **SQLite** (or **PostgreSQL**) to save comparison history.*

### 10. Did you add authentication (login/signup)?
**Answer:** *No, because the current app does not store user data or confidential policies permanently. For multi-user or enterprise deployment, we would add **OpenID Connect (OIDC)** login using Streamlit's built-in `st.login()`, `st.logout()`, and `st.user` (for example, Google or Microsoft sign-in).*

### 11. How do you generate the downloadable PDF report?
**Answer:** *We built a lightweight, pure-Python multi-page **PDF 1.4 generator** (`report.py`) with zero external PDF dependencies. It creates a formatted header, metadata, color-coded KPI boxes, and paginated Modified/Added/Removed sections with Unicode-safe currency conversion (e.g., `₹ → Rs.`).*

### 12. What error cases does your app handle?
**Answer:** *It cleanly handles missing uploads, empty files, files over `25 MB`, unsupported formats, corrupted PDFs/DOCX files, password-protected PDFs, and scanned image-only PDFs (displaying clear OCR guidance) without crashing.*

### 13. What happens if someone uploads two identical documents?
**Answer:** *The app returns **`100.0%` similarity**, **`0` Added**, **`0` Removed**, **`0` Modified**, and displays a clear “No changes found” message.*

### 14. What testing did you perform?
**Answer:** *We tested on:*
- *Real college policy PDFs (`Old_College_Policy_2025.pdf` vs `New_College_Policy_2026.pdf`): **`61.20%` similarity**, `2` Added, `1` Removed, `5` Modified, `1` Unchanged.*
- *Built-in sample policies: **`59.26%` similarity**, `2` Added, `1` Removed, `5` Modified, `2` Unchanged.*
- *Identical documents (`100.0%`, `0` changes), DOCX table extraction, invalid file errors, PDF round-trip reading via `pypdf`, and headless UI checks using Streamlit `AppTest` (`0` exceptions).*

### 15. What are the limitations of your current system?
**Answer:**
- *Scanned (image-only) PDFs need OCR before uploading.*
- *The optional Sentence-Transformers model requires internet on first download.*
- *Complex multi-column legal PDFs may affect text extraction order.*

### 16. What are your future enhancements?
**Answer:** *Adding built-in **OCR** (`Tesseract` / `EasyOCR`) for scanned PDFs, **AI executive summaries**, **Low / Medium / High risk scoring**, **SQLite/PostgreSQL history**, **OIDC user authentication**, and **multi-language** policy comparison.*
