"""Portable per-shot session CSV, not a physical measurement or a restore file."""

from csv import writer
from itertools import chain
from re import fullmatch

from .real_shot_metric_analytics import live_estimate_export_check

_HEADER = (
    "session_id", "shot_id", "saved_at_utc", "player_id", "player_label", "club_id", "club_label",
    "recording_source", "recorded_status", "export_status", "excluded_at_utc", "failure_reason",
    "calibration_id", "algorithm_version", "departure_first_frame_index", "departure_last_frame_index",
    "conditional_x_mm", "conditional_y_mm", "conditional_x_low_mm", "conditional_x_high_mm",
    "conditional_y_low_mm", "conditional_y_high_mm", "physical_validation",
)


def _identity(value):
    return isinstance(value, str) and fullmatch(r"[a-f0-9]{32}", value) is not None


def _text(cell):
    if not isinstance(cell, str):
        return ""
    # Labels and errors are user-visible text, never spreadsheet formulae.
    prefix = "'" if cell.startswith(("\t", "\r", "\n")) or cell.lstrip().startswith(("=", "+", "-", "@")) else ""
    return prefix + cell


def _bracket(raw):
    if (isinstance(raw, list) and len(raw) == 2 and
            all(isinstance(index, int) and not isinstance(index, bool) for index in raw) and 0 <= raw[0] < raw[1]):
        return raw
    return "", ""


def _cells(row, check):
    evidence = row["evidence"]
    status = evidence.get("measurement_status")
    excluded = row.get("excluded_false_registration")
    impact = check(row) if not excluded else None
    outcome = ("excluded" if excluded else "conditional_estimate" if impact is not None
               else "withheld" if status == "withheld" else "not_export_eligible")
    coordinates = ("",) * 6 if impact is None else (
        impact["x_mm"], impact["y_mm"], *impact["x_bounds_mm"], *impact["y_bounds_mm"],
    )
    return (
        _text(evidence.get("session_id")), _text(evidence.get("shot_id")), _text(row.get("saved_at_utc")),
        _text(evidence.get("player_id")), _text(evidence.get("player_label")),
        _text(evidence.get("club_id")), _text(evidence.get("club_label")),
        _text(row["provenance"].get("source")), _text(status), outcome, _text(excluded),
        _text(evidence.get("failure_reason")), _text(evidence.get("calibration_id")),
        _text(evidence.get("algorithm_version")), *_bracket(evidence.get("departure_bracket_indexes")),
        *coordinates, "not_validated",
    )


class _CsvOutput:
    @staticmethod
    def write(value):
        return value


def selected_live_rows(archive, data):
    """Validate a session or an exact list of its saved automatic shots."""
    if not isinstance(data, dict) or set(data) - {"session_id", "shot_ids"} or not _identity(data.get("session_id")):
        raise ValueError("Choose one original local automatic-shot session")
    session_id = data["session_id"]
    rows = archive.iter_shots("real_live", filters={"session_id": session_id}, include_excluded=True)
    if "shot_ids" in data:
        selected = data["shot_ids"]
        if (not isinstance(selected, list) or not 1 <= len(selected) <= 200 or
                not all(map(_identity, selected)) or len(set(selected)) != len(selected)):
            raise ValueError("Choose 1 to 200 distinct shots from the selected session")
        wanted = set(selected)
        # Verify the selection before opening the response. A stale selection must not produce an incomplete CSV.
        chosen = []
        for row in rows:
            shot = row["evidence"].get("shot_id")
            if shot in wanted:
                chosen.append(row)
                wanted.remove(shot)
                if not wanted:
                    break
        if wanted:
            raise ValueError("At least one selected shot does not belong to this session")
        rows = iter(chosen)
    first = next(rows, None)
    if first is None:
        raise ValueError("No automatic-shot results exist in this session")
    return session_id, chain((first,), rows)


def render_csv(rows):
    """Emit the same conservative CSV in standalone and ZIP exports."""
    output = writer(_CsvOutput())
    check = live_estimate_export_check()
    yield "\ufeff" + output.writerow(_HEADER)
    for row in rows:
        yield output.writerow(_cells(row, check))


def live_result_csv(archive, data):
    """Return the standalone CSV with the exact selected session rows."""
    session_id, rows = selected_live_rows(archive, data)
    return session_id, render_csv(rows)
