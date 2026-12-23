"""Document extraction, clause splitting, and semantic change detection."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import io
import math
import re
from typing import Any, BinaryIO

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader
from pypdf.errors import PdfReadError

_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "has", "have", "in", "into", "is", "it", "its", "may", "of", "on",
        "or", "that", "the", "their", "this", "to", "was", "were", "will",
        "with", "all", "any", "per",
    }
)

MAX_FILE_SIZE_MB = 25
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt")
DEFAULT_MODEL_NAME = "all-MiniLM-L6-v2"


class DocumentExtractionError(ValueError):
    """Raised when text cannot be extracted cleanly from an uploaded file."""


@dataclass
class ClauseChange:
    """Single clause-level comparison result."""

    index: int
    status: str  # "Modified", "Added", "Removed", "Unchanged"
    old_text: str
    new_text: str
    similarity: float  # 0.0 to 100.0
    tags: list[str] = field(default_factory=list)


@dataclass
class ComparisonResult:
    """Complete result of comparing two policy documents."""

    old_name: str
    new_name: str
    old_text: str
    new_text: str
    engine_used: str
    fallback_note: str | None
    similarity_score: float  # 0.0 to 100.0
    changes: list[ClauseChange]

    @property
    def added(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.status == "Added"]

    @property
    def removed(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.status == "Removed"]

    @property
    def modified(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.status == "Modified"]

    @property
    def unchanged(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.status == "Unchanged"]

    @property
    def counts(self) -> dict[str, int]:
        return {
            "Added": len(self.added),
            "Removed": len(self.removed),
            "Modified": len(self.modified),
            "Unchanged": len(self.unchanged),
        }


def _read_bytes(file_obj: BinaryIO) -> bytes:
    """Safely read bytes from a file-like object, resetting its pointer."""
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    data = file_obj.read()
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    if not data:
        raise DocumentExtractionError("The uploaded file is empty.")
    if len(data) > MAX_FILE_SIZE_BYTES:
        raise DocumentExtractionError(
            f"The file exceeds the {MAX_FILE_SIZE_MB} MB limit."
        )
    return data


def _iter_docx_blocks(doc: Document):
    """Yield DOCX paragraphs and tables in document order."""
    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def extract_text_from_bytes(file_name: str, data: bytes) -> str:
    """Extract readable text from PDF, DOCX, or TXT bytes."""
    if not data:
        raise DocumentExtractionError(f"'{file_name}' is empty.")
    if len(data) > MAX_FILE_SIZE_BYTES:
        raise DocumentExtractionError(
            f"'{file_name}' exceeds the {MAX_FILE_SIZE_MB} MB limit."
        )

    lower_name = file_name.lower()
    if not lower_name.endswith(SUPPORTED_EXTENSIONS):
        raise DocumentExtractionError(
            f"Unsupported file type for '{file_name}'. Please upload PDF, DOCX, or TXT."
        )

    if lower_name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                try:
                    decrypt_status = reader.decrypt("")
                except Exception as exc:
                    raise DocumentExtractionError(
                        f"'{file_name}' is password-protected and cannot be read."
                    ) from exc
                if not decrypt_status:
                    raise DocumentExtractionError(
                        f"'{file_name}' is password-protected and cannot be read."
                    )
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            text = "\n\n".join(p for p in pages if p)
        except DocumentExtractionError:
            raise
        except PdfReadError as exc:
            raise DocumentExtractionError(
                f"'{file_name}' appears corrupted or is not a valid PDF."
            ) from exc
        except Exception as exc:
            raise DocumentExtractionError(
                f"Could not read PDF '{file_name}': {exc}"
            ) from exc

        if not text.strip():
            raise DocumentExtractionError(
                f"No selectable text was found in '{file_name}'. "
                "If this is a scanned PDF, convert it with OCR first."
            )
        return text

    if lower_name.endswith(".docx"):
        try:
            doc = Document(io.BytesIO(data))
            blocks: list[str] = []

            for block in _iter_docx_blocks(doc):
                if isinstance(block, Paragraph):
                    line = block.text.strip()
                    if line:
                        blocks.append(line)
                elif isinstance(block, Table):
                    for row in block.rows:
                        cells = [
                            " ".join(cell.text.split())
                            for cell in row.cells
                        ]
                        row_text = " | ".join(c for c in cells if c)
                        if row_text:
                            blocks.append(row_text)

            text = "\n\n".join(blocks)
        except Exception as exc:
            raise DocumentExtractionError(
                f"'{file_name}' appears corrupted or is not a valid DOCX file."
            ) from exc

        if not text.strip():
            raise DocumentExtractionError(
                f"'{file_name}' contains no readable text."
            )
        return text

    # .txt
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")

    if not text.strip():
        raise DocumentExtractionError(f"'{file_name}' contains no readable text.")
    return text


def extract_text(file_obj: BinaryIO) -> str:
    """Extract readable text from an uploaded Streamlit file object."""
    file_name = getattr(file_obj, "name", "document")
    data = _read_bytes(file_obj)
    return extract_text_from_bytes(file_name, data)


def split_into_clauses(text: str) -> list[str]:
    """Split raw policy text into clean clauses/paragraphs."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    raw_blocks = re.split(r"\n\s*\n+", normalized)
    clauses: list[str] = []

    numbered_start = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]|[-*•]|Section\s+\d+|Clause\s+\d+)", re.IGNORECASE)

    for block in raw_blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue

        # If a block contains separate numbered/bulleted items, keep each item distinct.
        current: list[str] = []
        for line in lines:
            if current and numbered_start.match(line):
                clauses.append(" ".join(current))
                current = [line]
            else:
                current.append(line)
        if current:
            clauses.append(" ".join(current))

    # Normalize internal spacing and drop purely decorative separator lines.
    cleaned: list[str] = []
    for clause in clauses:
        compact = re.sub(r"[ \t]+", " ", clause).strip()
        if compact and re.search(r"[A-Za-z0-9]", compact):
            cleaned.append(compact)
    return cleaned


def _normalize_for_exact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _detect_tags(old_text: str, new_text: str) -> list[str]:
    """Flag important policy-change categories for quick reviewer triage."""
    combined = f"{old_text} {new_text}".lower()
    tags: list[str] = []

    if re.search(r"\b\d+(?:[.,]\d+)?\s*(?:%|days?|business days?|hours?|months?|years?|weeks?)\b", combined):
        tags.append("Timeline / %")
    if re.search(r"(?:₹|\$|€|£|\brs\.?|\binr\b|\busd\b|\bfee\b|\bcost\b|\bcharge\b|\brefund\b|\bpenalty\b|\bsalary\b|\bpayment\b)", combined):
        tags.append("Financial")
    if re.search(r"\b(?:must|shall|required|mandatory|prohibited|not permitted|cannot|may not|liable|liability|compliance|terminate)\b", combined):
        tags.append("Obligation")
    if re.search(r"\b(?:privacy|personal data|gdpr|security|encrypt\w*|confidential|breach|retention)\b", combined):
        tags.append("Data / privacy")
    if not tags:
        tags.append("Wording")
    return tags


def _tokenize_tfidf(text: str) -> list[str]:
    """Tokenize text into unigrams and bigrams, removing basic stop words."""
    raw = re.findall(r"[a-z0-9]+", text.lower())
    filtered = [tok for tok in raw if tok not in _STOP_WORDS]
    tokens = filtered if filtered else raw
    if not tokens:
        return []
    bigrams = [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    return tokens + bigrams


def _build_tfidf_vectors(texts: list[str]) -> list[dict[str, float]]:
    """Build L2-normalized pure-Python TF-IDF vectors (no C-extension DLLs)."""
    tokenized = [_tokenize_tfidf(t) for t in texts]
    n_docs = len(tokenized)
    df: Counter[str] = Counter()
    for toks in tokenized:
        for term in set(toks):
            df[term] += 1

    vectors: list[dict[str, float]] = []
    for toks in tokenized:
        if not toks:
            vectors.append({})
            continue
        tf = Counter(toks)
        vec: dict[str, float] = {}
        for term, count in tf.items():
            # Sublinear TF * smooth IDF
            idf = math.log((1.0 + n_docs) / (1.0 + df[term])) + 1.0
            vec[term] = (1.0 + math.log(count)) * idf
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors.append({k: v / norm for k, v in vec.items()})
    return vectors


def _cosine_sparse(v1: dict[str, float], v2: dict[str, float]) -> float:
    if not v1 or not v2:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(val * v2.get(term, 0.0) for term, val in v1.items())


def _similarity_matrix_tfidf(old_clauses: list[str], new_clauses: list[str]) -> list[list[float]]:
    """Pairwise similarity combining TF-IDF cosine and character-sequence ratio."""
    all_texts = old_clauses + new_clauses
    n_old = len(old_clauses)
    vectors = _build_tfidf_vectors(all_texts)
    old_vecs = vectors[:n_old]
    new_vecs = vectors[n_old:]

    blended: list[list[float]] = []
    for i, old_c in enumerate(old_clauses):
        old_low = old_c.lower()
        row: list[float] = []
        for j, new_c in enumerate(new_clauses):
            cos = _cosine_sparse(old_vecs[i], new_vecs[j])
            seq = SequenceMatcher(None, old_low, new_c.lower()).ratio()
            score = 0.65 * cos + 0.35 * seq
            row.append(max(0.0, min(1.0, score)))
        blended.append(row)
    return blended


def _overall_similarity_tfidf(old_text: str, new_text: str) -> float:
    if _normalize_for_exact(old_text) == _normalize_for_exact(new_text):
        return 100.0
    vecs = _build_tfidf_vectors([old_text, new_text])
    cos = _cosine_sparse(vecs[0], vecs[1])
    return round(max(0.0, min(1.0, cos)) * 100.0, 2)


def _similarity_matrix_model(
    old_clauses: list[str],
    new_clauses: list[str],
    model: Any,
) -> tuple[list[list[float]], float]:
    """Compute pairwise clause similarity and overall similarity using SentenceTransformers."""
    import numpy as np

    old_emb = model.encode(old_clauses, normalize_embeddings=True)
    new_emb = model.encode(new_clauses, normalize_embeddings=True)
    pair_sim = np.clip(np.matmul(old_emb, new_emb.T), 0.0, 1.0)

    # Mean-pooled normalized vectors give a reliable document-level semantic score.
    old_doc = np.mean(old_emb, axis=0, keepdims=True)
    new_doc = np.mean(new_emb, axis=0, keepdims=True)
    old_doc = old_doc / (np.linalg.norm(old_doc, axis=1, keepdims=True) + 1e-12)
    new_doc = new_doc / (np.linalg.norm(new_doc, axis=1, keepdims=True) + 1e-12)
    doc_sim = float(np.clip(np.matmul(old_doc, new_doc.T)[0, 0], 0.0, 1.0))
    return pair_sim.tolist(), round(doc_sim * 100.0, 2)


def compare_documents(
    old_name: str,
    old_text: str,
    new_name: str,
    new_text: str,
    *,
    model: Any | None = None,
    engine_label: str = "TF-IDF cosine (offline)",
    fallback_note: str | None = None,
    match_threshold: float = 0.45,
) -> ComparisonResult:
    """Compare two extracted policy texts into Unchanged, Modified, Added, and Removed."""
    old_clauses = split_into_clauses(old_text)
    new_clauses = split_into_clauses(new_text)

    if not old_clauses or not new_clauses:
        raise DocumentExtractionError(
            "One or both documents do not contain enough text to compare."
        )

    identical_doc = _normalize_for_exact(old_text) == _normalize_for_exact(new_text)

    # 1. Match exact clauses first (order-independent).
    matched_old: set[int] = set()
    matched_new: set[int] = set()
    changes: list[ClauseChange] = []

    new_lookup: dict[str, list[int]] = {}
    for j, nc in enumerate(new_clauses):
        new_lookup.setdefault(_normalize_for_exact(nc), []).append(j)

    for i, oc in enumerate(old_clauses):
        norm = _normalize_for_exact(oc)
        candidates = new_lookup.get(norm)
        if candidates:
            j = candidates.pop(0)
            matched_old.add(i)
            matched_new.add(j)
            changes.append(
                ClauseChange(
                    index=len(changes) + 1,
                    status="Unchanged",
                    old_text=oc,
                    new_text=new_clauses[j],
                    similarity=100.0,
                    tags=[],
                )
            )

    rem_old = [i for i in range(len(old_clauses)) if i not in matched_old]
    rem_new = [j for j in range(len(new_clauses)) if j not in matched_new]

    # 2. Compute overall score & align remaining clauses as Modified vs Added/Removed.
    doc_sim_override: float | None = None
    if model is not None:
        try:
            full_sim_matrix, doc_sim_override = _similarity_matrix_model(
                old_clauses, new_clauses, model
            )
            if rem_old and rem_new:
                sub_sim = [
                    [full_sim_matrix[i][j] for j in rem_new]
                    for i in rem_old
                ]
            else:
                sub_sim = None
        except Exception as exc:
            fallback_note = f"Embedding inference failed ({exc}). Fell back to offline TF-IDF."
            engine_label = "TF-IDF cosine (offline fallback)"
            model = None
            sub_sim = _similarity_matrix_tfidf(
                [old_clauses[i] for i in rem_old],
                [new_clauses[j] for j in rem_new],
            ) if (rem_old and rem_new) else None
    else:
        sub_sim = _similarity_matrix_tfidf(
            [old_clauses[i] for i in rem_old],
            [new_clauses[j] for j in rem_new],
        ) if (rem_old and rem_new) else None

    paired_old: set[int] = set()
    paired_new: set[int] = set()

    if sub_sim is not None and len(sub_sim) > 0 and len(sub_sim[0]) > 0:
        pairs: list[tuple[float, int, int]] = []
        for r_idx, i in enumerate(rem_old):
            for c_idx, j in enumerate(rem_new):
                score = float(sub_sim[r_idx][c_idx])
                if score >= match_threshold:
                    pairs.append((score, i, j))
        pairs.sort(key=lambda item: item[0], reverse=True)

        for score, i, j in pairs:
            if i in paired_old or j in paired_new:
                continue
            paired_old.add(i)
            paired_new.add(j)
            oc = old_clauses[i]
            nc = new_clauses[j]
            changes.append(
                ClauseChange(
                    index=len(changes) + 1,
                    status="Modified",
                    old_text=oc,
                    new_text=nc,
                    similarity=round(score * 100.0, 2),
                    tags=_detect_tags(oc, nc),
                )
            )

    for i in rem_old:
        if i not in paired_old:
            oc = old_clauses[i]
            changes.append(
                ClauseChange(
                    index=len(changes) + 1,
                    status="Removed",
                    old_text=oc,
                    new_text="",
                    similarity=0.0,
                    tags=_detect_tags(oc, ""),
                )
            )

    for j in rem_new:
        if j not in paired_new:
            nc = new_clauses[j]
            changes.append(
                ClauseChange(
                    index=len(changes) + 1,
                    status="Added",
                    old_text="",
                    new_text=nc,
                    similarity=0.0,
                    tags=_detect_tags("", nc),
                )
            )

    # Order output cleanly: Modified -> Added -> Removed -> Unchanged.
    order = {"Modified": 0, "Added": 1, "Removed": 2, "Unchanged": 3}
    changes.sort(key=lambda c: (order[c.status], c.similarity))
    for idx, change in enumerate(changes, start=1):
        change.index = idx

    if identical_doc:
        overall_score = 100.0
    elif doc_sim_override is not None:
        overall_score = doc_sim_override
    else:
        overall_score = _overall_similarity_tfidf(old_text, new_text)

    return ComparisonResult(
        old_name=old_name,
        new_name=new_name,
        old_text=old_text,
        new_text=new_text,
        engine_used=engine_label,
        fallback_note=fallback_note,
        similarity_score=overall_score,
        changes=changes,
    )


def inline_word_diff_markdown(old_text: str, new_text: str) -> tuple[str, str]:
    """Return Streamlit-safe markdown strings highlighting word-level changes."""
    old_tokens = old_text.split()
    new_tokens = new_text.split()
    matcher = SequenceMatcher(None, old_tokens, new_tokens)

    def esc(word: str) -> str:
        # Escape characters that could break Streamlit markdown or color syntax.
        return (
            word.replace("\\", "\\\\")
            .replace("[", "\\[")
            .replace("]", "\\]")
            .replace("$", "\\$")
            .replace("*", "\\*")
            .replace("_", "\\_")
        )

    old_parts: list[str] = []
    new_parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            old_parts.extend(esc(w) for w in old_tokens[i1:i2])
            new_parts.extend(esc(w) for w in new_tokens[j1:j2])
        elif tag == "delete":
            removed = " ".join(esc(w) for w in old_tokens[i1:i2])
            old_parts.append(f":red-background[:red[~~{removed}~~]]")
        elif tag == "insert":
            added = " ".join(esc(w) for w in new_tokens[j1:j2])
            new_parts.append(f":green-background[:green[**{added}**]]")
        elif tag == "replace":
            removed = " ".join(esc(w) for w in old_tokens[i1:i2])
            added = " ".join(esc(w) for w in new_tokens[j1:j2])
            old_parts.append(f":red-background[:red[~~{removed}~~]]")
            new_parts.append(f":green-background[:green[**{added}**]]")

    return " ".join(old_parts), " ".join(new_parts)
