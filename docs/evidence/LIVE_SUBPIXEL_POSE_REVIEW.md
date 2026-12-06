# Subpixel localization on qualified live contact endpoints

`review_native_subpixel_pose` compares the production contact estimate
against a second estimate using the same marker correspondences.
Both native deliveries, original luma ranges, qualified silhouettes,
marker strength and production contact crossing must pass first.
Each selected marker must support a refined location near its original
seed. A missing, overlapping, clipped or ambiguous lobe is not replaced
with a prediction. A failed refinement cannot rescue the original
result. The alternate pose uses the same pose checks and the same
reconstructed ball centers and contact criteria.

On generated plane and curved scenes, marker seed quantization moved the
conditional contact estimate by about 0.20 and 0.31 mm from the same
pipeline using exact generated marker projections. Refinement reduced
these differences below 0.01 mm for those scenes. This comparison
isolates marker-seed effects, and is not absolute contact accuracy:
the ball optics, contact interpolation and underlying evidence are
unchanged. Lower pose residual on the fit points is not itself proof
of measurement accuracy. No camera timing or additional live
measurement is inferred or persisted.
