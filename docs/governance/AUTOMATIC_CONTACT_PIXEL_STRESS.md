# Automatic Face Impact model: pixel-input stress

The live model's current X/Y range covers the tested contact phase interval
for fixed image inputs. It does not cover optical localization, marker pose,
calibration, or sensor exposure uncertainty. This development-only experiment
reruns the complete automatic contact estimator on known synthetic geometry.
It leaves the live calculation and all admission thresholds unchanged.

Use one-axis, one-pixel offsets at one endpoint at a time. Move a single
already-observed marker centroid without changing the other physical bindings.
For the ball case, translate the generated foreground in original luma and
rerun ball detection and rim qualification. Skip the test when the translation
would overwrite a separately rendered reflector: that case is not evidence
of rejection and does not justify filling the occluded region. Every case
that is estimated still carries the original nonphysical flags.

| Synthetic input | Tried | Model results | Withheld | Not tested: overlaps | Outside nominal phase range | Largest model shift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Plane, one marker | 32 | 32 | 0 | 0 | 32 | 1.24 mm |
| Plane, ball silhouette | 8 | 8 | 0 | 0 | 8 | 0.32 mm |
| Curved, one marker | 40 | 37 | 3 | 0 | 37 | 0.96 mm |
| Curved, ball silhouette | 8 | 0 | 0 | 8 | 0 | Not tested |

These are synthetic perturbation results, not accuracy estimates or proposed
pixel tolerances for a physical capture. The unperturbed synthesized truth is
`(0, 5) mm` for both faces. The test also asserts that the nominal result is
unchanged after all cases. For evaluation with measured hardware, use
independently verified camera, club and optical data, and keep observed points
separate from inferred geometry.

```sh
uv run --extra camera pytest -q -s tests/test_automatic_contact_pixel_stress.py
```

## Linked shifts for the guided Replay estimate

The optional guided Replay check applies 14 artificial one-pixel
scenarios to both annotated endpoint images. It reports separately:
the same translation of both ball and club; matching ball-to-club
displacement across the brackets; a reversal of that relative shift;
and a coherent change in silhouette size. The original observation,
nominal impact and existing solver gates are unchanged. Off-image or
unsupported scenarios do not count as zero error.

| Both-frame experiment | Plane supported | Curved wood supported |
| --- | ---: | ---: |
| Whole frame translated the same way | 4/4 | 4/4 |
| Ball and club separated the same way | 0/4 | 0/4 |
| Opposite relative displacement on the two frames | 0/4 | 4/4 |
| Both rims expanded or shrunk | 0/2 | 0/2 |

The largest estimated shifts for these synthetic scenes were 0.016 mm
(plane, whole-frame) and 0.015 mm (wood, whole-frame). This is not a
general accuracy figure, tolerance recommendation, or physical validation.
The different support counts are expected: the contact hypotheses and
geometry differ between the model fixtures.

```sh
uv run --extra camera pytest -q -s tests/test_real_shot_contact_evidence_draft.py -k coupled
```
