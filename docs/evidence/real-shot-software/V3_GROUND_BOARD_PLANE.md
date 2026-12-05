# Ground setup: reviewed optical board plane

This offline preparation fits a camera-space candidate ground plane
from a completed original recording with the existing checkerboard
detector and independently saved optics from the same camera/mode.
It verifies the original frame hash and requires the physical board
orientation, explicit confirmation that the board lies on the hitting
surface with +X forward, and a measured distance from the printed
surface of the board to the hitting surface.

Only alternating corners are supplied to the rigid pose solver. The
remaining corners verify consistency of that fit in the original image
using reprojection; they are not independent physical samples or an
estimate of ground height uncertainty. A bad/ambiguous pose or an
incompatible held-out corner withholds the result. The printed plane
is offset toward the hitting surface by the measured height. Output
provides origin, outward normal and target-forward in camera coordinates.

The solver does not measure if the board is flat, stationary or aligned
with the actual ball/target, does not locate a stationary ball, and
does not fit or validate a club sole, contact event or low point.
Synthetic distorted NV12 rasters, known plane/axis/offset and a corrupted
held-out point are used for developer verification. No physical test,
calibration or mechanical ground contact claim is made.
