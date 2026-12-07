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

### Extra fitting original when a marker is hidden

When board-only selection finds an unused distinct original, the guide
preselects one extra fit frame for possible manual review. Its rank uses
board projection diversity, never detected marker identities or a fit
residual. Review is offered only after the three fitting originals have
been annotated, if a marker still lacks fitting observations and before
the first fit is attempted. Its role is fitting only; neither independent
check frame is replaced or promoted. The operator must confirm the board
axes and mark only visible dots in the extra image. All previous fit and
check requirements still apply.

### Isolated clipped original dots

Calibration suggestions now try the pre-existing clipped-lobe fit when
the ordinary subpixel fit cannot be made. The second fit sees the same
detected component and requires both independent pixel subsets and
balanced unsaturated support around the bright core. No clipped pixel is
treated as a measured brightness. The source label identifies a subpixel
candidate from unsaturated edges. When that narrower model cannot fit,
the previous component centroid remains a coarse suggestion, not a
subpixel observation. Candidate count, raw-frame identity, geometric
matching, human confirmation and fit/held-out separation are unchanged.

On the synthetic clipped bootstrap fixture, 12 of 15 candidates on the
known marker pattern qualified; the other three stayed coarse candidates.
The synthetic point errors are not accuracy figures for a physical club.

### A more useful first fitting image

In the desktop marker guide, board selection still fixes the fitting and
independent check sets by geometry first. Only the order of the already
chosen fitting originals may change: if the first has no usable hint and
exactly one other shows four or five small, contrasting components
outside the expanded checkerboard, that other frame opens first.
The earlier board-fit metrics, supplemental view and independent checks
do not change. The prompt describes possible reflections, not marker
identities; the operator still confirms board axes and marks every anchor
dot on the original. Ambiguous or clipped board geometry keeps the
original fitting order.
