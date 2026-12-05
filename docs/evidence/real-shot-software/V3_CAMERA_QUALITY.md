# V3.0 raw preview floor diagnostics

The preview quality report counts original luminance codes 0 and 1 and
distinguishes a uniform luminance raster from an identical structured
luminance raster in a sequence. A uniform raster does not provide usable
scene structure; repeating bytes alone cannot identify a frozen camera or
verify exposure timing. Sparse highlights may survive in a mostly dark
image. Inspect original data, driver readback and lighting before making
conclusions about the cause.

The warning does not change exposure, lift black tracking pixels, modify
recorded bytes, or make an unsupported result valid. Regression cases cover
uniform floor clipping, sparse highlights, a legitimate dark structured
frame, and repeated structure. Offline development capture details are not
included in the public repository.
