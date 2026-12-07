# Guided marker-geometry views

1. Reuse an existing optics fit for the same opened camera and exact native
   mode. The fit source and marker recording must be different.
2. Keep the measured checkerboard rigidly fixed to the club, with the full
   board and dots visible. Use the existing checkerboard capture to keep a
   separate clip of the assembly held at different positions and tilts. Do not
   move the club independently of the board.
3. Open that original clip. In **Review multi-view marker geometry**, confirm
   the rigid mounting and choose **Suggest three fitting and two independent
   check frames**. The app first scans up to 36 original frames with hash, luma
   and near-identical projected board checks, and preflights every proposed pose.
   If there are too few qualified views, it checks a denser sample of the same
   clip. The split uses board features
   only and is reserved before marker observations.
4. Open each suggested frame from the new list, confirm physical board origin
   and axes, and click the same visible marks. The guided plan does not
   provide model-assisted labels; reserved check frames cannot be moved to
   the fitting split. Existing manual replay-frame annotation is still
   available, including extra views if one of the dots was obscured. Legacy
   assisted matching cannot use a held-out frame as a labelled anchor.
5. The existing calibrated multi-view fit validates board pose, parallax and
   separately reviewed marker projections. A useful board view is not proof
   of visible markers, validated physical precision, camera synchronization,
   or a named physical face centre. No club or camera profile is overwritten.

The synthetic regression renders a known checkerboard, selects five exact
native-image payloads and reconstructs both planar and elevated marker
layouts. The mapped face datum and physical impact are not established by this
step.
