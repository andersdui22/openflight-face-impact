# Guided marker identity suggestion

When the measured marker layout looks symmetric, geometry may support more
than one label assignment even with calibrated optics. In the Club Library
live setup, the operator can select a physically known label in its saved
slot menu. A suggestion can then use that assignment to restrict the search.
Anchor choices are local to the current setup, not saved on their own.
Typed bulk edits, loaded profile labels, and computer-suggested labels do
not become evidence for the next suggestion.

Each supplied anchor must identify a distinct existing saved image slot and a
distinct measured label. The suggestion considers only assignments consistent
with those anchors. The same pose ambiguity, fit and separation limits apply
to the remaining assignments; the app withholds a suggestion if those still
do not establish a unique order. A physical label entered incorrectly by
the operator can still describe a symmetric alternative. Confirm every
suggested marker against the physical club before explicitly saving;
the app never confirms or saves a proposal automatically. This does not
change shot admission or qualify physical Face Impact accuracy.

The synthetic symmetric-reference regression covers the unanchored ambiguity,
a correct known anchor, invalid/duplicate anchors, a geometrically
contradictory pair, and refusal to promote proposal inputs to a saved
calibration.

### Use in the desktop-guided marker workflow

The first fitting image in the guided plan can be an anchor only after all
four or five visible dots have been marked by hand and saved with confirmed
board axes. An anchor that used reflection suggestions stays ineligible.
Queue the other two fitting originals after confirming the physical board
axes on each. The two check views and any frame outside the current plan
cannot be queued. A suggestion becomes a fitting coordinate only if the
person reviews the image and confirms that individual visible dot.
Suggestions never transfer to a held-out view or establish a physical
measurement. The same geometry constraints and fit/check gate still apply.
