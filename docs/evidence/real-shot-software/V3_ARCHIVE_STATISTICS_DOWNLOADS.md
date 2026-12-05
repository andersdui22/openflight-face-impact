# Download the filtered archive's conditional statistics

In Statistics or the compatible Replay review, apply the player, club,
session and date filters, then load full-archive analytics. The **Download
statistics JSON** button preserves the applied filters, overall counts,
reported groups, session summaries, heatmap bins and truncation flags.
**Download statistics CSV** provides one summary row per reported group
and per reported session. The files are generated locally from the
visible report.

Distances and means in these exports are projected face-plane estimates,
not arc length or physically validated impact points. The existing
compatibility groups and report caps apply; the JSON records the caps'
effects. The CSV keeps absence of dispersion or other data blank. It
preserves signed numerical values and quotes user-entered labels as text.

Neither download contains individual shot positions, clips, original
frames or physical statistics. The existing recording and history
exports are separate and unchanged. Browser tests inspect both downloaded
files and confirm that changing applied filters clears the old export.
