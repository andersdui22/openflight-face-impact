# Optional measured landmark review in Club Studio

This V3 software-only path continues the conditional 3D scan-registration
foundation in draft #112. It is an optional local review, not a way to infer
physical dimensions from a picture or scan.

1. Open a supported mesh in Studio. Where point picking is available, place
   labelled annotations; enable **Show additional measured landmarks** for
   separate points beyond the marker and face labels. The transmitted source
   coordinates come from the preview's actual mesh triangle picks.
2. Enter and review separately measured scale spans. Use four distinct picks and
   the existing independent scale check. The landmark review is disabled until
   the current scale evidence passes.
3. For each used label, assign **Fit** or **Held-out** and enter its separately
   measured XYZ in millimetres in one face frame (+X toe, +Y crown, +Z outward).
   Use at least four noncoplanar fit points and at least three other,
   noncollinear held-out points. The held-out group cannot establish scale.
4. Identify the measured frame and the separate scale, fit and held-out
   evidence; enter a registration error limit and confirm the correspondences.

The local read-only action recomputes scale from the submitted spans, fits only
a proper fixed-scale transformation, and reports fit and reserved residuals
only when the request passes. No profile writes, camera interactions, or live
estimate changes. The UI binds results to the current uploaded mesh digest and
all current submitted evidence; changing the mesh, picks, scale or entered
measurements clears or hides the older result. This is a stateless check, not
a backend attestation that supplied coordinates or measurement IDs are true.

The browser fixture picks points on a generated mesh with two noncoplanar
panels, uses analytically known measurements for its fixture, receives the
real local Python solver response, then changes a held-out reading and the
scale and replaces the mesh. It does not establish accuracy on any real club.

## Optional named-club attachment

After a successful check of the **current** evidence, choose a saved club
belonging to a named player and explicitly save the scan review. The previous
review can be replaced only by selecting its club and pressing the replace
button. The attachment survives a restart and does not change the active
club, arm the camera, or change any saved optics, marker mapping or impact
setting.

The local club record holds the reviewed pairs, source digest, entered evidence,
and the fit and held-out residuals. It does not hold mesh bytes, textures or a
promoted measurement model. A different mesh digest does not reuse this
review. A changed marker reference, camera mode, attached calibration, marker
geometry or live setup invalidates the association. Guest state and the
portable profile reference backup do not contain this evidence.
