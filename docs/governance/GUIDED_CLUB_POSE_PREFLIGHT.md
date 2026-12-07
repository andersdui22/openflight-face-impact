# Guided club calibration: preflight of planar checkerboard poses

Base: draft #424, commit `d9f4a4819c5b52b5b7cd602cc70aa5683b184860`. Scope is the
reported calibration failure, not the existing optics solver, camera driver,
profile data, physical validation, or any of the private benchmark harnesses.

## Reproduced defect and correction

A complete, distinct projection could rank highly without qualifying under the
recorded marker fitter's pose gate. The earlier direction advisory only affected
a possible fitting replacement. It did not prevent an unusable fit, check or
spare frame from being offered. A rendered, distorted board passed image selection
at frame 5 before this fix, even though the actual fitting solver rejected it.

The guide validates all candidate orientations with the same calibrated IPPE
solver and thresholds as the marker fitter, before any marker annotation.
The final fit still validates the submitted ordered corners independently.
Both fitting and check slots use distinct original images. If there are too
few suitable alternatives, the guide checks a denser bounded sample of the same
clip, then reports any remaining shortage without guessing. Recheck retains
qualifying annotations byte-for-byte in their original split; replacement
images have no saved dot positions. Assisted views cannot become check evidence.

On the rendered repro fixture, after reprojection refinement IPPE found two
solutions at 0.1106 and 0.5417 px RMS with normals about 29° apart. Single
solutions from ITERATIVE and SQPNP both returned 0.1106 px on this fixture.
A single smaller residual did not disprove the competing pose. Keep IPPE,
the 1.0 px board RMS limit, the 0.5 px competing-solution gap and the 2.5°
normal separation gate. Additional verified viewpoints or a non-coplanar
reference could provide independent evidence in another project phase. Merely
changing solver or picking the lower error is not such evidence.

## Optical binding and local export

Selection, annotation and fitting use the stored camera matrix and distortion
for the same camera and exact native video mode as before. The guide displays the
configured inner-corner counts and square side in mm. It cannot infer whether a
physical display was rescaled from its images alone. Measure the physical distance
across several adjacent squares and divide by their count; the board must remain
rigidly fixed relative to the club throughout that recording.

The local calibration diagnostic ZIP contains original frames, their recording
metadata, the selected optics, proposed/blocked frames, current annotations,
the previous annotations when repaired in-place, and any captured failure reason.
Export is explicit, never automatically shared. No profile or recording is
overwritten. A previous version did not persist unsaved clicks: opening its
existing recording in a new build can reuse the frames and optics, but cannot
recover clicks from a closed process if there is no previous annotation export.

## Developer verification

Test with actual OpenCV on rendered checkerboards; use both four- and five-dot
metric fixtures, exact original frame receipts, both fit and check rejections,
profile matching, and CRC/payload checks on the diagnostic ZIP. Exercise the
browser guide including in-place check-frame replacement and export. These are
software tests; they are not physical evidence from the owner's Miura recording.
