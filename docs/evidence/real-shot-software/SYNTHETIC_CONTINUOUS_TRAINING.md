# Continuous training integration with generated frames

This test uses a generated native-like NV12 stream at the existing USB
adapter boundary, an isolated archive, the real Flask application and the
React interface. It checks preview provenance, creates a player and club,
detects and recognizes a four-dot reference from the live image, enables
automatic shots once, and feeds two distinguishable synthetic departures.
Both outcomes must share a session, have distinct IDs and consecutive
departure pairs, and be separated by the fixture's known 27-frame interval.
Reloading the UI must show both outcome IDs from the same local archive.
There must be no persisted raw recording or eligible metric result.

Run from the repository with the existing UI test dependencies:
`cd ui && OPENFLIGHT_PLAYWRIGHT_USB_FIXTURE=1 npm run test:e2e`.

Local software result: both USB browser scenarios passed, including the
existing reconnect/lifecycle case. The screenshot
`synthetic-training-history.jpg` shows the two saved outcomes after reload.
The fixture injects camera ownership within its test server. It does not
test physical enumeration, optics fitting, 3D fitting or measured impact.
No authorized private captures or benchmark material are used.
