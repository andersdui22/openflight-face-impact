# Inspect original departure candidates without retyping frame numbers

Open an original recording in Replay and choose **Analyze Recording**. In
Calibration → **Build a contact review from original frames**, choose an
eligible suggested pair to view both originals together. The button loads
the same images as manual frame selection. It clears old annotations and
does not confirm that a departure or contact occurred.

A suggestion requires the same recording and exact original frame hashes,
adjacent original indexes, distinct payloads and luminance observations,
and subsequent or same-frame confirmation from the image-plane tracker.
Known delivery gaps or discontinuities exclude the pair. Absence of
driver timing metadata is not sensor timing evidence. Gapped or incomplete
candidate events remain available in the diagnostic analysis, not as
shortcuts into calibrated review. No suggestion does not mean no strike.

The original non-saving solver still requires compatible measured
geometry, actual independently marked visible rim and marker positions,
explicit ball-transition confirmation and separately supported phase
hypotheses. No tracker position is copied to those observations.

Automated tests cover wrong recording, duplicate payload/luminance, altered
hash, index or delivery gap, discontinuity, absent tracker confirmation and
manual fallback. Existing authorized driver and iron recordings were also
replayed for development; only synthetic fixtures or generic documentation
are published. No private benchmark data, physical validation, or timing
claim is involved.
