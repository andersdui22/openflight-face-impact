# Change club without stopping an automatic training session

Choose another compatible club for the current player in Live Training, then
select **Use selected club for next ball**. Live distinguishes the selected,
currently used, and queued club. The new choice takes effect when the same
worker starts looking for a fresh ball address. The stabilized current
address, any pending shot, and its original captured club stay unchanged.
A switch accepted while a ball is already locked is not applied retroactively
to that ball. Wait until Live reports the newly active club before hitting
with it. To change player (or assign a player to an anonymous run), stop
and restart automatic registration.

The request is bound to the existing automatic run, its current owner,
camera session, exact native mode and player. The existing profile and
calibration checks apply. The capture callback continues offering frames
without waiting for a profile change; the worker applies the queued choice
before observing a newly offered frame at a fresh address. Multiple queued
choices before that boundary leave only the latest. The observer retains
its session, saved count and archive; a completed shot never inherits a
later selection or rewrites its archived role. No raw recording is added.

Developer evidence: generated software sessions saved two distinct
departures with the correct original and next club in the same archive
session. Negative tests reject an old run, different player, different
camera identity and stopped worker. Supported metric calculation and all
evidence/withholding rules stay unchanged. No physical hardware was used.
