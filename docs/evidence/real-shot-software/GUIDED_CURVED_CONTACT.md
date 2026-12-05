# Guided saved-recording review for curved faces

The same guided replay now handles planar irons and wedges or curved
drivers and woods. Curved review requires independently measured
face-local XYZ marker centres, a measured XY perimeter enclosing the face
origin, positive bulge and roll radii, and source descriptions. A selected
camera calibration does not supply those club measurements. The guide
does not activate local 3D model picks, infer a radius from club family,
invent invisible observations, or save results.

Four identified dots are required in each image, even for a physical
five-dot layout. The existing pose, sphere and contact checks may still
withhold a result. Both radii and marker depths reach the existing solver;
no tracking or metric thresholds changed.

Synthetic Python cases cover driver and wood, including the fifth marker
missing from one endpoint and rejection of missing, invalid, incompatible
or out-of-domain geometry. In a real Chromium/Flask test with generated
checkerboard and shot images, the curved wood result was X=12.16 mm and
Y=-9.15 mm against X=12, Y=-9 in the fixture. The screenshot shows the
conditional output, not verified physical accuracy or a measured
contact timestamp. The actual planar test remains enabled and passes.
