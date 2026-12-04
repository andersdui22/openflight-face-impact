"""Local, versioned archive for server-produced Face Impact evidence."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_KINDS = ("synthetic", "real_metric_review", "real_live")


class OfflineSessionArchive:
    """Persist each (session, shot) once, including rejected results."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS offline_shots (
                        session_id TEXT NOT NULL, shot_id TEXT NOT NULL,
                        saved_at TEXT NOT NULL, document TEXT NOT NULL,
                        PRIMARY KEY (session_id, shot_id)
                    )
                """)
                yield connection
        finally:
            connection.close()

    def save(self, evidence: dict, provenance: dict, *, kind: str = "synthetic") -> dict:
        """Commit the first evidence for an identity before returning it."""
        if kind not in _KINDS:
            raise ValueError("Invalid Face Impact evidence kind")
        session_id, shot_id = evidence["session_id"], evidence["shot_id"]
        saved_at = datetime.now(timezone.utc).isoformat()
        document = json.dumps({
            "schema_version": 1, "saved_at_utc": saved_at,
            "evidence": evidence, "provenance": provenance,
            **({"measurement_kind": kind} if kind != "synthetic" else {}),
        }, allow_nan=False)
        with self._connection() as connection:
            connection.execute("""
                INSERT INTO offline_shots VALUES (?, ?, ?, ?)
                ON CONFLICT (session_id, shot_id) DO NOTHING
            """, (session_id, shot_id, saved_at, document))
            row = connection.execute(
                "SELECT document FROM offline_shots WHERE session_id = ? AND shot_id = ?",
                (session_id, shot_id),
            ).fetchone()
            saved = json.loads(row[0])
            if saved.get("measurement_kind", "synthetic") != kind:
                raise ValueError("Session and shot already identify a different evidence kind")
            return saved["evidence"]

    def recent_shots(self, kind: str, *, limit: int = 200, offset: int = 0) -> list[dict]:
        """Read a bounded recent history from the same authoritative shot table."""
        valid_limit = isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 500
        valid_offset = (isinstance(offset, int) and not isinstance(offset, bool)
                        and 0 <= offset < 2**63)
        if kind not in _KINDS or not valid_limit or not valid_offset:
            raise ValueError("Invalid Face Impact history query")
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT document FROM offline_shots
                WHERE COALESCE(json_extract(document, '$.measurement_kind'), 'synthetic') = ?
                ORDER BY saved_at DESC, session_id DESC, shot_id DESC LIMIT ? OFFSET ?
            """, (kind, limit, offset)).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    def save_diagnostic_manifest(self, manifest: dict) -> None:
        """Retain an export receipt without creating or admitting an impact shot."""
        with self._connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS offline_diagnostic_exports (
                    session_id TEXT NOT NULL, shot_id TEXT NOT NULL, manifest TEXT NOT NULL,
                    PRIMARY KEY (session_id, shot_id)
                )
            """)
            connection.execute("""
                INSERT OR IGNORE INTO offline_diagnostic_exports VALUES (?, ?, ?)
            """, (manifest["session_id"], manifest["shot_id"],
                      json.dumps(manifest, allow_nan=False)),
            )

    def contains_session(self, session_id: str) -> bool:
        """Check session identity without reading or decoding shot documents."""
        with self._connection() as connection:
            return connection.execute(
                "SELECT 1 FROM offline_shots WHERE session_id = ? "
                "AND json_extract(document, '$.measurement_kind') IS NULL LIMIT 1",
                (session_id,),
            ).fetchone() is not None

    def list_sessions(self) -> list[dict]:
        """Return the 100 most recently recorded sessions."""
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT session_id, COUNT(*), MAX(saved_at) FROM offline_shots
                WHERE json_extract(document, '$.measurement_kind') IS NULL
                GROUP BY session_id ORDER BY MAX(saved_at) DESC, session_id LIMIT 100
            """).fetchall()
        return [{"session_id": key, "shot_count": count, "saved_at_utc": saved_at}
                for key, count, saved_at in rows]

    def load(self, session_id: str) -> dict | None:
        """Return a complete session document suitable for JSON export."""
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT document FROM offline_shots WHERE session_id = ?
                AND json_extract(document, '$.measurement_kind') IS NULL
                ORDER BY saved_at, shot_id
            """, (session_id,)).fetchall()
        if not rows:
            return None
        return {
            "schema_version": 1, "source": "offline_synthetic_analysis",
            "session_id": session_id, "shots": [json.loads(row[0]) for row in rows],
        }
