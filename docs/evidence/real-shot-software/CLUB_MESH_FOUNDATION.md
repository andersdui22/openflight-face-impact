# Optional 3D Club Engine foundation

This is backend geometry, not yet Club Studio. OBJ, STL, PLY and GLB/GLTF
have bounded local-byte paths for the tested static triangle subsets. OBJ is
triangles with relative or absolute indices, STL supports binary and ASCII,
and PLY supports the documented vertex/triangle schema in ASCII and both
binary byte orders. glTF 2.0 supports declared/default static scenes,
embedded geometry, indexed/unindexed triangles and standard node transforms.
It does not fetch files or URLs, render textures, import animations or accept
required extensions or out-of-scope geometry. Visual units are not measured
scale, even if glTF declares metres.

A separate candidate helper checks an explicitly measured scale against
another span, requires confirmed face origin and toe/crown/outward directions,
and fits either planar or existing bulge/roll sag to selected model points.
Held-out points of the same model check goodness of fit, not physical accuracy.
Missing coverage, inconsistent scale and unresolvable curvature are rejected.
No loaded mesh is accepted as active tracking or physically validated impact.

The next concrete step is an opt-in model review that uses a browser display
asset with materials separately, lets the user pick actual model points for
scale/axes and fixed dot IDs, and then passes only model candidates to the
existing calibration/evidence gates. Do not remove the ordinary camera-only
workflow. Test using generated meshes; no user scan is required now.
