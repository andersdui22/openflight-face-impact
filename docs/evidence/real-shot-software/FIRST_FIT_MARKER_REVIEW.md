# First-fit marker suggestions from saved calibration views

1. Use a separately fitted optics candidate from the exact camera and mode.
   Confirm that the recorded checkerboard was rigidly attached to the club.
2. In the existing annotation editor, confirm the physical checkerboard
   axes and hand-label the 4 or 5 visible dots in one fitting frame.
3. Open **Suggest markers before the first fit**. Select the anchor and queue
   2–8 other perspectives with the same confirmed physical board axes.
   Request suggestions, then reload the queued images on the replay timeline
   and confirm their board axes. Dashed circles are suggested labels, never
   clicked points. Correct or omit a dot; no suggestion is added automatically.
4. Hold back independent, manually annotated images. Model-assisted payloads
   cannot be used for independent held-out checks in this review, including
   reloading or importing the same annotation payload. The existing fitter
   still requires diverse fit support and at least two held-out views per dot.

The backend reads and verifies the exact replay frame payloads, rejects
repeated pixels even when only chroma differs, and matches components of
the unmodified luma. Geometric proposals require an anchor plus two
distinct views with sufficient angular parallax. Missing, ambiguous and
contested assignments remain unresolved. The request does not generate
estimates for absent dots or save measurements. The first fit is still a
candidate, not a physically calibrated face or validated impact result.

The protected-route tests use generated NV12 pixels with an unrelated
reflection, purposefully duplicated evidence and tampered bytes. A separate
Chromium workflow checks the same UI from annotation through independent
review and verifies suggestions never populate the clicked coordinates.
