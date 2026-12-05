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
