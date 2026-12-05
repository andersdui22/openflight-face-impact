# Optional 3D scan registration: separate measured-landmark review

This V3 software foundation can conditionally align a source-space club mesh
to an independently measured, right-handed face frame when paired 3D landmarks
exist. It does not derive markers from pixels, assign physical names, fit a
club face from a render, modify the measured frame, or activate live estimates.
The application does not currently call it.

Pair a mesh digest with independent measured reference and check spans. Their
four different points must identify the same source mesh. The scale helper
computes mm per source unit from the reference span and rejects disagreement on
the check span; registration holds that reviewed scale fixed. No rescaling to
improve residuals. Provide exact landmark IDs for a noncoplanar fit group and an
unused, noncollinear check group; fit and check may not reuse source or measured
positions. Held-out landmarks may not also establish or check the scale. The
measurement frame ID and the distinct scale, fit and check evidence IDs record
provenance, but do not establish that the caller's claims are true.

The Kabsch solution takes the singular value decomposition of the centered
cross-covariance, applies only a proper rotation, then aligns centroids. An
unconstrained fit proposing a reflection is rejected, not silently corrected.
Rank and conditioning checks tied to the caller's registration error budget
reject ambiguous or poorly supported geometry. Both fit and held-out per-point
residuals must fit the supplied budget; report RMS and largest residual
separately. These checks are software conditions, not calibration uncertainty
or empirically verified acceptance limits. Face axes already belong to the
supplied measurement frame; +X toward the toe, +Y toward the crown and +Z out
of the face are the convention for future integration.

Run: `uv run pytest -q tests/test_club_mesh_landmark_registration.py`.
Synthetic cases include a known scale/rotation/translation, held-out noise,
wrong scale or digest, reflection, poorly resolved 3D directions, repeated
pairs and contradictory fit or held-out measurements. There is no physical
validation. Future integration must compute the actual mesh digest, record
independent measurement sources, and bind the reviewed fit and its immutable
input facts to an explicit profile revision before any use in estimation.
