"""Read-only directional luma review bound to a saved address image window."""

from dataclasses import asdict

from .continuous_recording import read_payload
from .recording_observations import decode_recorded_luma


def _address_entries(manifest, data):
    if data.get("mode") != manifest["mode"]:
        raise ValueError("Optical edge review must use the original recording mode")
    if data.get("stationary_confirmed") is not True:
        raise ValueError("Confirm the ball is stationary throughout this review window")
    first = data.get("first_index")
    hashes = data.get("frame_sha256")
    if (
        not isinstance(first, int) or isinstance(first, bool) or first < 0
        or not isinstance(hashes, list) or not 1 <= len(hashes) <= 8
        or first + len(hashes) > len(manifest["frames"])
    ):
        raise ValueError("Choose one to eight consecutive saved address frames")
    entries = manifest["frames"][first:first + len(hashes)]
    if [entry["index"] for entry in entries] != list(range(first, first + len(hashes))):
        raise ValueError("Address window does not contain consecutive original frame indices")
    if [entry["sha256"] for entry in entries] != hashes:
        raise ValueError("The address review needs the hashes of the selected original frames")
    return entries


def review_recorded_optical_edges(stream, manifest, data):
    """Report source-luma transitions, never measured rim points or contact."""
    from .optical_edge_support_review import review_optical_edge_support

    entries = _address_entries(manifest, data)
    mode = manifest["mode"]
    images = [decode_recorded_luma(read_payload(stream, entry), mode) for entry in entries]
    if any(image.shape != (mode["height"], mode["width"]) for image in images):
        raise ValueError("Decoded address frame dimensions do not match the saved mode")
    review = review_optical_edge_support(
        images, center_xy_px=data.get("center_xy_px"), radius_px=data.get("radius_px"),
    )
    return {
        **asdict(review),
        "schema": "openflight-recorded-optical-edge-review-v1",
        "recording_id": manifest["id"], "mode": mode,
        "frame_indexes": [entry["index"] for entry in entries],
        "frame_sha256": [entry["sha256"] for entry in entries],
        "physically_validated": False, "sensor_contact_time_known": False,
    }
