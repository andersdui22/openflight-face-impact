# Five-dot diagnostic Replay

Set **Expected markers** to 5 before analyzing a driver recording, or
select a saved five-dot profile to get that expectation automatically.
The diagnostic image and analysis now show five unlabelled candidates
when the original raster supports them; absence or ambiguity is still
shown rather than filled in.

In **Marker Tracking**, a five-dot shot displays only a unique supported
match to its selected local profile. Yellow is observed, orange is a
weak observed component, and dashed blue is estimated. M1–M5 label
slots in the local image reference rather than independently verified
physical identities. Frames without an unambiguous fit have no marker
overlay. The four-marker identity overlay and legacy labelled
four-marker reference bundle retain their existing restrictions.

This is replay visualization and candidate access. It does not change
the detection thresholds, the profile solver, physical calibration, the
benchmark harness or the recordings. The screenshot and tests are
synthetic; no physical ELP test was performed.
