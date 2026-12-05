# In-app multi-view annotation

Open the saved recording, choose an optics candidate with matching camera
identity and native mode, and open **Annotate saved calibration frames**.
Select a replay frame and detect the complete board. Inspect the displayed
origin and axes against the same physical reference across views. Click only
visible dots and keep each letter assigned to the same physical dot. Add the
frame to either fitting or held-out validation. Byte-identical recorded
payloads cannot occur in both splits. Imported annotations remain available
as a separate source; the editor does not merge them with clicked points.

This removes the need to manually prepare the annotations JSON. The existing
rigid-board confirmation and reprojection checks are still required. Geometry
remains in board coordinates. A software candidate is not a physical clubface
model or a verified Face Impact result. Physical tests are deferred.

The supplied screenshot and E2E workflow are synthetic. Python tests use
generated board/marker geometry and verify exact saved-frame provenance.
