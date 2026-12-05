# Saved shot analytics

Open Review calibrated contact evidence and metric history without loading a
recording, then refresh. Live outcomes are separate from calibrated-input
contact estimates. A live shot can be reopened from its metadata even when
normal mode retained no frames. Use date, player, club and session filters.
In Automatic shot history, mark an incorrect registration to exclude it from
the included list. Open Excluded registrations, select the saved shot and
choose Restore selected registration to bring just that row back. This view
uses the saved exclusion timestamp, so the same history is available after
reopening the app. While excluded, the row stays out of normal history and
statistics. This does not erase raw recordings or edit other shots.

The heatmap uses only comparable saved estimates for the selected player,
club and calibration in the displayed page. Compare two session/club groups
without pooling their different calibrations; the UI labels this distinction.
A withheld or uncalibrated shot never supplies a zero or a heatmap coordinate.
Historical player and club IDs are preserved even when their labels change.
Browser and archive fixtures use synthetic data only. There is no physical
accuracy claim or new persistent store.

## Transfer automatic shot history

In Automatic shot history, apply a session filter and optionally narrow it
by player, club or date. Export saves supported metadata from that local
session, including excluded registrations, as a versioned file. It reports
an error rather than truncating above 100 rows or 64 KiB. The backup contains
no frames, calibrated impact coordinates, attachments or profile definitions.

On the receiving installation, preview the backup before using Add. Existing
local or imported rows are never overwritten. Reopen saved imports in the
backup panel, separate from included or excluded local shot history. Original
shot/session IDs and exclusion timestamps are shown as imported metadata,
not as locally verified evidence eligible for analytics. This version
supports automatic outcomes with withheld measurements. Keep the profile
backup separate when moving player or club definitions.
