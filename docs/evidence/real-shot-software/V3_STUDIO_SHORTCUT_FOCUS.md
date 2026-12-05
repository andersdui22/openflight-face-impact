# Deferred Studio: classic shortcut focus

GitHub's slower browser run reproduced a real race in the classic dashboard:
the keyboard shortcut could run while the optional Studio module was still
loading, before its disclosure summary existed. The work remained deferred,
but the requested focus transfer was lost.

A pending request is now resolved after Studio commits, only if focus is
still on the initiating shortcut. Normal navigation away is not overridden.
The browser regression explicitly delays the dynamic import and checks
focus and the open disclosure after release. The standard desktop does not
mount or load Studio until it is visited. No calibration or tracker change.
