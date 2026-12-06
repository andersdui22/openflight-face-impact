# Stationary ball depth: two-camera review basis

The ELP and overhead camera can provide a useful cross-check of static ball position
without purporting to share an exposure clock. The helper requires distinct saved
ball observations, separate finished optical calibrations in the exact modes, a
fixed-camera board review, a confirmed unchanged ball, and measured ball radius.
Board-fit and independent board-check images are not reused as ball observations.

Each calibrated silhouette independently yields an optical axis and a sphere range
from its angular radius. In the primary optical coordinate system, solve the two
center-ray closest points, and compare their midpoint with both size-based centers.
Reject too little acute angular parallax, backward intersection, excess ray
separation, or range disagreement. Neither a low reprojection residual nor a
passing cross-check bounds real-world accuracy. Use the existing optical-rim gates;
do not infer the far arc, or use teaser views of different balls or shots.

Synthetic verification renders the same known center with different Brown optics,
fits the relative camera pose from three board poses, checks two held-out board
poses, then triangulates from separate contours. The moved-ball, wrong-radius,
narrow arc and identity/revision negative tests abstain. No physical synchronization,
contact estimate, motion measurement or permission to replace the live center is
implied. No live pipeline or private benchmark data is used.
