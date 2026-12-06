"""Extract and validate one specific rescued profile without modifying local data."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import PurePosixPath
from zipfile import ZipFile

from .recovered_optics_review import review_recovered_optics

SCHEMA = "openflight-calibration-rescue-v1"
CLUBS = "openflight.face-impact.player-club-profiles.v2"
LEGACY = "openflight.face-impact.club-marker-profiles.v1"
MAX_MANIFEST = 2 * 1024**2
MAX_PROFILE = 16 * 1024**2
MAX_RESCUE_BYTES = 64 * 1024**2


class _Rescue:
    def __init__(self, archive):
        members = [item for item in archive.infolist() if not item.is_dir()]
        self.archive = archive
        self.entries = {item.filename: item for item in members}
        if len(self.entries) != len(members) or len(members) > 1024 or any(
            self._unsafe_path(name) for name in self.entries
        ):
            raise ValueError("Invalid or repeated calibration export entry")
        self.hashes = {}
        for line in self._read("SHA256SUMS.txt", MAX_MANIFEST).decode("ascii").splitlines():
            digest, space, name = line.partition("  ")
            if (not space or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
                    or name not in self.entries or name in self.hashes):
                raise ValueError("Invalid calibration export SHA-256 manifest")
            self.hashes[name] = digest
        if set(self.hashes) != self.entries.keys() - {"SHA256SUMS.txt"}:
            raise ValueError("Calibration export SHA-256 manifest is incomplete")

    @staticmethod
    def _unsafe_path(name):
        path = PurePosixPath(name)
        return (path.is_absolute() or "\\" in name or ":" in name
                or ".." in path.parts or path.as_posix() != name)

    def _read(self, name, maximum):
        entry = self.entries.get(name)
        if entry is None or not 1 <= entry.file_size <= maximum:
            raise ValueError("Missing or oversized calibration export entry")
        return self.archive.read(entry)

    def read(self, name, maximum):
        """Read a bounded member and confirm its SHA-256."""
        raw = self._read(name, maximum)
        if sha256(raw).hexdigest() != self.hashes.get(name):
            raise ValueError("Calibration export entry failed SHA-256")
        return raw

    def json(self, name, maximum):
        """Read a verified JSON object."""
        data = json.loads(self.read(name, maximum))
        if not isinstance(data, dict):
            raise ValueError("Invalid calibration export object")
        return data


def _profile_rows(storage):
    roster, legacy = storage.get(CLUBS, {}), storage.get(LEGACY, [])
    if not isinstance(roster, dict) or not isinstance(legacy, list):
        raise ValueError("Invalid calibrated club roster in backup")
    named = roster.get("profiles", [])
    if not isinstance(named, list):
        raise ValueError("Invalid named club roster in backup")
    return [*named, *legacy]


def _candidate(storage, club_id, identity, mode):
    profiles = _profile_rows(storage)
    found = [row for row in profiles if isinstance(row, dict) and row.get("id") == club_id
             and row.get("camera_identity") == identity and row.get("mode") == mode]
    if len(found) != 1 or not isinstance(found[0].get("calibration_json"), str):
        raise ValueError("Choose exactly one matching saved club and mode with optics")
    raw = found[0]["calibration_json"]
    candidate = json.loads(raw)
    if not isinstance(candidate, dict) or not isinstance(candidate.get("recording_id"), str):
        raise ValueError("Saved profile is missing original calibration provenance")
    return raw, candidate


def _selector(profile, club_id):
    if (not isinstance(profile, int) or isinstance(profile, bool) or not 1 <= profile <= 1024
            or not isinstance(club_id, str) or not 1 <= len(club_id) <= 128):
        raise ValueError("Select an exported profile and saved club")


def _storage(rescue, prefix):
    exported = rescue.json(f"{prefix}/openflight-calibration.json", MAX_PROFILE)
    if exported.get("schema") != SCHEMA or not isinstance(exported.get("storage"), dict):
        raise ValueError("Unsupported calibration rescue export schema")
    return exported["storage"]


def _review_selected(rescue, profile, club_id, active_identity, active_mode):
    prefix = f"profile-{profile}"
    raw, candidate = _candidate(_storage(rescue, prefix), club_id, active_identity, active_mode)
    receipt = rescue.json(f"{prefix}/export-result.json", MAX_MANIFEST).get("evidence")
    if not isinstance(receipt, list):
        raise ValueError("Calibration export has no checksummed evidence index")
    matching = [i for i, row in enumerate(receipt, 1)
                if isinstance(row, dict)
                and row.get("recording_id") == candidate["recording_id"]
                and row.get("candidate_sha256") == candidate.get("candidate_sha256")
                and row.get("status") == "verified_selected_original_payloads"]
    if not matching:
        raise ValueError("Saved calibration has no original frame evidence to validate")
    # Several clubs may share the same saved optics and export receipts.
    # The first matching set still has to verify every original frame.
    folder = f"{prefix}/fit-evidence/{matching[0]}"
    consumed = 0

    def read_frame(name, length):
        nonlocal consumed
        consumed += length
        if consumed > MAX_RESCUE_BYTES:
            raise ValueError("Selected calibration evidence exceeds the review size limit")
        return rescue.read(f"{folder}/{name}", length)

    checks = review_recovered_optics(
        raw, rescue.json(f"{folder}/frames.json", MAX_MANIFEST),
        active_identity=active_identity, active_mode=active_mode, read_frame=read_frame,
    )
    return checks, raw


def review_rescue_zip(source, *, profile, club_id, active_identity, active_mode):
    """Review an operator-selected named club and reproduce its original optical fit."""
    _selector(profile, club_id)
    with ZipFile(source) as archive:
        checks, _ = _review_selected(
            _Rescue(archive), profile, club_id, active_identity, active_mode,
        )
        return checks


def _compatible_choices(rescue, active_identity, active_mode):
    sources = {}
    for name in rescue.entries:
        match = re.fullmatch(r"(profile-([1-9][0-9]{0,3}))/openflight-calibration\.json", name)
        if match and int(match[2]) <= 1024:
            sources[int(match[2])] = match[1]
    declared = sum(
        rescue.entries[f"{prefix}/openflight-calibration.json"].file_size
        for prefix in sources.values()
    )
    if declared > MAX_PROFILE:
        raise ValueError("Saved profile selection exceeds the review size limit")
    choices = []
    for profile, prefix in sorted(sources.items()):
        for row in _profile_rows(_storage(rescue, prefix)):
            if (not isinstance(row, dict) or row.get("camera_identity") != active_identity
                    or row.get("mode") != active_mode
                    or not isinstance(row.get("calibration_json"), str)):
                continue
            club_id, label = row.get("id"), row.get("club")
            _selector(profile, club_id)
            choices.append({
                "profile": profile, "club_id": club_id,
                "club": label[:80] if isinstance(label, str) else None,
            })
    identifiers = {(row["profile"], row["club_id"]) for row in choices}
    if len(choices) > 40 or len(identifiers) != len(choices):
        raise ValueError("Calibration backup contains too many or duplicate matching profiles")
    return choices


def _optics_only(raw):
    saved = json.loads(raw)
    candidate = {key: saved[key] for key in ("schema", "recording_id", "camera_identity", "mode")}
    candidate["board"] = {
        key: saved["board"][key] for key in ("columns", "rows", "square_size_mm")
    }
    candidate["optics"] = {
        key: saved["optics"][key]
        for key in ("camera_matrix", "distortion", "fit_rms_px", "held_out_rms_px")
    }
    for role in ("fit_images", "validation_images"):
        candidate[role] = [{key: row[key] for key in ("index", "sha256")} for row in saved[role]]
    candidate.update(geometry=None, metric_impact_ready=False, physically_validated=False)
    canonical = json.dumps(candidate, sort_keys=True, allow_nan=False, separators=(",", ":"))
    candidate["candidate_sha256"] = sha256(canonical.encode()).hexdigest()
    return json.dumps(candidate, sort_keys=True, allow_nan=False, separators=(",", ":"))


def preview_rescue_zip(source, *, active_identity, active_mode, selection=None):
    """Return original verified optics or ask for one matching club, without saving."""
    if selection is not None and (not isinstance(selection, dict)
                                  or set(selection) != {"profile", "club_id"}):
        raise ValueError("Select only the exported profile and saved club")
    with ZipFile(source) as archive:
        rescue = _Rescue(archive)
        if selection is None:
            choices = _compatible_choices(rescue, active_identity, active_mode)
            if not choices:
                raise ValueError("No matching saved optics for this camera and exact native mode")
            if len(choices) != 1:
                return {
                    "optics_status": "choose_matching_profile", "choices": choices,
                    "archived": False, "physically_validated": False, "metric_impact_ready": False,
                }
            selection = choices[0]
        profile, club_id = selection["profile"], selection["club_id"]
        _selector(profile, club_id)
        checks, raw = _review_selected(rescue, profile, club_id, active_identity, active_mode)
        return {**checks, "optics_candidate_json": _optics_only(raw), "archived": False}
