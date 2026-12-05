# Guided Ground Impact and Low Point from original recordings

1. In Replay, open the ground-board recording. Go to Settings → Calibration,
   verify the target orientation and board offset, then choose **Use reviewed
   board for stationary ball**.
2. Open the separate address recording. In Calibration, verify the stationary
   ball, its measured diameter and the unchanged camera, then choose **Use
   reviewed ball for Ground replay**.
3. Select the measured club and choose **Use reviewed sole for Ground replay**
   after verifying the named measurements and their independent repeat. The
   club needs saved metric geometry, the exact same optics and the same ball
   size. The sole and marker measurements must share the same face coordinate
   frame. These selections last for the current app instance, not across restart.
4. Open the original strike recording. Under **Review Ground Impact and Low
   Point**, load a window of 2–32 consecutive original frames, around contact.
   Mark each clearly visible, independently identified dot in each frame.
   Leave absent or ambiguous dots unmarked. Check each frame and confirm the
   fixed camera and shared coordinate frame before reviewing without saving.

The replay binds raw payload and luminance hashes, checks delivery provenance,
and recomputes board, ball and pose evidence from originals. It takes no new
camera ownership and does not change automatic capture. Duplicate observations
or unsupportable poses do not produce a ground result. A modeled first
crossing and the lowest sampled position remain separate; neither is a
physically validated observation, a sensor timestamp, or an archived stroke.
Previously prepared evidence files are still accepted under Advanced.

The browser test uses generated images and a synthetic previously measured
wood. The test deliberately withholds club markers to verify that the complete
UI → backend flow reports neither measurement. The independent Python fixture
covers a supported generated trajectory with known first crossing and low
point, receipt matching, and fail-closed provenance cases. No private
benchmark data or physical hardware is involved.
