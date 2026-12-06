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
