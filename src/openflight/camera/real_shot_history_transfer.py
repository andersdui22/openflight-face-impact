"""Portable automatic-shot metadata, deliberately outside local evidence and metrics."""

import json
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from re import fullmatch

SCHEMA = "openflight-live-history-transfer-v1"
MAX_ROWS = 100
MAX_BYTES = 64 * 1024
KIND = "imported_live_metadata"
_FIELDS = ("session_id", "shot_id", "player_id", "club_id", "calibration_id",
           "algorithm_version", "measurement_status", "source", "saved_at_utc", "excluded_at_utc")
_SOURCES = ("media_foundation_live", "synthetic_camera_setup_fixture")
_STALE = "History changed. Preview the backup again; no outcomes were replaced."


def _json(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _identity(value):
    return isinstance(value, str) and fullmatch(r"[a-f0-9]{32}", value) is not None


def _identifier(value):
    return isinstance(value, str) and fullmatch(r"[a-zA-Z0-9._-]{1,128}", value) is not None


def _time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Transfer dates must be ISO timestamps with UTC offsets")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Transfer dates must have a UTC offset")
    return parsed.astimezone(timezone.utc).isoformat()


def _check_row(row):
    if not isinstance(row, dict) or set(row) != set(_FIELDS):
        raise ValueError("History transfer supports automatic-shot metadata fields only")
    if not all(map(_identity, (row["session_id"], row["shot_id"]))):
        raise ValueError("History transfer requires original automatic-shot identities")
    if any(row[key] is not None and not _identifier(row[key])
           for key in ("player_id", "club_id", "calibration_id")):
        raise ValueError("Invalid history profile identity")
    if not _identifier(row["algorithm_version"]) or row["measurement_status"] != "withheld":
        raise ValueError("History transfer supports existing withheld automatic-shot outcomes only")
    if row["source"] not in _SOURCES:
        raise ValueError("Invalid automatic-shot source")
    excluded = row["excluded_at_utc"]
    return {**row, "saved_at_utc": _time(row["saved_at_utc"]),
            "excluded_at_utc": _time(excluded) if excluded is not None else None}


def _validated(backup):
    if (not isinstance(backup, dict) or set(backup) != {"schema", "outcomes"}
            or backup["schema"] != SCHEMA):
        raise ValueError("Unknown automatic-shot history backup format")
    if not isinstance(backup["outcomes"], list) or not 1 <= len(backup["outcomes"]) <= MAX_ROWS:
        raise ValueError("Select between 1 and 100 automatic-shot outcomes")
    rows = [_check_row(row) for row in backup["outcomes"]]
    rows.sort(key=lambda row: (row["session_id"], row["shot_id"]))
    if len({(row["session_id"], row["shot_id"]) for row in rows}) != len(rows):
        raise ValueError("Duplicate automatic-shot identity in backup")
    result = {"schema": SCHEMA, "outcomes": rows}
    if len(_json(result).encode()) > MAX_BYTES:
        raise ValueError("Automatic-shot history backup exceeds 64 KiB")
    return result


def export_live_history(archive, filters):
    """Export allowlisted metadata from a chosen local session, before encoding."""
    if not isinstance(filters, dict) or not _identity(filters.get("session_id")):
        raise ValueError("Choose one original local automatic-shot session to export")
    source = archive.live_session_for_transfer(filters, MAX_ROWS + 1)
    if len(source) > MAX_ROWS:
        raise ValueError("This export exceeds 100 outcomes. Narrow the date range first.")
    if not source:
        raise ValueError("No automatic-shot outcomes match this session and filters")
    rows = []
    for document in source:
        evidence = document["evidence"]
        rows.append({
            **{key: evidence.get(key) for key in _FIELDS[:7]},
            "source": document["provenance"].get("source"),
            "saved_at_utc": document["saved_at_utc"],
            "excluded_at_utc": document.get("excluded_false_registration"),
        })
    return _validated({"schema": SCHEMA, "outcomes": rows})


def _stored(connection, session, shot):
    if connection is None:
        return None
    row = connection.execute(
        "SELECT document FROM offline_shots WHERE session_id = ? AND shot_id = ?", (session, shot)
    ).fetchone()
    return json.loads(row[0]) if row else None


def _plan(connection, backup):
    classifications = []
    for row in backup["outcomes"]:
        session, shot = row["session_id"], row["shot_id"]
        native = _stored(connection, session, shot)
        imported = _stored(connection, f"imported-live:{session}", shot)
        if native:
            decision = "local_exists"
        elif imported:
            same = imported.get("measurement_kind") == KIND and imported.get("evidence") == row
            decision = "unchanged" if same else "conflict"
        else:
            decision = "add"
        classifications.append((row, decision))
    token = sha256(_json(classifications).encode()).hexdigest()
    return classifications, token


def _receipt(classifications, token):
    return {
        "preview_sha256": token,
        "adds": sum(decision == "add" for _, decision in classifications),
        "unchanged": sum(decision == "unchanged" for _, decision in classifications),
        "local_exists": sum(decision == "local_exists" for _, decision in classifications),
        "conflicts": sum(decision == "conflict" for _, decision in classifications),
        "excluded": sum(row["excluded_at_utc"] is not None for row, _ in classifications),
    }


def review_live_history(archive, backup, *, commit=False, expected=None):
    """Preview, or commit approved additions after rechecking inside one transaction."""
    validated = _validated(backup)
    if commit and (not isinstance(expected, str) or fullmatch(r"[a-f0-9]{64}", expected) is None):
        raise ValueError("Preview this backup before adding history")

    def evaluate(connection):
        classifications, token = _plan(connection, validated)
        receipt = _receipt(classifications, token)
        if not commit:
            return receipt
        if not compare_digest(expected, token):
            raise ValueError(_STALE)
        saved = datetime.now(timezone.utc).isoformat()
        for row, decision in classifications:
            if decision != "add":
                continue
            document = {
                "schema_version": 1, "saved_at_utc": saved, "measurement_kind": KIND,
                "evidence": row, "provenance": {"evidence_class": "imported_metadata_unverified"},
            }
            key = f"imported-live:{row['session_id']}"
            connection.execute("INSERT INTO offline_shots VALUES (?, ?, ?, ?)",
                               (key, row["shot_id"], saved, _json(document)))
        return {**receipt, "added": receipt["adds"]}

    if commit and not archive.path.exists():
        _, initial = _plan(None, validated)
        if not compare_digest(expected, initial):
            raise ValueError(_STALE)
    return archive.transfer_batch(evaluate, commit=commit)


def list_imported_history(archive, offset):
    """Reopen restored metadata via its isolated archive kind, not normal history."""
    rows = archive.recent_shots(KIND, offset=offset, limit=101)
    return {
        "has_older": len(rows) > MAX_ROWS,
        "outcomes": [row["evidence"] for row in rows[-MAX_ROWS:]],
    }
