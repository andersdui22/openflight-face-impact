# Show model clearance beside the two Ground replay outcomes

The non-saving Ground Impact and Low Point Replay review now shows the
lowest modelled sole points for each qualified original pose. The
horizontal axis is projected distance before or after the independently
reviewed stationary ball. The vertical axis is clearance from the
reviewed ground plane.

A dot marks a unique offset for that frame; a bar preserves the range
when equally low sole vertices have different offsets. This display does
not connect samples or infer an unobserved trajectory. A negative
clearance is a model overlap, not an observed ground contact.

The existing first modeled crossing and lowest sampled position remain
different quantities. Each is marked only when that estimator supports
it. If independent original frame evidence or poses are incomplete
the sampled chart is not produced. Older review responses still use
the simpler offset display. No new measurement or archive path is enabled.

The screenshot depicts an explicitly synthetic browser response;
synthetic native-recording tests also verify the real solver's
per-frame coordinates and abstention.
