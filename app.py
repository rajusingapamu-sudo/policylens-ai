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

from fastapi import FastAPI, HTTPException, Query, UploadFile, File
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
from database import (
    delete_comparison,
    get_comparison,
    get_database_info,
    list_comparisons,
    save_comparison,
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


def _serialize_result(
    result: ComparisonResult,
    *,
    record_id: int | None = None,
    saved_at: str | None = None,
    db_error: str | None = None,
) -> dict:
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

    payload = {
        "old_name": result.old_name,
        "new_name": result.new_name,
        "engine_used": result.engine_used,
        "fallback_note": result.fallback_note,
        "similarity_score": result.similarity_score,
        "counts": result.counts,
        "tag_counts": sorted_tags,
        "changes": changes_payload,
        "database": get_database_info(),
    }
    if record_id is not None:
        payload["saved_id"] = record_id
    if saved_at is not None:
        payload["saved_at"] = saved_at
    if db_error:
        payload["db_warning"] = db_error
    return payload


def _try_save_result(result: ComparisonResult) -> tuple[int | None, str | None, str | None]:
    """Persist a comparison result without failing the user request if DB is unavailable."""
    try:
        saved = save_comparison(result)
        return saved["id"], saved["created_at"], None
    except Exception as exc:
        return None, None, str(exc)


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
def health_check() -> dict:
    return {
        "status": "ok",
        "service": "PolicyLens AI",
        "database": get_database_info(),
    }


@app.get("/api/history")
def get_history(limit: int = Query(default=25, ge=1, le=100)) -> JSONResponse:
    try:
        items = list_comparisons(limit=limit)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not load comparison history: {exc}",
        ) from exc
    return JSONResponse({"database": get_database_info(), "items": items})


@app.get("/api/history/{record_id}")
def get_history_item(record_id: int) -> JSONResponse:
    try:
        record = get_comparison(record_id)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not load saved comparison: {exc}",
        ) from exc
    if record is None:
        raise HTTPException(
            status_code=404,
            detail=f"Comparison #{record_id} was not found.",
        )
    meta, result = record
    return JSONResponse(
        _serialize_result(result, record_id=meta["id"], saved_at=meta["created_at"])
    )


@app.delete("/api/history/{record_id}")
def delete_history_item(record_id: int) -> JSONResponse:
    try:
        deleted = delete_comparison(record_id)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not delete saved comparison: {exc}",
        ) from exc
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"Comparison #{record_id} was not found.",
        )
    return JSONResponse({"deleted": True, "id": record_id})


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

    record_id, saved_at, db_error = _try_save_result(result)
    return JSONResponse(
        _serialize_result(
            result,
            record_id=record_id,
            saved_at=saved_at,
            db_error=db_error,
        )
    )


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

    record_id, saved_at, db_error = _try_save_result(result)
    return JSONResponse(
        _serialize_result(
            result,
            record_id=record_id,
            saved_at=saved_at,
            db_error=db_error,
        )
    )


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
