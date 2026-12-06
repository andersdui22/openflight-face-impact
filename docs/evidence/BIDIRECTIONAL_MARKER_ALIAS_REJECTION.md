# A disputed dot identity is not a contact observation

In the existing bounded contact-window tracker an ambiguous middle view can
be disambiguated by a recent angle. That is not sufficient when a separate
nearby full strong-dot view on the other side yields a conflicting assignment
of the very same detected dot. In such a case the middle frame remains
ambiguous and cannot contribute an observed pose or set the angle for the
next frame. The later full, directly observed match remains available.

Only independently matched full strong-dot anchors within two frame indexes
can veto a provisional correspondence. Duplicate, weak or absent anchors
cannot. Neither raw candidate thresholds, bidirectional delivery time, nor
a speed estimate changes. A validated launch is not inferred from ambiguity.

The bounded synthetic regression uses four symmetric corner observations
while the independently distinguishable fifth dot is occluded. Two opposite
directions of fitting used to choose incompatible slot assignments. Both
now withhold. Same-direction agreement and missing or weak alternate
anchors preserve the existing partial coverage.
