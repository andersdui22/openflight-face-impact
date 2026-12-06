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
