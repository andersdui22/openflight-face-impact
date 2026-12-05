# Optional local visual files in 3D Club Studio

Open a supported model and expand **Saved visual files for named clubs**.
Select the club before saving this opened file. One local visual copy per
named club is retained in the renderer's IndexedDB. You can reopen, explicitly
replace, or remove that copy. The app does not change or delete the original.
The existing input size and file-format checks still apply.

Restoring a stored copy goes through the same importer and must produce the
saved source SHA-256 before it is shown. Viewing a model never selects a live
club, applies optics, restores mesh annotations as observations, or creates
metric evidence. This IndexedDB store is independent of the existing named
profile and conditional review data. Guest sessions have no permanent model
copies; visual files are not included in the portable reference-only backup.
Removing a named club also requests removal of its local copy, after the
existing deletion confirmation, and reports a storage failure separately.

A Chromium workflow with the real local importer demonstrates saving a
synthetic model, isolation between two clubs, reopening exact bytes after a
page reload, rejecting a local identity mismatch, and explicitly removing the
copy without changing club calibration. No imported model or physical golf
measurement is validated by these tests.
