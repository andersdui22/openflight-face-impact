# Etape 4 developer evidence: synthetic Face Impact sensitivity

Source: PR #82 commit `9d7d9082c6b6821a36071b64f4533af82725386a`, unchanged metric solver and replay implementation. These tests are synthetic and use neither the ELP nor private benchmark data. They do not validate physical accuracy or contact time.

Reproduce from repository root with the usual test dependencies (OpenCV, NumPy, pytest):

```bash
uv run --extra camera pytest -q -s tests/test_real_shot_metric_sensitivity.py tests/test_real_shot_metric_recorded_fixture.py
```

The fixture specifies the true face coordinates as X = +12 mm and Y = −9 mm (radius from face centre = 15 mm). Plane and separable circular-sag surfaces (synthetic driver radii 270 mm bulge and 240 mm roll) are tested separately. The optical integration fixture generates exact bound 4/5-marker correspondences, a complete optical sphere rim at both frames, distorted pixel coordinates and a near-contact motion model. It uses five observable landmarks in the runs reported here. The test scorer uses a 0.25 mm tangency tolerance and a 2 mm maximum supplied-hypothesis spread. These are fixture decision parameters, not proposed physical acceptance thresholds.

| Controlled perturbation in this fixture | Plane | Curved |
| --- | ---: | ---: |
| Nominal, known synthetic contact | (12, −9) mm | (12, −9) mm |
| Ball centred at either lateral offset ±0.8 mm, or inverse club pose translation | 1.6000 mm X envelope width | 1.4800 mm X envelope width |
| Ball normal offset ±0.6 mm | Abstain | Abstain |
| Club rotation about face-local Y, ±0.5° | 0.3724 mm X envelope width | 0.3461 mm X envelope width |
| Club rotation about face-local Y, ±3° | Abstain | Abstain |
| Phase 0.50 ±0.03, fixed synthetic bracket as below | 1.0494 mm X envelope width | 0.9612 mm X envelope width |
| Phase 0.50 ±0.15, same bracket | Abstain | Abstain |
| Both focal scales +0.2%, same measured pixel inputs | 0.0111 mm nominal XY offset | 0.0124 mm nominal XY offset |
| Both focal scales +3%, same measured pixel inputs | Abstain | Abstain |
| All marker reference Z coordinates biased by +0.10 mm | <0.0001 mm nominal XY offset | 0.0054 mm nominal XY offset |
| All marker reference Z coordinates biased by +0.50 mm | Abstain | Abstain |

The phase experiment uses 16 mm face-local lateral translation, 4 mm normal translation and 4° rotation across the synthetic bracket, with a fixed ball centre. Fractions are dimensionless model inputs; no frame cadence or exposure timestamp is inferred. The expected position is recovered at the nominal fraction 0.50 in the unperturbed optical model. The ball and pose errors in the intrinsic sensitivity case can be correlated because both estimates use the same calibration; the small resultant XY offset here does not bound other lens/mode/configuration errors.

The min/max envelopes cover **only** the supplied accepted hypotheses. They are not confidence intervals and do not account for unmodelled motion, centre/rim ambiguity, incorrect dot identities, surface-shape error, blur, ball deformation or exposure-timing uncertainty. In particular, a valid metric candidate can be biased when all supplied inputs share a calibration error. A physical measurement needs an independently calibrated face reference, corroborated marker/ball evidence and physically measured impact reference. Existing code abstains on the tested missing/estimated marker evidence and repeated identical hypotheses.


## Recorded workflow and live abstention

Two synthetic NV12 endpoint pairs, one iron and one driver, exercise
`continuous-impact-review` with actual frame-byte SHA-256 checks. The render
generator supplies exact projected dot/rim labels for those generated pixels;
it does **not** test automatic extraction. The ball moves visibly between the
frames. A dot covered by the simulated ball is omitted from the supplied
observations, while at least four remain at each endpoint. The illustrative
contact is (12, −9) mm in both cases, with three explicitly supplied phase
hypotheses. The route saves the result as a calibrated-input estimate, not a
physical measurement, in the existing archive. Replacing an endpoint's
observed rim with the label `ir_highlight` rejects the request and saves
nothing further.

Live shot registration still stores no pixels and withholds all metric
coordinates. It distinguishes missing camera-mode calibration, absent measured
club geometry, unbound candidate geometry, insufficient image-plane tracking,
and non-adjacent frame endpoints. Attaching a candidate does not overcome
missing silhouette evidence or a defensible contact-phase model.

A future live binding must independently link the same camera/mode optics,
physical marker IDs/XYZ, and measured face axes/model to one club-profile
revision. At both distinct departure frames it must acquire observed
correspondences and qualified optical rim observations, then provide explicit
plausible contact alternatives or abstain. A name, marker count, candidate
digest, projected highlight or host delivery time cannot replace those
observations. At present this integration is only supported when supplying
explicit evidence to the recorded review, not by normal automatic live
capture.
