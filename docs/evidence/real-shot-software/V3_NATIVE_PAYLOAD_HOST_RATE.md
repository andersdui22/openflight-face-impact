# Camera Diagnostics: host delivery versus new payload bytes

Camera setup now displays two rates over the same latest uninterrupted
checksum-traced host arrival window. The delivery rate is
(number of arrivals minus one) divided by host elapsed time. The new
payload rate counts each distinct received payload hash once within
that same window, also excluding the baseline sample. The UI shows
window size and duration alongside the rates.

The report needs at least three traced arrivals spanning at least 100 ms.
Missing trace data, a driver sequence break or a host clock reversal
starts a new window. Equal driver timestamps are not used in either rate.
Both quantities describe delivery, and the second compares all native
payload bytes, including chroma. They do not measure sensor cadence,
sensor exposure times, or necessarily distinct luminance frames.

This reuses existing opt-in payload tracing; it adds no per-frame hashing,
changes no controls, and leaves automated capture and recording intact.
Synthetic backend and browser tests exercise repeated bytes, grouped
driver timestamps, equal host arrivals, incomplete trace and independent
sensor timing remaining unknown.

The separate delivery-sequence field now shows the actual Media Foundation
delivery counter. This is still not a reported sensor frame number.
