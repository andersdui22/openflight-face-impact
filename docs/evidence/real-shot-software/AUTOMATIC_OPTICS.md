# Automatic Calibration Engine: optics selection and in-session reuse

After recording a checkerboard, open Prepare camera and clubface calibration
and enter the measured square size and inner corner counts. Find suitable
frames and fit optics scans at most 36 distributed recording frames, checks
their stored raw payload hashes, and accepts only complete detected boards.
Duplicate luminance and near-identical projected boards cannot populate the
fit or held-out splits. The existing fitter still verifies pose diversity and
held-out reprojection error. This is a software candidate and not calibration
or accuracy validation on physical equipment.

The existing manual-index flow is still available. Fitting and held-out
indices are shown for the automatic path and included in the exported,
digest-bound candidate. Open a separate marker recording using the exact same
camera and native mode, and select Use optics fitted in this session in the
multi-view review. No JSON exchange is needed in this path. No inference of
physical marker IDs, face centre, curvature or measured contact occurs.

Evidence: 29 focused Python regressions and a Chromium workflow passed with
synthetic inputs. The tests cover held-out split, duplicate handling, dark or
insufficient views, hash failure, compatible in-session reuse, and rejection
of a different mode. Physical access and private benchmark use are deferred.
