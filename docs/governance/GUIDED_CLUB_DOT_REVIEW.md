# Recorded club dot centre and board scale review

Base: fcd850345a87d645cd8198f25a0ce11869cf808f (draft PR #425).
The owner's calibration follow-up authorizes narrow changes to the existing
guide, original-frame routes, local dot detection, marker triangulation
diagnostics and tests. No benchmark or physical validation gate changes.

- Use the existing exact-camera/mode optics. When the measured club board
  square differs, provide its actual square size separately. Inner corner
  counts remain inherited. The candidate binds the unmodified optics bytes
  and records the actual board geometry. A different scale is not promoted
  into the existing sidecar/face-datum path.
- Review subpixel dot centres operates on the original raw luminance near an
  operator-identified dot. The broad-dot variant needs closed and consistent
  interpolated contours at three brightness levels; ambiguous or connected
  reflections are withheld. It does not choose a label or use any fitted
  geometry. Cyan proposals change no marks until explicitly accepted.
- The same thresholds, fit/holdout separation and visible evidence gates apply.
  Every over-limit held-out frame and marker is listed rather than stopping at
  the first such residual. A selected frame can be replaced by a different
  pose-checked original; nearby/repeated rasters of that excluded view are
  not used for replacement. Retained marks preserve their roles.
- Candidate geometry is for review and is not a calibrated physical impact.
  Do not reuse a withheld or model-assisted observation as independent proof.
  Preserve the previous diagnostic export when reconsidering a control image.
