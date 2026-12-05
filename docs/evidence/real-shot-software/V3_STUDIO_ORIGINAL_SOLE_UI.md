# Review the original club sole in 3D Club Studio

1. Open a pickable original club scan. Review its scale and labelled
   landmarks with independent measured fit and reserved checks in one
   face coordinate frame.
2. After that registration succeeds, open **Review the club sole for
   Ground Impact**. Choose **Select sole triangles on mesh** and rotate
   the mesh to review the contact-capable underside. Select or remove
   source triangles by clicking; selected triangles are gold.
3. Inspect the complete region, confirm it includes the contact-capable
   sole and review without saving. A disconnected selection is rejected.

The local service reads the exact original bytes, recomputes the named
registration, and rebuilds the patch from the original mesh indexes.
It returns counts and registration agreement, not a new measured
calibration, a ground result or a Face Impact value. Visual-only
artwork and simplified display previews do not supply a calibrated sole.
The source file and reviewed geometry are not uploaded to external
services, stored or promoted to any profile by this step.

Developer tests used a generated OBJ: successful independent scale and
registration, one original patch, a disconnected second selection,
and then changed geometry evidence. No physical scanner or precision
validation. The follow-on integration is to carry this exact reviewed
source into the original Ground replay; the no-scan measured workflow
continues to work independently.
