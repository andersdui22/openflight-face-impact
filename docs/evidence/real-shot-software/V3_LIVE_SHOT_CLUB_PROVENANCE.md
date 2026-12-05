# Live shot presentation uses the captured club

The club selection in the profile screen and the club used by the running
automatic registration worker are different inputs. The worker takes a
profile snapshot when it is armed; choosing a club later must not silently
relabel previously saved shots or imply that the active worker has switched.

The worker now reports the snapshotted club label. Live displays the selected
training club separately from the active registration club; to change the
latter, stop and re-enable automatic shots. After a shot, the illustration
and caption are derived from that shot's recorded club, never the current
selection. If no club was assigned, the UI says so. The illustration remains
decorative; the calibrated diagram uses the original stored result.

The Chromium regression first reproduced a recorded driver shown with an
example iron illustration. It now verifies the captured label, driver
illustration, separate active club, unchanged impact and navigation. The
Python regression checks that mutation of the caller's label cannot change
what the worker reports and commits. No tracking or measurement changes.
