# Ground replay origin from a completed recording

The read-only backend now derives replay origins from verified recording
payloads in the original native mode. It checks full payload SHA-256,
computes a second SHA-256 from decoded, unmodified luminance, and finds the
first occurrence of each across the actual recording, including frames
before the selected window. Different chroma is not evidence that the luma
is new. Original indices and available driver delivery sequence are kept
separate. Host times are never consulted.

The modeled replay outcome still requires an independent metric plane,
address ball and measured sole, plus qualified calibrated poses bound to
the same images. Interior delivery gaps or repeats withhold results rather
than bridging them. Missing driver metadata and a recovered/incomplete
recording cannot support this workflow. There is no live integration,
physical validation, or implied verification of sensor cadence.

The synthetic end-to-end fixture uses the actual NV12 luminance decoder and
individual SHA-256 checks to bind a conditional first ground crossing and a
separate sampled low point. Negative fixtures cover chroma-only changes,
identical payload, pre-window provenance, outside-window corruption,
breaks in delivery and unrelated pose evidence. No private benchmark data
or physical camera device is involved.
