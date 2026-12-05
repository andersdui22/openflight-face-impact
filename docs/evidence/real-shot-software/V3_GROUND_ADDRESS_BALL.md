# Ground reference: stationary optical ball candidate

The ground model can now receive a stationary ball candidate from three
to eight reviewed original images. Use the same fixed setup and exactly
the same optics as the board plane, but different images. The chosen
region is a search hint, not a feature coordinate or a synthetic rim.
The raw-luma gate evaluates each original frame. Repeated luminance in
the ball neighborhood is not additional evidence even if chroma or another
part of the frame changed.

The sphere uses the explicitly measured physical radius and independent
center fits need to agree. The cross-view spread limit and the maximum
allowed penetration of the fitted sphere into the independently reviewed
surface are separate model settings. An elevated ball can pass; this
does not presume the ball rests on the surface or compute a contact
event. No camera timing is used or inferred.

Synthetic NV12 frames verify a supported elevated ball, incompatible
plane, alternate optics, repeated region, visible displacement, and
insufficient raw contrast. This is a standalone software preparation and
does not validate the user's surface, optical accuracy or ball height.
