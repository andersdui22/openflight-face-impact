# What a separately labeled third pose can check

This synthetic experiment projects a symmetric rectangular marker layout in
three different orientations under the existing calibrated camera model.
Steps are deliberately unequal and no sensor exposure times are supplied.

For a 180° cyclic label swap, the present per-frame pose solver fits the
same pixel observations at virtually the same residual. When both contact
endpoints are swapped, the angle between them remains small (about 4°).
Comparison to an earlier, independently labeled pose in this synthetic case
reveals a roughly 179° difference where the known sequence turned about 1°.
If the earlier pose is mislabeled in the same way, the whole sequence again
appears smooth.

The production profile matcher follows the saved reference order. It retains
both orders in otherwise identical runs with different reference bindings.
The automatic setup suggestion already refuses the indistinguishable case.
This is a limit of what image motion can establish, not evidence that the
live tracker replaces a correct identity. An independently labeled support
frame can expose inconsistency, but no timing-free rotation cutoff,
extrapolated pose or automatic relabeling is added.

```sh
uv run --extra camera pytest -q tests/test_contact_pose_alias_diagnostic.py
```
