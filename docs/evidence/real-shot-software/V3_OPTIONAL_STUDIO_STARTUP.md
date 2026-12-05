# V3.0 optional Studio startup cost

The desktop loads and mounts Studio only when the user enters it. It remains
mounted across later navigation, so imported mesh and review state stay in
memory until the app closes. Kiosk Studio remains available through its
existing entry point. Everything is shipped locally; no CDN or new runtime.

Same-toolchain Vite build on the current V3 stack, before and after splitting:
initial JS 602.66 kB → 584.85 kB (173.58 → 168.69 kB reported gzip).
Studio's own JS is 20.18 kB, requested on entry. This measures startup
transfer size, not app-launch latency, GPU load or Windows ZIP shrinkage.

Chromium checks no Studio module request on Live, successful load on entry,
one request, and the same imported OBJ digest after leaving and returning.
The Windows packaged smoke also checks desktop startup does not create the
Studio component and entering Studio shows it. No change to calibration,
mesh fitting, measurement, or archive storage.
A failed module load shows a localized Studio error while Live stays usable.
The separate raw-preview screenshot in this evidence directory is from
synthetic inputs and documents the earlier preview warning.
