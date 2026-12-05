"""Traced byte-distinct input rate on the common host-arrival clock only."""

_MIN_WINDOW_NS = 100_000_000


def traced_payload_host_cadence(samples):
    """Use only the latest uninterrupted hashed arrivals; never infer exposure cadence."""
    suffix = []
    newer_sequence = None
    newer_host = None
    for host, sample in reversed(samples):
        if not sample:
            break
        digest = sample.get("python_received_sha256")
        sequence = sample.get("delivery_sequence")
        if (not isinstance(digest, str) or not digest
                or not isinstance(sequence, int) or isinstance(sequence, bool)):
            break
        if newer_sequence is not None and (sequence != newer_sequence - 1 or host > newer_host):
            break
        suffix.append((host, digest))
        if sample.get("discontinuity") is not False:
            break
        newer_sequence, newer_host = sequence, host
    if len(suffix) < 3:
        return None
    elapsed = suffix[0][0] - suffix[-1][0]
    if elapsed < _MIN_WINDOW_NS:
        return None
    unique = len({digest for _, digest in suffix})
    second = elapsed / 1e9
    return {
        "frames": len(suffix),
        "unique_payloads": unique,
        "host_window_ms": second * 1000,
        "host_deliveries_per_second": (len(suffix) - 1) / second,
        "new_payloads_per_second": (unique - 1) / second,
    }
