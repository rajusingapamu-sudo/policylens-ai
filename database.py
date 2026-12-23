"""Database layer for PolicyLens AI.

Easy Vercel configuration:
- Automatically uses PostgreSQL when any standard Vercel Postgres environment
  variable is set (`DATABASE_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, or
  `POSTGRES_URL_NON_POOLING`). Works out of the box with Neon, Supabase, and
  Vercel Postgres integrations.
- Automatically falls back to local SQLite (`policylens.db`) when no Postgres
  URL is configured (or `/tmp/policylens.db` on Vercel serverless if no DB is
  attached yet).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from comparison import ClauseChange, ComparisonResult

BASE_DIR = Path(__file__).resolve().parent
_DEFAULT_SQLITE_PATH = (
    Path("/tmp/policylens.db") if os.getenv("VERCEL") else BASE_DIR / "policylens.db"
)
_POSTGRES_ENV_KEYS = (
    "DATABASE_URL",
    "POSTGRES_URL",
    "POSTGRES_PRISMA_URL",
    "POSTGRES_URL_NON_POOLING",
)
_TABLE_NAME = "comparisons"


def get_database_url() -> str | None:
    """Return the first configured Postgres URL, normalized for psycopg."""
    for key in _POSTGRES_ENV_KEYS:
        value = os.getenv(key, "").strip()
        if value:
            if value.startswith("postgres://"):
                return "postgresql://" + value[len("postgres://") :]
            return value
    return None


def get_database_info() -> dict[str, Any]:
    """Return non-sensitive metadata describing the active storage backend."""
    pg_url = get_database_url()
    if pg_url:
        return {
            "backend": "postgresql",
            "persistent": True,
            "label": "PostgreSQL",
        }
    sqlite_path = Path(os.getenv("SQLITE_DB_PATH", str(_DEFAULT_SQLITE_PATH)))
    is_ephemeral = bool(os.getenv("VERCEL"))
    return {
        "backend": "sqlite",
        "persistent": not is_ephemeral,
        "label": "SQLite (temporary on Vercel)" if is_ephemeral else "SQLite (local)",
        "path": str(sqlite_path),
    }


def _sqlite_path() -> Path:
    return Path(os.getenv("SQLITE_DB_PATH", str(_DEFAULT_SQLITE_PATH)))


def _connect_sqlite() -> sqlite3.Connection:
    path = _sqlite_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _connect_postgres(pg_url: str) -> Any:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL URL detected, but 'psycopg[binary]' is not installed. "
            "Add 'psycopg[binary]>=3.2' to requirements.txt."
        ) from exc
    return psycopg.connect(pg_url, row_factory=dict_row, connect_timeout=10)


def init_db() -> None:
    """Ensure the comparisons table exists on the active backend."""
    pg_url = get_database_url()
    if pg_url:
        with _connect_postgres(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {_TABLE_NAME} (
                        id BIGSERIAL PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        old_name TEXT NOT NULL,
                        new_name TEXT NOT NULL,
                        engine_used TEXT NOT NULL,
                        fallback_note TEXT,
                        similarity_score DOUBLE PRECISION NOT NULL,
                        modified_count INTEGER NOT NULL DEFAULT 0,
                        added_count INTEGER NOT NULL DEFAULT 0,
                        removed_count INTEGER NOT NULL DEFAULT 0,
                        unchanged_count INTEGER NOT NULL DEFAULT 0,
                        result_json TEXT NOT NULL
                    )
                    """
                )
            conn.commit()
    else:
        with _connect_sqlite() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {_TABLE_NAME} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    old_name TEXT NOT NULL,
                    new_name TEXT NOT NULL,
                    engine_used TEXT NOT NULL,
                    fallback_note TEXT,
                    similarity_score REAL NOT NULL,
                    modified_count INTEGER NOT NULL DEFAULT 0,
                    added_count INTEGER NOT NULL DEFAULT 0,
                    removed_count INTEGER NOT NULL DEFAULT 0,
                    unchanged_count INTEGER NOT NULL DEFAULT 0,
                    result_json TEXT NOT NULL
                )
                """
            )
            conn.commit()


def _serialize_comparison_payload(result: ComparisonResult) -> str:
    payload = {
        "old_name": result.old_name,
        "new_name": result.new_name,
        "old_text": result.old_text,
        "new_text": result.new_text,
        "engine_used": result.engine_used,
        "fallback_note": result.fallback_note,
        "similarity_score": result.similarity_score,
        "changes": [
            {
                "index": c.index,
                "status": c.status,
                "old_text": c.old_text,
                "new_text": c.new_text,
                "similarity": c.similarity,
                "tags": list(c.tags),
            }
            for c in result.changes
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def _deserialize_comparison(row: dict[str, Any]) -> ComparisonResult:
    data = json.loads(row["result_json"])
    changes = [
        ClauseChange(
            index=int(item["index"]),
            status=str(item["status"]),
            old_text=str(item.get("old_text", "")),
            new_text=str(item.get("new_text", "")),
            similarity=float(item.get("similarity", 0.0)),
            tags=list(item.get("tags", [])),
        )
        for item in data.get("changes", [])
    ]
    return ComparisonResult(
        old_name=str(data.get("old_name", row["old_name"])),
        new_name=str(data.get("new_name", row["new_name"])),
        old_text=str(data.get("old_text", "")),
        new_text=str(data.get("new_text", "")),
        engine_used=str(data.get("engine_used", row["engine_used"])),
        fallback_note=data.get("fallback_note", row.get("fallback_note")),
        similarity_score=float(data.get("similarity_score", row["similarity_score"])),
        changes=changes,
    )


def save_comparison(result: ComparisonResult) -> dict[str, Any]:
    """Save a ComparisonResult and return its generated id and timestamp."""
    init_db()
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    counts = result.counts
    result_json = _serialize_comparison_payload(result)
    values = (
        created_at,
        result.old_name,
        result.new_name,
        result.engine_used,
        result.fallback_note,
        float(result.similarity_score),
        int(counts["Modified"]),
        int(counts["Added"]),
        int(counts["Removed"]),
        int(counts["Unchanged"]),
        result_json,
    )

    pg_url = get_database_url()
    if pg_url:
        with _connect_postgres(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    INSERT INTO {_TABLE_NAME} (
                        created_at, old_name, new_name, engine_used, fallback_note,
                        similarity_score, modified_count, added_count, removed_count,
                        unchanged_count, result_json
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    values,
                )
                row = cur.fetchone()
                new_id = int(row["id"])
            conn.commit()
    else:
        with _connect_sqlite() as conn:
            cur = conn.execute(
                f"""
                INSERT INTO {_TABLE_NAME} (
                    created_at, old_name, new_name, engine_used, fallback_note,
                    similarity_score, modified_count, added_count, removed_count,
                    unchanged_count, result_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
            new_id = int(cur.lastrowid)
            conn.commit()

    return {"id": new_id, "created_at": created_at}


def list_comparisons(limit: int = 25) -> list[dict[str, Any]]:
    """Return recent saved comparison summaries ordered newest first."""
    safe_limit = max(1, min(int(limit), 100))
    init_db()
    pg_url = get_database_url()
    if pg_url:
        with _connect_postgres(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT
                        id, created_at, old_name, new_name, engine_used,
                        similarity_score, modified_count, added_count,
                        removed_count, unchanged_count
                    FROM {_TABLE_NAME}
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (safe_limit,),
                )
                rows = [dict(r) for r in cur.fetchall()]
    else:
        with _connect_sqlite() as conn:
            cur = conn.execute(
                f"""
                SELECT
                    id, created_at, old_name, new_name, engine_used,
                    similarity_score, modified_count, added_count,
                    removed_count, unchanged_count
                FROM {_TABLE_NAME}
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    return rows


def get_comparison(record_id: int) -> tuple[dict[str, Any], ComparisonResult] | None:
    """Fetch a saved comparison record and reconstructed ComparisonResult."""
    init_db()
    pg_url = get_database_url()
    if pg_url:
        with _connect_postgres(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT
                        id, created_at, old_name, new_name, engine_used, fallback_note,
                        similarity_score, modified_count, added_count,
                        removed_count, unchanged_count, result_json
                    FROM {_TABLE_NAME}
                    WHERE id = %s
                    """,
                    (int(record_id),),
                )
                row = cur.fetchone()
    else:
        with _connect_sqlite() as conn:
            cur = conn.execute(
                f"""
                SELECT
                    id, created_at, old_name, new_name, engine_used, fallback_note,
                    similarity_score, modified_count, added_count,
                    removed_count, unchanged_count, result_json
                FROM {_TABLE_NAME}
                WHERE id = ?
                """,
                (int(record_id),),
            )
            row = cur.fetchone()

    if row is None:
        return None
    row_dict = dict(row)
    result = _deserialize_comparison(row_dict)
    meta = {
        "id": int(row_dict["id"]),
        "created_at": str(row_dict["created_at"]),
    }
    return meta, result


def delete_comparison(record_id: int) -> bool:
    """Delete a saved comparison by ID. Returns True if a row was removed."""
    init_db()
    pg_url = get_database_url()
    if pg_url:
        with _connect_postgres(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"DELETE FROM {_TABLE_NAME} WHERE id = %s",
                    (int(record_id),),
                )
                deleted = cur.rowcount > 0
            conn.commit()
    else:
        with _connect_sqlite() as conn:
            cur = conn.execute(
                f"DELETE FROM {_TABLE_NAME} WHERE id = ?",
                (int(record_id),),
            )
            deleted = cur.rowcount > 0
            conn.commit()
    return deleted
