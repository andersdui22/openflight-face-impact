# Ground Impact and Low Point from bound marker observations

The offline backend can now solve conditional pose at each of the verified
original frames, instead of requiring a rigid transform from an external
caller. It reuses the saved exact camera/native-mode optics and one-time
physical club marker correspondence. It requires identified image points
and compares their independently supplied original frame origin to the
verified recording. A source must establish the annotations against the
images; this code does not find the markers or certify their identities.

The same calibrated pose solver uses at least four strong, distinct
observations, allows a genuinely unavailable fifth, and never uses an
estimated or weak coordinate to fit. An ambiguous full fit is not retried
by silently dropping a supplied strong marker. Any missing or unqualified
pose in the window withholds the existing ground and low-point calculations.
Reports include per-frame fit status and accepted reprojection residuals,
which do not establish physical accuracy.

An independently calibrated plane and stationary ball reference in camera
coordinates, and a measured sole in face-local millimeter coordinates,
remain separate inputs. No sensor time, automatic measurement, live
capture change, history write, or camera hardware requirement is implied.

Synthetically projected planar and curved marker constellations on
generated NV12 frames reproduce a known modeled crossing 10 mm before
the stationary ball and a separate sampled low 5 mm after it. Additional
cases exercise weak/missing points, repeated identity, bad pixel, unrelated
origin and a full five-marker fit with two plausible pose solutions.
