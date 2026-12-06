# Held-out marker sensitivity in native contact

For each qualified endpoint with at least five strongly observed, bound dots,
hold each dot out in turn. Fit the remaining observed dots, compare the
held-out reprojection and the modeled pose origin and orientation, and rerun
contact using the same optical ball center at that endpoint. Output every
case, including failed fits. If there are only four strong dots, report that
the independent check was not available. Never fill a hidden dot or select a
replacement pose by choosing the smallest resulting residual.

In the controlled curved-face fixture, adding a 0.8 px localization error to
one reported dot moved the alternative face origin by more than 2 mm. Holding
out a **different** dot gave the largest reprojection residual in that example.
The diagnostic can reveal an unstable pose without justifying a claim about
which physical dot is at fault. The exact originals, delivery sequences and
existing live metric are unchanged. No physical accuracy or timing is implied.
