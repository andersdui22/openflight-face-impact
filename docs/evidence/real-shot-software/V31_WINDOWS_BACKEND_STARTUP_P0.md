# Allow a slow owned Windows backend to become ready

The owner’s physical `aca6731` log shows four attempts ended at approximately
4.8–4.9 seconds, with all packaged runtime files found, no loopback listener,
and a forced cleanup. Both `aca6731` and the physically working `29a7d6d`
used the same 20-attempt, 250 ms polling budget and the same radar-free
`--mock` loopback launcher. That policy explains the short observed
termination, but the log cannot establish whether the process would
eventually start, which import was slow, or whether the computer's camera
would enumerate.

The portable renderer now opens immediately and reports progress while
waiting at most 60 seconds per owned launch. The health handshake still
requires the matching owned process instance. Enumeration stays disabled
until the first ready transition; the first successful connect reloads the
preload snapshot, and subsequent recoveries retain the socket reconnect
and bounded retry policy. Port, Media Foundation and saved settings are
unchanged.

The export records bounded, whitelisted stages for reaching the Python
entry point, importing the server, parsing arguments, preparing the
runtime and beginning loopback service. The final log distinguishes child
exit/spawn failure from the health deadline and a port that accepts a
connection without matching health. No raw camera data, camera identity
or unrestricted child output is included.

Software tests use a deterministic clock with backend readiness at
10, 20 and 40 seconds and an absent backend at 60 seconds. Chromium
screen evidence simulates an unavailable-to-ready transition and verifies
that scanning is then allowed. This is not a physical ELP test or a claim
about the specific stalled initialization step on the owner's PC.
