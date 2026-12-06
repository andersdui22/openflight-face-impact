# Contact trajectory comparison on qualified live inputs

The production pipeline estimates first tangency by interpolating both the
club pose and the two reconstructed ball centers. The outgoing ball center
may already have moved laterally; its contribution to the interpolated
position before first contact is a model assumption, not an observation.

`compare_native_contact_models` is a developer-side comparison, using the
same endpoint preparation as production. The native delivery sequence must
be adjacent and uninterrupted, the original luma and ball tracking must be
available, both raw rims must qualify, and both poses must have at least four
strong observed dots without geometric reacquisition. It compares one shared
club trajectory while changing only the ball model from endpoint chord to a
stationary pre-departure center. It records frame indexes, native delivery
sequence and SHA-256 of the original luminance arrays, not packed payloads.
A trajectory can independently abstain when the crossing or outline does
not qualify.

In the existing synthetic pipeline scene the two estimates differ by about
0.57 mm horizontally for the plane, and 0.32 mm for the curved face. This is
model sensitivity, not physical accuracy. Separate known-geometry tests
exercise greater lateral departure using exact constructed endpoints. Neither
model is promoted or used as a fallback; the live estimate and persisted
report are unchanged. No timestamp, metric uncertainty interval, missing
rim, or missing marker is inferred. Physical data were not used for tuning.
