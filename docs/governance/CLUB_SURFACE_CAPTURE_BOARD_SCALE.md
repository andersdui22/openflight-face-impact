# Recorded club surface: keep capture scale and saved optics separate

Base is 4826b58173f62b35b7ca1e6004f677f3488e1491, draft #426. This
owner-authorized calibration follow-up changes only the recorded club
review pipeline, its navigation and tests. No benchmark or physical gate
changes.

The board used to fit the saved camera optics is provenance for that fit,
not the scale of a later club clip. The marker review now retains its club
board dimensions. The face review and original view plan use that geometry
and exact saved optical bytes and reject a conflicting club pitch. Legacy
marker reviews without clip scale still refer to the original optics board
as before. This does not rescale saved points or mutate camera optics.

When saved marker frames are reused, the guide requests exact frame and
ordered checkerboard receipts to preselect the axes. Existing callers keep
the original plan response format. Operators still confirm the
physical axes and choose observable face landmarks. The existing texture
suggestions in fitting frames are not independent checks. The independent
physical span, separate fitting/check points and tolerances are unchanged.

A completed named surface review uses the existing draft transfer into Live
Face Impact setup. It requires the existing correspondence and ball evidence
checks before saving, and preserves any existing setup until explicitly
replaced. No program output asserts physically validated impact.
