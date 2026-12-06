"""Extract and validate one specific rescued profile without modifying local data."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import PurePosixPath
from zipfile import ZipFile

from .recovered_optics_review import review_recovered_optics

SCHEMA = "openflight-calibration-rescue-v1"
CLUBS = "openflight.face-impact.player-club-profiles.v2"
LEGACY = "openflight.face-impact.club-marker-profiles.v1"
MAX_MANIFEST = 2 * 1024**2
MAX_PROFILE = 16 * 1024**2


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


def _candidate(storage, club_id, identity, mode):
    roster, legacy = storage.get(CLUBS, {}), storage.get(LEGACY, [])
    if not isinstance(roster, dict) or not isinstance(legacy, list):
        raise ValueError("Invalid calibrated club roster in backup")
    named = roster.get("profiles", [])
    if not isinstance(named, list):
        raise ValueError("Invalid named club roster in backup")
    profiles = [*named, *legacy]
    found = [row for row in profiles if isinstance(row, dict) and row.get("id") == club_id
             and row.get("camera_identity") == identity and row.get("mode") == mode]
    if len(found) != 1 or not isinstance(found[0].get("calibration_json"), str):
        raise ValueError("Choose exactly one matching saved club and mode with optics")
    raw = found[0]["calibration_json"]
    candidate = json.loads(raw)
    if not isinstance(candidate, dict) or not isinstance(candidate.get("recording_id"), str):
        raise ValueError("Saved profile is missing original calibration provenance")
    return raw, candidate


def review_rescue_zip(source, *, profile, club_id, active_identity, active_mode):
    """Review an operator-selected named club and reproduce its original optical fit."""
    if not isinstance(profile, int) or isinstance(profile, bool) or profile < 1:
        raise ValueError("Select an exported profile and saved club")
    if not isinstance(club_id, str) or not club_id:
        raise ValueError("Select an exported profile and saved club")
    with ZipFile(source) as archive:
        rescue = _Rescue(archive)
        prefix = f"profile-{profile}"
        exported = rescue.json(f"{prefix}/openflight-calibration.json", MAX_PROFILE)
        if exported.get("schema") != SCHEMA or not isinstance(exported.get("storage"), dict):
            raise ValueError("Unsupported calibration rescue export schema")
        raw, candidate = _candidate(exported["storage"], club_id, active_identity, active_mode)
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
        folder = f"{prefix}/fit-evidence/{matching[0]}"
        return review_recovered_optics(
            raw, rescue.json(f"{folder}/frames.json", MAX_MANIFEST),
            active_identity=active_identity, active_mode=active_mode,
            read_frame=lambda name, length: rescue.read(f"{folder}/{name}", length),
        )
