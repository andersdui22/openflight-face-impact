# Review-only marker geometry for a named club

Select a saved, non-guest club in its matching native camera mode. Save
the exact optics candidate used during the multi-view fit on that club.
When starting from an empty draft, the optics candidate fitted in this
session can be placed in the draft without a manual export round trip.
An existing saved calibration is not replaced by attaching a marker review.

In **Club marker geometry review**, use a multi-view candidate fitted in
this session or open its exported JSON. Explicitly assign each source
marker ID to one saved reference dot in pixel order. The desktop backend
requires a matching device, exact native mode, optics-file SHA-256,
four/five ordered points and structurally separate fit and held-out
evidence. It checks internal consistency of imported provenance; it
does not re-open the original frames or independently infer the label
mapping. It returns review-only metadata without saving any server files.

Saving attaches the checked candidate to the existing local club record,
separate from its calibration. Opening the review checks compatibility
again. A changed reference or new optics file makes the old candidate
stale without replacing it. An unavailable check is not a pass. The
candidate is not sent to the tracker, used for an impact result, or
treated as a physically calibrated club. Use measured face/pose and ball
evidence separately for metric contact.

Tests combine the existing protected Flask APIs with synthetic source
provenance and browser profile persistence with mocked review replies.
