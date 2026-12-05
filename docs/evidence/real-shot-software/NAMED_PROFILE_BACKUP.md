# Backup and restore named profile references

Open Named profile backup in the existing Club marker profiles panel, or
in the recording workspace with no camera connected. Download a portable
local JSON backup for named players and their clubs. It contains names,
IDs, the camera identity and mode needed for matching, and ordered image
reference pixels. Keep it private if device identities are sensitive.

The restore preview validates the version and shows additions, unchanged
entries and identity conflicts before writing. **Add profiles** adds only
unambiguous new entries. If the local bag changes after the preview, the
app shows a fresh one and requires another explicit click. Existing
calibration and reviewed geometry are preserved on the original profiles.
No silent merges, name remapping, camera changes or automatic selection.

This is a reference backup, not a full system snapshot. It excludes
guest data, current active state, optics and geometry attachments, raw
recordings, estimates and session history. Restored references do not
become compatible until the exact original camera mode is selected.
