"""Local, versioned archive for server-produced Face Impact evidence."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

_KINDS = ("synthetic", "real_metric_review", "real_live", "imported_live_metadata")
_KIND = "COALESCE(json_extract(document, '$.measurement_kind'), 'synthetic')"
_PLAYER = "COALESCE(json_extract(document, '$.evidence.player_id'), json_extract(document, '$.evidence.profile.playerId'))"
_CLUB = "COALESCE(json_extract(document, '$.evidence.club_id'), json_extract(document, '$.evidence.profile.clubId'))"
_FIELDS = {"player_id": _PLAYER, "club_id": _CLUB, "session_id": "session_id"}
_EXCLUDED_AT = "json_extract(document, '$.excluded_false_registration')"
_VISIBLE = f"{_EXCLUDED_AT} IS NULL"


def _outcome_visibility(kind, excluded):
    if not isinstance(excluded, bool) or (excluded and kind != "real_live"):
        raise ValueError("Excluded history is only available for automatic shot outcomes")
    return f"{_EXCLUDED_AT} IS NOT NULL" if excluded else _VISIBLE


def _selection(filters):
    if not isinstance(filters, dict) or set(filters) - {*_FIELDS, "date_from", "date_to"}:
        raise ValueError("Invalid Face Impact filters")
    clauses, values = [], []
    for key, expression in _FIELDS.items():
        value = filters.get(key)
        if value in ("", None):
            continue
        if not isinstance(value, str) or not 1 <= len(value) <= 128:
            raise ValueError("Invalid history filter identity")
        clauses.append(f"{expression} = ?")
        values.append(value)
    for key, operator in (("date_from", ">="), ("date_to", "<=")):
        value = filters.get(key)
        if value in ("", None):
            continue
        if not isinstance(value, str) or len(value) != 10 or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use ISO calendar dates for history filtering")
        clauses.append(f"substr(saved_at, 1, 10) {operator} ?")
        values.append(value)
    if "date_from" in filters and filters.get("date_from") and filters.get("date_to"):
        if filters["date_from"] > filters["date_to"]:
            raise ValueError("History start date must not follow end date")
    return clauses, values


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

    def recent_shots(
        self, kind: str, *, limit: int = 200, offset: int = 0, filters=None, excluded=False,
    ) -> list[dict]:
        """Read a bounded history page, applying optional filters before pagination."""
        valid_limit = isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 500
        valid_offset = (isinstance(offset, int) and not isinstance(offset, bool)
                        and 0 <= offset < 2**63)
        if kind not in _KINDS or not valid_limit or not valid_offset:
            raise ValueError("Invalid Face Impact history query")
        clauses, values = _selection({} if filters is None else filters)
        where = " AND ".join([f"{_KIND} = ?", _outcome_visibility(kind, excluded), *clauses])
        with self._connection() as connection:
            rows = connection.execute(f"""
                SELECT document FROM offline_shots WHERE {where}
                ORDER BY saved_at DESC, session_id DESC, shot_id DESC LIMIT ? OFFSET ?
            """, (kind, *values, limit, offset)).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    def iter_shots(self, kind: str, *, filters=None, include_excluded=False):
        """Stream matching rows in bounded batches; exclude dismissed shots by default."""
        if kind not in _KINDS:
            raise ValueError("Invalid Face Impact history query")
        clauses, values = _selection({} if filters is None else filters)
        where = " AND ".join([f"{_KIND} = ?", *([] if include_excluded else [_VISIBLE]), *clauses])
        if not self.path.exists():
            return
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        cursor = (None, None, None)
        while True:
            # Release the read lock between chunks so calculation cannot hold up live commits.
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                rows = connection.execute(f"""
                    SELECT saved_at, session_id, shot_id, document FROM offline_shots WHERE {where}
                    AND (? IS NULL OR (saved_at, session_id, shot_id) < (?, ?, ?))
                    ORDER BY saved_at DESC, session_id DESC, shot_id DESC LIMIT 128
                """, (kind, *values, cursor[0], *cursor)).fetchall()
            if not rows:
                break
            cursor = rows[-1][:3]
            for row in rows:
                yield json.loads(row[3])

    def live_impact_candidates(self, session, shot, player, club, revision, source):
        """Read only visible calibrated candidates at or before one live result."""
        if not self.path.exists():
            return
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            rows = connection.execute(f"""
                SELECT document FROM offline_shots
                WHERE session_id = ? AND {_VISIBLE} AND {_KIND} = 'real_live'
                AND {_PLAYER} = ? AND {_CLUB} = ?
                AND json_extract(document, '$.provenance.source') = ?
                AND json_extract(document, '$.evidence.live_metric.geometry_revision') = ?
                AND json_extract(document, '$.evidence.measurement_status') = 'calibrated_input_estimate'
                AND (saved_at, shot_id) <= (
                    SELECT saved_at, shot_id FROM offline_shots WHERE session_id = ? AND shot_id = ?
                )
                ORDER BY saved_at DESC, shot_id DESC
            """, (session, player, club, source, revision, session, shot))
            for row in rows:
                yield json.loads(row[0])

    def outcome_filter_options(self, kind: str, *, excluded=False) -> dict:
        """List distinct saved outcome identities for local filter controls."""
        if kind not in ("real_live", "real_metric_review"):
            raise ValueError("Invalid Face Impact outcome kind")
        visibility = _outcome_visibility(kind, excluded)
        with self._connection() as connection:
            return {
                name: [row[0] for row in connection.execute(f"""
                    SELECT {expression} AS identity FROM offline_shots
                    WHERE {_KIND} = ? AND {visibility} AND {expression} IS NOT NULL
                    GROUP BY identity ORDER BY MAX(saved_at) DESC, identity LIMIT 250
                """, (kind,))]
                for name, expression in _FIELDS.items()
            }

    def exclude_false_live_registration(self, session_id, shot_id, *, restore=False) -> bool:
        """Hide or restore one exact live outcome without deleting its record or touching media."""
        if (not all(isinstance(value, str) and 1 <= len(value) <= 128
                    for value in (session_id, shot_id)) or not isinstance(restore, bool)):
            raise ValueError("Expected one live session and shot identity")
        updated = ("json_remove(document, '$.excluded_false_registration')" if restore
                   else "json_set(document, '$.excluded_false_registration', ?)")
        stamp = [] if restore else [datetime.now(timezone.utc).isoformat()]
        with self._connection() as connection:
            row = connection.execute(f"""
                UPDATE offline_shots SET document = {updated}
                WHERE session_id = ? AND shot_id = ? AND {_KIND} = 'real_live'
            """, (*stamp, session_id, shot_id))
        return row.rowcount == 1

    def live_session_for_transfer(self, filters, limit):
        """Read selected live metadata including exclusions in one archive snapshot."""
        clauses, values = _selection(filters)
        where = " AND ".join([f"{_KIND} = 'real_live'", *clauses])
        if not self.path.exists():
            return []
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            rows = connection.execute(f"""
                SELECT document FROM offline_shots WHERE {where}
                ORDER BY saved_at, session_id, shot_id LIMIT ?
            """, (*values, limit)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def transfer_batch(self, evaluate, *, commit=False):
        """Give the transfer planner one consistent view; only explicit commit can insert."""
        if not commit:
            if not self.path.exists():
                return evaluate(None)
            uri = f"{self.path.resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                connection.execute("BEGIN")
                return evaluate(connection)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            return evaluate(connection)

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
