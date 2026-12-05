# Optional 3D Club Studio preview

Open the collapsed 3D Club Studio on the Face Impact dashboard. Choose a
local OBJ, STL, PLY, GLB or glTF file within 8 MiB. Supported static triangle
subsets use the existing bounded geometry parser; glTF/GLB geometry buffers
must be self-contained. The program does not fetch dependencies or open
caller-supplied paths. The preview displays source format, units and the
SHA-256 of the exact bytes loaded. Declared units are not verified millimetres.

Rotate, tilt, zoom or reset. On an unreduced preview, choose a four- or five-dot
layout, select a numbered dot or named face landmark, then tap the visible
surface to place or replace that annotation. The review lists the picked source
coordinates independently of camera controls and retains them while the view
moves. A missed tap does not remove an earlier point. You can clear individual
annotations or clear all. Switching from five to four dots removes only Dot 5;
selecting another model clears all points.

Dot labels are local names, not tracked or verified physical identities. Face
landmarks are manual notes, not measurements or a fitted face coordinate
system. Large meshes use a reduced visual
preview and intentionally turn point selection off. The view is orthographic
and geometry-only; appearance, textures and materials are not displayed.
The feature does not modify stored club models, automatically identify
reflectors, fit a physical face, register the model to the camera, or use
clicks as physical evidence. The camera-only workflow does not require a mesh.

The upload is local to the desktop backend; this Studio does not write
model bytes or persist picks. A failed replacement clears the previous mesh
to avoid showing it as the requested file.

## Optional measured-span check

On an unreduced mesh, pick four distinct labelled points. Choose the endpoints
of a reference span and a separate check span. Measure both corresponding
straight-line distances independently on the physical club; measuring along a
curved surface or reusing an inferred distance does not qualify. Enter both
lengths and the allowed check discrepancy in millimetres, then confirm the
readings. The application has no default physical tolerance. The result uses
the same rule as the existing mesh face candidate: reference measured length
divided by reference model length, then compare the scaled second span against
its independent length. A discrepancy above the entered limit is rejected.

The result only checks consistency of the supplied numbers. It does not
verify the measurements or the correspondence, calibrate the camera, save
a profile, or unlock any metric impact features. The current result is
hidden when its input points, readings or limit change, and is lost when
the mesh is replaced.

## Optional face candidate and held-out model check

On an unreduced mesh, turn on face candidate picking and annotate the centre,
toe and top of the striking surface. Rotate until you are looking at the
strike side, then confirm that direction; this records the view direction,
not a fourth mesh point, camera pose, or measured normal.

Choose Fit surface and pick at least eight well-spread points. Choose
Held-out surface and pick at least four separate, well-spread points that
did not define the fit, scale or axes. Undo and clear are separate for the
two groups. Both groups sample the same model: the held-out check tests
consistency with that model, not physical accuracy of the scan or club.

Complete the two-span scale review with independently entered readings.
Then choose planar or curved explicitly and request the face candidate
under Review model scale. The existing bounded geometry solver checks
coverage, right-handed face side, fit and held-out residuals using the
entered error budget. Curved mode only gives candidate bulge and roll
when both radii are resolvable. A planar candidate has no radii. No metric
profile, camera registration, tracking binding, physical activation or
saved calibration is created. Editing inputs hides a prior result.

## Optional striking-face outline

Once the axes, entered scale and face surface have been reviewed, select
Outline edge mode and pick 4–24 separate points in order along the striking
face edge. The dashed cyan overlay joins the model picks and closes the
last edge for preview; it is not an automatic edge detection. Avoid
crossed or collinear edges. Outline points must be separate from fit
and held-out surface points. Undo and clear affect the outline only.

The review checks a convex simple outline in the reviewed face coordinates,
requires the proposed Face centre and all fit/check points to be strictly
inside it, and checks the perimeter against the selected planar/curved model
at the entered tolerance. The result links to the currently loaded mesh
digest; this identifies the file, not an independent verification of the
manual picks. The proposed centre is the selected annotation, not an
inferred or measured sweet spot. Displayed chord extents are projections
of the model in the reviewed heel–toe and bottom–top axes, not arc lengths
or verified real-world club dimensions.

Changing the outline, reviewed axes, samples, scale or mesh invalidates the
current candidate. Unknown physical centre, boundary accuracy and registration
remain withheld. Nothing is stored or used for guest/camera-only operation,
live tracking or impact measurement.
