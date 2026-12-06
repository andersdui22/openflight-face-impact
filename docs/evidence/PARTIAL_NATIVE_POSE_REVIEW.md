# A three-marker check of an interpolated club pose

An independently solved six-degree club pose still needs at least four
strong bound observations. A brief occlusion can leave three strong
observations in an otherwise continuous recording. This development tool
tests a more limited proposition: whether those three observed dots are
consistent with an interior phase between two independently fitted poses.

It requires three consecutive original luminance frames, uninterrupted
native delivery, an existing marker binding and no geometric
reacquisition. Endpoints use the unchanged calibrated pose solver.
The middle frame is projected on a 101-sample path with linear translation
and shortest rotation. A candidate needs a narrow connected interior
band of accepted samples. Three leave-one-out checks each fit phase on
two observed markers and test the third. Repeated images, weak,
collinear or conflicting observations and barely observable movement
are rejected rather than filled in.

The returned phase is a fraction of this particular spatial model, not
sensor time. Its accepted sample span is neither an uncertainty interval
nor a proof the true trajectory stayed on the model. The output contains
only the pose hypothesis and the three observed identities. It cannot
replace a live contact endpoint, invent a missing observation or validate
a physical Face Impact result.
