# A faint disconnected optical event is not a saved training shot

A small low-light fallback track can accumulate a stationary lock and then
observe unrelated moving reflections after the original object disappears.
The offline sequence and detector still report those observations for
analysis. In continuous Live Training only, a candidate is not saved when
all these conditions are met: the last stationary and first moving frames
are not adjacent; both were found only by the low-light fallback; the small
stationary radius is below the existing minimum for independent raw optical
rim review; and no supported local club anchor exists.

Adjacent dim-IR departures, configured tracks, larger gapped candidates
or events with local club evidence follow their previous path. No detector
threshold, optical-rim criterion, marker association, offline tracker,
camera mode or physical validation policy is changed. Unsaved candidates
get a separate live count and do not clear a prior saved result. Subsequent
supported arrivals can re-arm normally.

Tests reproduce a disconnected dark reflection sequence with generated
original frames, keep several adjacent and corroborated controls, and
verify the UI distinguishes saved shots, processing skips and faint
unconfirmed events. The screenshot is a generated browser fixture.
