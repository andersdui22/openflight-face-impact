# A bounded depth-order check for possible ball occlusion

A dark rim sector is not, on its own, evidence of occlusion. This developer
review asks a narrower geometric question: for each calibrated optical ray,
would the independently supplied measured planar face be in front of the
separately qualified sphere hypothesis?

The check tests the ray against the finite face outline with an explicit
interior margin and against the analytic near/far sphere intersections.
It withholds around the outline, when depth margins overlap, and when
the face and the sphere interpenetrate. It refuses to use a flat model for
a curved driver. Output applies to the supplied model only: no observed
occlusion or raw-image mask is inferred and no missing rim is filled.
Neither live contact nor persisted measurement changes.

Generated cases cover a supported foreground face, a ray that hits the
sphere but lies outside the face, an unrelated ray, near-contact and
interpenetrating model depth, the ball in front of the face and refusal
of a curved profile. Independent physical geometry and footage remain
necessary to use an occlusion model on an actual strike.
