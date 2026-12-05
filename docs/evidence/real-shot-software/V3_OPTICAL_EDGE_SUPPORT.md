# Stationary optical edge support: diagnostic method

`review_optical_edge_support(images, center_xy_px=(x, y), radius_px=r,
clip_level=250)` evaluates one to eight same-size native uint8 Y rasters
around an independently established, stationary circular proposal. It rejects
identical cropped luminance inputs even if other parts of the frame change.
This is a repeated-image check, not certification of distinct exposures.
Inputs are bounded to 4096 pixels per axis and radii of 8 to 128 pixels.
The caller is responsible for undisturbed pose, locality and frame selection.

The 24 sectors are centered at 0°, 15° … 345° from image +X clockwise
toward +Y (down on screen). Within each sector the report compares
robust inside/outside luminance bands at half-pixel radius steps. Positive
signed drop means darker outward; negative means brighter outward.
Comparing narrow and wider radial bands screens diffuse transitions rather
than interpreting a broad gradient as a sharp boundary. Comparable separated
positive peaks are flagged as competing. Transitions near clipping,
outside the independent radius band, not repeatable, or close to the floor
are represented as separate states, not imputed samples. `observed_frames`
counts evaluable sector statistics, not observed physical contour points.

The angular span is the shortest arc of sector *centers* enclosing all
consistently supported sectors, so 345° represents support in all 24
sectors. The longest contiguous low-luminance unknown gap is reported
separately. Clipping is computed independently for the core and the proposed
edge band. A dark gap is **not** known occlusion; a stable bright body or
a candidate edge radius is still not an identified optical silhouette.

No algorithmic thresholds were changed. The new method is not integrated
into live tracking, does not emit rim samples/occlusion geometry or
qualify existing calibration, and cannot produce range or impact. Nominal
sensor FPS, millimeters, or physical validation are not inferred.
Synthetic tests cover signed transitions, flat fields, blur, core versus
edge clipping, an unknown crescent gap, competing rings, inconsistent radii
and duplicate rather than corroborating evidence.

## Replay workflow

Open an original recording, expand **Review edge visibility at address**,
and choose the first frame and count (up to eight) across a stationary
address segment. Supply a native-image pixel center and radius from
setup or independent visual review. The local action binds the exact
mode, consecutive original frame indices and hashes; it hashes and reads
the original payloads rather than using preview rendering. Changed
chroma bytes do not make a duplicate native luma crop independent.

The report shows both the number of supporting sectors and their covering
arc, separately from dark gaps, clipped core and edge-band brightness.
Expandable sector details provide signed outward drops and transition
locations as diagnostics, not rim coordinates or measurement evidence.
Synthetic examples test frame provenance, refusal of duplicated crops,
stationarity confirmation, read-only operation and rendering.
