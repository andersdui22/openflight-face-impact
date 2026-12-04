# Automatic shot registration and persistent contact reviews

Enable automatic shots in Continuous Recording and Frame Replay after the
camera is delivering images. The worker shares the existing reader. It waits
for a stable ball, looks for a departure interval, retains a bounded contact
window in memory, and re-arms. The optional club profile must match the camera
identity and native mode. Stop automatic shots before starting a diagnostic
recording; manual diagnostic capture and ZIP export retain their prior behavior.

Normal mode keeps no raw images on disk. A successful SQLite commit increments
the apparent shot count; processing backlog and failed writes are visible.
The live entry includes shot and session IDs, optional selected player/club
IDs, algorithm and capture provenance, and a reason if contact is withheld.
No sensor exposure timestamp or physical millimetre result is produced by live
mode without a qualified binding.

Metric reviews on checksum-checked recordings can persist estimate and
abstention results for a named player and club in the same Face Impact archive.
Guest reviews are transient. Geometry revisions, camera mode, and calibration
separate incomparable estimates. History can be reopened without reading any
raw recording and navigated in pages; grouped mean and RMS spread apply to the
selected group on the displayed page. Export remains local. The existing
synthetic history path retains its prior default.

Development evidence: the synthetic capture-to-HTTP-to-SQLite path recorded two
separate shots and re-armed without saving media. On the three owner-authorized
recordings the software replay reproduced the previously recorded departure
intervals. That exercise is not a continuous Windows load test or physical
validation. Live masking and stationary-ball behavior still need verification
at the user's native mode on repeated real shots.
