# Guided planar contact review

Base: OpenFlight Face Impact draft #95, `552954c73df4c6021fd1f0b64bbd186daeb85aed`.
The existing metric estimator and the JSON/archive workflow remain available
and unchanged. This guided, unsaved review makes existing inputs enterable
in the replay UI. First fit and review optics on a separate recording of the
same camera and mode. Open the shot and select the adjacent departure pair.
Supply an independently measured face-local planar outline and four or five
identified marker centres. On each original image, click at least four
definitely visible measured identities and eight points on the optical ball
rim. A fifth dot may be omitted when hidden. Reset the pair to discard
annotations. Attach a source for marker binding, ball radius and phase
hypotheses rather than guessing from nominal FPS or delivery timestamps.

The replay route rereads the original frames and verifies their hashes,
dimensions and differing luma. It does not derive optical contours from
candidate pixels or validate the operator's claim that each point is visible.
The existing calibrated solver tests pose, sphere and contact consistency.
Insufficient evidence withholds coordinates. The displayed variation is
over the supplied hypotheses, not a coverage guarantee or certified
measurement error. The review never saves to history or asserts actual
sensor exposure or contact time. Curved heads and automatic live metric
activation are not part of this change.

## Software verification

- Backend: `uv run --extra camera pytest -q tests/test_real_shot_contact_evidence_draft.py tests/test_real_shot_contact_geometry.py`.
  The new test module includes real protected Flask dispatch with an NV12
  fixture, a synthetic X=9 mm, Y=6 mm oracle and negative cases for
  mismatched original frames, duplicate luma, out-of-raster clicks, missing
  observations, incompatible calibration and too much spread.
- UI: `cd ui && npx playwright test guided-contact-review`. Chromium
  verifies clicked native-pixel observations and the mode-bound request,
  result rendering and invalidation. The route response in this particular
  browser test is mocked; it is not the numerical solver test.
- `guided-planar-contact.jpg` shows the browser test output. The image,
  picks, hashes and displayed geometry are synthetic. No hardware,
  development recording or private benchmark data was used.
