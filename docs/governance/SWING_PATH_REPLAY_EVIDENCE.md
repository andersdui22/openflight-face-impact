# Original-frame input for conditional Swing Path review

A development-only review can reuse the existing independent ball-departure
check and a calibrated, four-pose original replay window, without relying
on estimated sole crossing. It compares motion of the *same face origin*
against the target direction within the ground plane. It uses no frame-rate
or exposure-time assumption. It never writes a dashboard result.

The new adapter requires separate positive XYZ position bounds for these
four actual source receipts, tied to the exact camera/club pose revision and
ground reference revision. The independent target direction bound and
golfer hand remain prerequisites from the existing direction solver.
Missing bounds or poses, repeat payload/luma, mixed or gapped deliveries,
other calibrations, and a disappearing ball without corroborated motion all
withhold the result. The contract checks these associations; it does not
prove that supplied bounds originated from a physical validation.

The current ground-board held-out error and club-fit residuals are pixels.
The ground-plane held-out residual is a distance to the plane, not a bound
on in-plane target direction. None can currently fill the missing physical
fields. A future validation can use the existing ELP: independently check
a measured target line and held-out translations of the same club face origin
at relevant depths/heights; validate the dynamic case separately from static
repeatability. Until then, ordinary Replay and Live Training do not use
this development entry point.

```sh
uv run --extra camera pytest -q tests/test_recorded_swing_path.py \
    tests/test_contact_swing_path.py tests/test_recorded_ground_workflow.py
```

### Uncertainty in the plane orientation

The conditional solver now requires an independently established, strictly
positive upper bound on the plane-normal angle, in the same reviewed metric
frame. The separate target direction bound must include that plane's effect
on the target vector. A fit residual in pixels or a distance to the fitted
plane is neither of these angle bounds. A missing bound (or placeholder
zero) cannot authorize a classification.

For each of the three observed approach, departure and exit segments, let
d be the nominal metric 3D displacement, e1 and e2 the endpoint position
bounds and beta the normal-angle bound. If P is the nominal plane projector
and Q is the true one, then the spectral norm of Q−P is bounded by sin(beta)
and Q cannot amplify a perturbation. Thus the error in the projected segment
is bounded in millimetres by `e1 + e2 + sin(beta) × length(d)`. Where the
projected segment is sufficiently long and forward, its angular aperture is
the arcsine of this radius divided by the nominal projected length.

Add the separate target aperture, even though the plane error can be shared;
the sum is a conservative bound, not a statistical confidence interval.
Neither vector's projection onto the nominal plane can increase its angular
deviation from its nominal direction for a supported forward interval.
Projecting two vectors from the oriented true plane onto the nominal plane
preserves the sign of their cross product because the normals' dot product
is positive. The solver abstains when the interval can extend past forward
motion, touches a non-neutral classification boundary, or the three
segments do not agree. A rapidly rising club may therefore be unresolved
even when an otherwise identical level trajectory is classifiable. This
is conditional geometric review only, not a measured angle, a Live Training
output, a timing source or physical validation.

## Repeatability at fixed setup

The Ground Plane Setup can now compare its reviewed board axes with two
nearby original images in the same complete recording. Confirm that the
camera, board and physical target did not move. The second and third
observations must have distinct luminance within the board itself. The
originally confirmed axis assignment is carried forward only when a
unique corner ordering matches in image space; recognizable board drift
withholds the check. Each comparison pose separately uses the existing
fit/held-out corner split.

The result gives the largest change from the original fitted normal and
target direction and plane offset at the original board reference point.
These are conditional repeatability figures with shared optics and a
shared board, **not** independent physical error bounds. They are not fed
into Swing Path classification and no ground-reference revision changes.

## Selecting stationary-ball originals after repeated payloads

If the manual spacing picks a duplicate, the stationary-ball panel can choose
the closest distinct originals on either side of the current original, up to
eight frames in each direction. The center stays fixed. The alternatives must
be different from the board frame and from each other by payload hash.
Switching the selection clears any prior pixel marks and stationarity check;
the operator still reviews the originals. The backend still re-reads all
selected source payloads and rejects repeated local ball luminance. Distinct
payloads are not evidence of independent sensor exposures or ground contact.
