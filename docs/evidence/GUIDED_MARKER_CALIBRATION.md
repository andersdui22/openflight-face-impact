# Guided marker review in Windows Calibration

Open a saved club-and-board recording in Replay & Recordings and go to
Settings → Calibration → Review multi-view marker geometry. Use compatible
optics and confirm that the board was rigidly attached to the club.
Choose the suggested three fitting views and two independent check views.

The desktop guide opens the first fitting image and advances after the
operator adds observations. The view hash must match the plan. A failed
lookup leaves the view unreviewed and may be retried through its Fit or
Check button. The guide keeps fitting and check views separate, resets
unconfirmed orientation and clicks between images, and does not change
the application's calibration criteria.

Board orientation and visible marker identities still require operator
confirmation. This does not auto-label partly visible dots, replace a
held-out view, fit geometry without a separate action, save any club
profile, or establish physical measurement accuracy.

## When a dot is missing in one view

The desktop workflow counts observations of each label before enabling Fit.
Finishing the five suggested views does not mean all the labels were seen
often enough. Each of four or five observed labels needs at least three
fitting observations and two independent checks, matching the solver.

The app identifies the label and missing role. Only add the mark if it is
visible, or use another original image in the same role. A repeated frame
or a check already used for assisted annotation cannot increase support.
Counts allow the separate geometry test; they are not a physical or metric
accuracy claim. The imported annotation path is unchanged.

Use **Edit frame** beside a reviewed image to correct its marker observations
without deleting the others. The guide reopens the exact original and
checks the previously confirmed checkerboard axes before loading the saved
points. Fitting or check role stays fixed. Cancel preserves the previous
version; **Save corrected frame** is explicit and updates only that view.

When exactly one saved optics fit applies to a different recording from
the same camera and native mode, **Use matching saved optics and suggest
views** starts the desktop guide in one action after rigid attachment is
confirmed. It uses that same fit for the plan and initial original image.
The fit is scoped to the current review; it does not refit the camera or
write a profile. No automatic offer is made for conflicting saved fits,
a mismatched mode, or the optics recording itself.
