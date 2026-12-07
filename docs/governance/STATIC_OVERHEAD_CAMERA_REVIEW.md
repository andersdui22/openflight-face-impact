# Review the relative geometry of two fixed cameras

This developer endpoint reviews two saved local checkerboard clips. It does
not open either device, replace the primary camera, save a calibration, or
calculate a golf result. The ELP continues to own the live shot path.

In the desktop app, fit each camera separately under **Settings → Calibration**,
then open **Review two fixed cameras** on the same page. For each side choose a
saved checkerboard clip and a frame, read its corners and select the order
matching the physical board. Confirm the pair, use at least three fitting pairs
and two different check pairs, and confirm the measured pitch. All steps are
in-app; the optics and pair selections are session-only. This panel reads
saved clips and does not start either camera. The following steps also document
the developer API used by this panel.

1. Calibrate each lens independently in the **actual** camera mode used for its
   clip. Measure the checkerboard pitch across several squares after print or
   at the current display zoom. Mark the physical origin and axis directions
   outside the inner-corner field; a plain checkerboard is not an oriented
   target by itself.
2. Keep the two cameras fixed. For each pose, hold the board still and record it
   from both positions. A pair does not need clock synchronization for this
   static review, but it does need the same stationary physical board. Use
   three or more distinct fit poses with changes in tilt and at least two
   different held-out poses. Both cameras must see all inner corners. You can
   use one short clip per camera per pose: without moving the board, capture
   the primary and secondary in turn, then adjust the board for the next pair.
3. For each chosen frame request the existing `multiview-board-annotation`
   action. Select the zero-based `board_choices` entry matching the marked
   origin and axes. Do not select the same ordinal blindly across cameras.
4. Call `POST /api/face-impact/camera-setup/static-camera-pair-review` through
   the same loopback/authorization path as the portable desktop app. The JSON
   keys are `id`, `secondary_id`, `primary_optics_candidate_json`,
   `secondary_optics_candidate_json` (the two serialized optics candidates),
   `measured_pitch_confirmed` (true), `fit_pairs`, and `held_out_pairs`. Each
   pair has `primary`, `secondary` and
   `same_static_board_and_order_confirmed` (true). The two selections each have
   `index`, `frame_sha256` and `orientation_choice`. Optionally add
   `recording_id` to a selection to use a short clip for that pose; it must
   match its camera's bound optics and mode.
5. Check every held-out cross-camera projection, not just the fit residual.
   The JSON is a review candidate only: the transform maps primary optical
   XYZ to secondary optical XYZ, in the supplied board's unit scale. It records
   the two reference recording IDs, optical revisions and native modes, plus
   both source recording IDs, selected indexes and hashes per pair. There is no motion timing result, clubface zero or verified accuracy.

The fit uses fixed intrinsics and a robust joint reprojection refinement;
independent board poses in both directions score the held-out views. The
implementation refuses reused frames/corners, mismatched optics, ambiguous
or out-of-view boards, insufficient diversity and a cross-camera RMS above
0.75 pixels. It does not infer a physically qualified result from a small
residual. Restaging the setup, changing focus or changing the native mode
requires a new review. A marked reference board cannot define the shape,
centre or sweet spot of a curved driver face.

## Optional stationary ball developer check

In the same authorized request, include `stationary_ball_check` with
`primary`, `secondary`, `same_unmoved_ball_confirmed` (true), the measured
`measured_ball_radius_mm`, and engineering limits `min_parallax_deg`,
`max_ray_separation_mm`, and `max_same_center_delta_mm`. Choose independent
finalized original ball recordings, not checkerboard or shot diagnostic
recordings. Each side specifies `recording_id`, `index`, `frame_sha256`,
`center_hint_xy_px`, and `radius_hint_px` in original pixels. The hints only
select a search region; the helper redetects an optical rim from each verified
raw raster using the existing conservative contour gates.

Use the same stationary ball and fixed camera positions as the pair geometry.
A separate optical range from each view and geometric triangulation must agree
within the supplied limits. The receipt includes both original IDs/checksums,
rim sample counts, those three conditional estimates, and disagreement
diagnostics. The API does not save the receipt or produce a live contact or
clock result. There is no assumption of time synchronization or physical
accuracy. The check is optional: omit the packet for existing board-only review.

## Optional sensitivity to fitting pairs

With four to six fitting pairs, check **Check sensitivity to individual fitting
pairs** in the desktop review (or pass the boolean `include_fit_sensitivity`).
The ordinary fit and independent check results remain unchanged. The diagnostic
repeats the fit while omitting one fitting pair at a time; it never reassigns or
fits an independent check pair. It reports the largest observed shift of the
overhead camera centre in primary-camera coordinates, and the largest rotation
change. An unresolved subset is reported, not silently counted as stable.
These changes describe the model under the selected inputs, not a physical
uncertainty bound, a calibrated timing relation, or permission to use either
camera for live impact.
