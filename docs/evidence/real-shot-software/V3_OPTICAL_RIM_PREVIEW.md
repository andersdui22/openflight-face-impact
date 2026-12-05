# Preview check for native optical ball size

The optical ball-depth path already requires a stationary lock radius of
at least 10 pixels. This check exposes that constraint before calibration;
the solver, its threshold, and the tracker are not changed.

The opt-in raw-preview review reports a circle-size range only when the
unambiguous round candidate stays in place and has a comparable size across
at least three distinct luma images and all but at most one selected image.
Multiple circles, apparent motion, and repeated-only preview withhold the
size diagnostic. A candidate is not an identified ball. Size at or above the
minimum does not establish an optical rim, depth, camera calibration, or
physical contact. The display review does not modify camera framing, stored
preferences, tracking filters, or captured bytes.

Synthetic raster tests cover stable circles above and below the size minimum,
changes of centre, competing circles, and repeated raw frames. The renderer
fixture verifies the conditional wording, clearing after a repeated-only
review, and unchanged action for existing preview-only threshold suggestions.
