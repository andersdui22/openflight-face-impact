# Review the original stationary ball in Calibration

1. Open a saved ground checkerboard recording in Replay. In Settings →
   Calibration review its floor plane with compatible camera optics. With
   known board offset and confirmed target axes, choose **Use reviewed board
   for stationary ball**.
2. Open a separate saved address recording and seek to a frame with the ball
   stationary. Return to Calibration and open **Review the stationary ball for
   Ground Impact**. Choose the spacing for three distinct original frames.
3. Load all three raw images. On the central image select the ball centre
   and then its outer edge. These two clicks specify the search region only;
   the optical fit reads the original pixels.
4. Enter the measured ball diameter and confirm the stationary ball and fixed
   camera setup. Review without saving.

The backend recomputes the original board using its bound frame SHA-256,
checks all three raw payloads and local ball-region differences, fits the
stationary optical rim, and checks plane consistency. The summary describes
agreement between the fits, not physical accuracy. It does not show a ground
contact, low point or physically validated ball position. No archive is written.
The board selection only lasts in the current app instance and can be cleared.

The image and automated input contain generated synthetic data only. The
browser test fits simulated optics and invokes the actual Flask routes.
