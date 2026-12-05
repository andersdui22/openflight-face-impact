# Identify a steady club when starting without a manual choice

When the desktop player presses **Start shots** without a compatible
club selection, the program tries the same live setup recognizer once
for the current player's camera/mode-compatible club profiles. If a
unique profile is supported, it is included in that very same start
request and selected on the training page. With a manual selection,
the program starts directly and does not check the camera for another
club.

The check has a one-second UI request budget. No clear match or an
unavailable check leaves automatic registration available without a
profile as before. If the camera, player, bag or manual selection
changes while the check is outstanding, its stale result is discarded
and automatic registration does not start on the wrong profile.
There is no background polling or switching of an armed session.

Browser integration verifies the exact arm request through the real
local backend with generated camera input, and vetoes a stale response
after a manual selection change. No physical or precision validation.
