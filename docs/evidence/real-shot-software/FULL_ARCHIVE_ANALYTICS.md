# Archive analytics for calibrated-input estimates

Open the existing metric history and apply player, club, date or session
filters. Load the full archive report. Counts cover every matching review,
including withheld evidence and rejected records. Eligible samples are
grouped by player, club, calibration, geometry revision, outline, recording
source and hypothesis method. Identical frame pairs within a group count
once. The report never combines incompatible model spaces.

The existing SQLite archive is queried read-only and by chunks. The response
displays up to 24 recent compatibility groups and up to 24 recent sessions
per group; those display limits do not truncate the aggregated counts,
covariance, distance or grouped heatmaps. Refine the existing filters to find older
groups or sessions. No extra history store is used.

The reported mean, covariance, RMS spread and heatmap concern conditional
estimates. They describe neither physical accuracy nor instrument
repeatability. There is no physically validated admission path and no
physical statistics are emitted.

The dashed one-standard-deviation ellipse uses the eigenaxes of population
covariance about the estimate mean. It is hidden for collinear or identical
estimates, is not a confidence region, and does not assume a coverage rate.
The separate mean radial distance is measured from the model origin.

An archive actively receiving or deleting reviews can change during report
generation. The report does not hold a long-lived database lock; reload after
changes settle for a repeatable comparison.
