"""Vercel-ready FastAPI backend for PolicyLens AI."""

from __future__ import annotations

import csv
from difflib import SequenceMatcher
import html
import io
from pathlib import Path
import sys
from typing import Literal

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from comparison import (
    ClauseChange,
    ComparisonResult,
    DocumentExtractionError,
    SUPPORTED_EXTENSIONS,
    compare_documents,
    extract_text_from_bytes,
)
from report import build_pdf_report

# Vercel serverless functions have a 4.5 MB request body ceiling.
MAX_UPLOAD_BYTES = 4 * 1024 * 1024
PUBLIC_DIR = BASE_DIR / "public"
SAMPLES_DIR = BASE_DIR / "samples"

app = FastAPI(
    title="PolicyLens AI",
    description="Intelligent Policy Change Detection API",
    version="2.0.0",
)


class ChangeItemPayload(BaseModel):
    index: int
    status: Literal["Modified", "Added", "Removed", "Unchanged"]
    old_text: str = ""
    new_text: str = ""
    similarity: float = 0.0
    tags: list[str] = Field(default_factory=list)


class ReportRequestPayload(BaseModel):
    old_name: str
    new_name: str
    engine_used: str = "TF-IDF cosine (offline)"
    fallback_note: str | None = None
    similarity_score: float = 0.0
    changes: list[ChangeItemPayload] = Field(default_factory=list)


def _inline_word_diff_html(old_text: str, new_text: str) -> tuple[str, str]:
    """Return HTML-escaped strings with inline word-level <del>/<ins> highlights."""
    old_tokens = old_text.split()
    new_tokens = new_text.split()
    matcher = SequenceMatcher(None, old_tokens, new_tokens)

    old_parts: list[str] = []
    new_parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            old_parts.extend(html.escape(w) for w in old_tokens[i1:i2])
            new_parts.extend(html.escape(w) for w in new_tokens[j1:j2])
        elif tag == "delete":
            removed = " ".join(html.escape(w) for w in old_tokens[i1:i2])
            old_parts.append(f'<del class="diff-del">{removed}</del>')
        elif tag == "insert":
            added = " ".join(html.escape(w) for w in new_tokens[j1:j2])
            new_parts.append(f'<ins class="diff-add">{added}</ins>')
        elif tag == "replace":
            removed = " ".join(html.escape(w) for w in old_tokens[i1:i2])
            added = " ".join(html.escape(w) for w in new_tokens[j1:j2])
            old_parts.append(f'<del class="diff-del">{removed}</del>')
            new_parts.append(f'<ins class="diff-add">{added}</ins>')

    return " ".join(old_parts), " ".join(new_parts)


def _serialize_result(result: ComparisonResult) -> dict:
    """Convert ComparisonResult into a clean JSON response payload."""
    changes_payload: list[dict] = []
    tag_counts: dict[str, int] = {}

    for item in result.changes:
        if item.status == "Modified":
            old_diff_html, new_diff_html = _inline_word_diff_html(
                item.old_text, item.new_text
            )
        elif item.status == "Removed":
            old_diff_html = html.escape(item.old_text)
            new_diff_html = ""
        elif item.status == "Added":
            old_diff_html = ""
            new_diff_html = html.escape(item.new_text)
        else:
            old_diff_html = html.escape(item.old_text)
            new_diff_html = html.escape(item.new_text)

        if item.status != "Unchanged":
            for tag in item.tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        changes_payload.append(
            {
                "index": item.index,
                "status": item.status,
                "old_text": item.old_text,
                "new_text": item.new_text,
                "similarity": item.similarity,
                "tags": item.tags,
                "old_diff_html": old_diff_html,
                "new_diff_html": new_diff_html,
            }
        )

    sorted_tags = dict(
        sorted(tag_counts.items(), key=lambda pair: (-pair[1], pair[0]))
    )

    return {
        "old_name": result.old_name,
        "new_name": result.new_name,
        "engine_used": result.engine_used,
        "fallback_note": result.fallback_note,
        "similarity_score": result.similarity_score,
        "counts": result.counts,
        "tag_counts": sorted_tags,
        "changes": changes_payload,
    }


def _reconstruct_result(payload: ReportRequestPayload) -> ComparisonResult:
    """Rebuild a ComparisonResult dataclass from the stateless report request."""
    changes = [
        ClauseChange(
            index=item.index,
            status=item.status,
            old_text=item.old_text,
            new_text=item.new_text,
            similarity=item.similarity,
            tags=list(item.tags),
        )
        for item in payload.changes
    ]
    return ComparisonResult(
        old_name=payload.old_name,
        new_name=payload.new_name,
        old_text="",
        new_text="",
        engine_used=payload.engine_used,
        fallback_note=payload.fallback_note,
        similarity_score=payload.similarity_score,
        changes=changes,
    )


def _build_csv_bytes(payload: ReportRequestPayload) -> bytes:
    """Build a UTF-8 BOM CSV summary using the standard library."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Clause #", "Status", "Similarity (%)", "Tags", "Old Policy Text", "New Policy Text"]
    )
    for item in payload.changes:
        writer.writerow(
            [
                item.index,
                item.status,
                f"{item.similarity:.2f}",
                ", ".join(item.tags) if item.tags else "General",
                item.old_text,
                item.new_text,
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


async def _read_upload(upload: UploadFile, label: str) -> tuple[str, bytes]:
    filename = upload.filename or f"{label}.txt"
    if not filename.lower().endswith(SUPPORTED_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type for '{filename}'. Please upload a PDF, DOCX, or TXT file.",
        )

    data = await upload.read()
    if not data:
        raise HTTPException(
            status_code=400,
            detail=f"'{filename}' is empty. Please upload a valid policy document.",
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"'{filename}' is larger than 4 MB. Please compress or split it before uploading on Vercel.",
        )
    return filename, data


@app.get("/", include_in_schema=False)
def serve_index() -> Response:
    index_path = PUBLIC_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(index_path, media_type="text/html; charset=utf-8")
    return JSONResponse({"service": "PolicyLens AI", "status": "ok"})


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "PolicyLens AI"}


@app.post("/api/compare")
async def compare_uploaded_policies(
    old_file: UploadFile = File(...),
    new_file: UploadFile = File(...),
) -> JSONResponse:
    old_name, old_bytes = await _read_upload(old_file, "old_policy")
    new_name, new_bytes = await _read_upload(new_file, "new_policy")

    try:
        old_text = extract_text_from_bytes(old_name, old_bytes)
        new_text = extract_text_from_bytes(new_name, new_bytes)
        result = compare_documents(
            old_name,
            old_text,
            new_name,
            new_text,
            engine_label="TF-IDF cosine (fast, serverless)",
        )
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected comparison error: {exc}",
        ) from exc

    return JSONResponse(_serialize_result(result))


@app.post("/api/compare-sample")
def compare_sample_policies() -> JSONResponse:
    old_path = SAMPLES_DIR / "old_policy.txt"
    new_path = SAMPLES_DIR / "new_policy.txt"
    if not old_path.is_file() or not new_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Sample policy files were not found on the server.",
        )

    try:
        old_text = old_path.read_text(encoding="utf-8")
        new_text = new_path.read_text(encoding="utf-8")
        result = compare_documents(
            "old_policy.txt (Sample v1.0)",
            old_text,
            "new_policy.txt (Sample v2.0)",
            new_text,
            engine_label="TF-IDF cosine (fast, serverless)",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not compare sample policies: {exc}",
        ) from exc

    return JSONResponse(_serialize_result(result))


@app.post("/api/report/pdf")
def download_pdf_report(payload: ReportRequestPayload) -> Response:
    try:
        result = _reconstruct_result(payload)
        pdf_bytes = build_pdf_report(result)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate PDF report: {exc}",
        ) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="policy_change_report.pdf"'
        },
    )


@app.post("/api/report/csv")
def download_csv_report(payload: ReportRequestPayload) -> Response:
    try:
        csv_bytes = _build_csv_bytes(payload)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate CSV report: {exc}",
        ) from exc

    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="policy_changes.csv"'
        },
    )
