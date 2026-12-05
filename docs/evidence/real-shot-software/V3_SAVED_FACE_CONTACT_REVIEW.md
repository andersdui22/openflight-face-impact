# Reuse measured face geometry in contact replay

Open the strike recording, select a named club and go to **Settings →
Calibration → Build a contact review from original frames**. When the saved
club has measured live geometry and its optics match the original camera
and mode, the review reuses the measured face, physical marker labels,
ball radius and measurement sources. The calibration ID references the
same optics digest. The alternative **Enter independent measurements for
this review** remains available. Changing the geometry source clears
frame annotations and requires new confirmation; it never changes the
saved club.

Both original frames still need independently identified marker locations
and visible optical rim observations. Contact phase still requires an
independent basis; saved geometry does not establish exposure times.

In **Inspect optical rim candidates**, use **Show diagnostic hints in contact
review** to display a proposed or partial outline as a green aid on matching
original frames only. The aid is tied to recording ID, frame index and
payload SHA-256. It is not a ball observation, never counts toward the
required annotations and never enters a solver request. Manually marked
rim points remain yellow. The hints can be hidden when checking the original
pixels. An absent, clipped, or ambiguous optical boundary remains a reason
to withhold the contact estimate.

Developer tests used a generated planar iron and a curved wood with the fifth
dot hidden in one frame. They submitted original observations to the real
Flask backend and checked the selected optics, exact saved geometry, known
synthetic impact and unchanged archive. The diagnostic overlay was tested in
the browser with an explicitly mocked candidate response. No physical
precision, timing or hardware validation is implied.
