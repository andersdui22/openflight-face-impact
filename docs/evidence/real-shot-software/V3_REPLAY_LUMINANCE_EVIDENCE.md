# Count fresh image evidence separately from raw payload changes

The opt-in real-shot Replay tracker uses exact decoded luminance identity
to decide whether a saved frame contributes fresh image evidence. A new
NV12 chroma pattern or MJPG byte stream with identical decoded luma does
not supply another ball or marker observation. Prior payload counters
and the legacy/default analysis output are preserved.

The recording-based four/five-dot setup review uses the same rule to
select the three nearest distinct originals in its existing bounded
search. The selected frame remains the reference. Repeated luminance
can neither fill the three-frame requirement nor block a further
distinct original already in the search window. The raw payload hashes
of the selected frames remain the recorded provenance.

This is exact equality, not approximate image matching. It is not a
measure of sensor cadence, exposure duration, dropped sensor frames or
the cause of repeated images. Nothing changes in the Live buffer, the
benchmark harness or stored recordings. The screenshot and regression
tests use synthetic observations only.
