# Close the Windows app after an owned backend exits

Two real packaged Windows runs showed a repeatable scenario, not an ELP
frame-quality issue. CI runs [47523235243][r153] (first attempt) and
[47524717623][r155] completed backend startup, Media Foundation enumeration,
normal in-app and window close, and returned a successful scenario-3 receipt
with `backend_shutdown: "already-exited"`. The main Electron process then
remained alive for the 90-second limit. A rerun of the first unchanged
commit passed, so the failure was intermittent. The previously delivered
ZIP is not silently replaced.

The previous before-quit handler prevented desktop exit whenever it retained
a child handle, including after that process had already exited. The
resolved stop promise could retry Electron quit before the original native
quit decision unwound. The fix lets the original quit proceed synchronously
when the owned backend is already gone. If the backend is still alive, the
existing pipe-based cleanup, timeout and ownership remain in place; only
the subsequent quit resumes in a later event-loop task. Camera ownership,
reconnect policy, driver, source format and tracking do not change.

The two added Node tests use a terminated child and a controlled live-child
outcome. The Windows packaged check still exercises real process exit,
recovered session, closed port and the separate USB adapter fixture. Its
camera tests simulate the device boundary; they do not prove operation
with a physically connected ELP OV9281.

[r153]: https://github.com/andersdui22/openflight-face-impact/actions/runs/47523235243/attempts/1
[r155]: https://github.com/andersdui22/openflight-face-impact/actions/runs/47524717623
