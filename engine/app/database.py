
from __future__ import annotations

import json
import sqlite3

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


# Database location
DB_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "moboscanai.db"
)


def current_time() -> str:
    return datetime.now().astimezone().isoformat(
        timespec="seconds"
    )


def json_encode(value: Any) -> str:
    return json.dumps(
        value if value is not None else {},
        ensure_ascii=False,
        default=str
    )


def json_decode(value: str | None) -> Any:
    if not value:
        return {}

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return {}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    db = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    db.row_factory = sqlite3.Row

    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA journal_mode = WAL")

        yield db
        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def initialize() -> None:
    """
    Create the database and migrate older schemas.
    Existing document records are preserved.
    """

    with connect() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                document_type TEXT DEFAULT 'نامشخص',
                extracted_text TEXT DEFAULT '',
                fields_json TEXT DEFAULT '{}',
                review_status TEXT DEFAULT 'نیازمند بازبینی',
                created_at TEXT
            )
        """)

        # Read current table columns
        columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(documents)"
            ).fetchall()
        }

        # Safe migration for old databases
        migrations = {
            "ocr_json": "TEXT DEFAULT '{}'",
            "signature_json": "TEXT DEFAULT '{}'",
            "updated_at": "TEXT"
        }

        for column, definition in migrations.items():

            if column not in columns:

                db.execute(
                    f"ALTER TABLE documents "
                    f"ADD COLUMN {column} {definition}"
                )

        # Fill missing timestamps and JSON values
        now = current_time()

        db.execute("""
            UPDATE documents
            SET created_at = ?
            WHERE created_at IS NULL OR created_at = ''
        """, (now,))

        db.execute("""
            UPDATE documents
            SET updated_at = created_at
            WHERE updated_at IS NULL OR updated_at = ''
        """)

        db.execute("""
            UPDATE documents
            SET fields_json = '{}'
            WHERE fields_json IS NULL OR fields_json = ''
        """)

        db.execute("""
            UPDATE documents
            SET ocr_json = '{}'
            WHERE ocr_json IS NULL OR ocr_json = ''
        """)

        db.execute("""
            UPDATE documents
            SET signature_json = '{}'
            WHERE signature_json IS NULL OR signature_json = ''
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_documents_created_at
            ON documents(created_at)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_documents_document_type
            ON documents(document_type)
        """)


def add_document(payload: dict[str, Any]) -> int:
    """
    Save a document and return its database ID.
    """

    now = current_time()

    with connect() as db:

        cursor = db.execute("""
            INSERT INTO documents (
                file_name,
                document_type,
                extracted_text,
                fields_json,
                ocr_json,
                signature_json,
                review_status,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            payload.get("file_name", "unknown"),
            payload.get("document_type", "نامشخص"),
            payload.get("extracted_text", ""),
            json_encode(payload.get("fields")),
            json_encode(payload.get("ocr")),
            json_encode(payload.get("signature")),
            payload.get(
                "review_status",
                "نیازمند بازبینی"
            ),
            now,
            now
        ))

        return int(cursor.lastrowid)


def convert_record(row: sqlite3.Row) -> dict[str, Any]:
    """
    Convert SQLite row into a Python dictionary.
    """

    record = dict(row)

    record["fields"] = json_decode(
        record.pop("fields_json", None)
    )

    record["ocr"] = json_decode(
        record.pop("ocr_json", None)
    )

    record["signature"] = json_decode(
        record.pop("signature_json", None)
    )

    return record


def list_documents() -> list[dict[str, Any]]:

    with connect() as db:

        rows = db.execute("""
            SELECT *
            FROM documents
            ORDER BY id DESC
        """).fetchall()

        return [
            convert_record(row)
            for row in rows
        ]


def get_document(document_id: int) -> dict[str, Any] | None:

    with connect() as db:

        row = db.execute("""
            SELECT *
            FROM documents
            WHERE id = ?
        """, (document_id,)).fetchone()

        if row is None:
            return None

        return convert_record(row)


def update_document(
    document_id: int,
    changes: dict[str, Any]
) -> bool:
    """
    Update allowed document fields.
    """

    column_mapping = {
        "file_name": "file_name",
        "document_type": "document_type",
        "extracted_text": "extracted_text",
        "fields": "fields_json",
        "ocr": "ocr_json",
        "signature": "signature_json",
        "review_status": "review_status"
    }

    updates = []

    values = []

    for key, value in changes.items():

        column = column_mapping.get(key)

        if column is None:
            continue

        if key in {
            "fields",
            "ocr",
            "signature"
        }:
            value = json_encode(value)

        updates.append(f"{column} = ?")
        values.append(value)

    if not updates:
        return False

    updates.append("updated_at = ?")
    values.append(current_time())

    values.append(document_id)

    with connect() as db:

        cursor = db.execute(
            f"""
            UPDATE documents
            SET {", ".join(updates)}
            WHERE id = ?
            """,
            values
        )

        return cursor.rowcount > 0


def delete_document(document_id: int) -> bool:

    with connect() as db:

        cursor = db.execute("""
            DELETE FROM documents
            WHERE id = ?
        """, (document_id,))

        return cursor.rowcount > 0


def count_documents() -> int:

    with connect() as db:

        row = db.execute("""
            SELECT COUNT(*) AS total
            FROM documents
        """).fetchone()

        return int(row["total"])
