"""Development comparison using the production live optical and pose gates."""

from dataclasses import dataclass
from hashlib import sha256

from .contact_ball_motion_review import BallMotionReview, review_contact_ball_motion
from .real_shot_live_metric import _prepare_live_contact
from .real_shot_metric import ContactHypothesis

# pylint: disable=protected-access


@dataclass(frozen=True)
class NativeContactComparison:
    """Two conditional models with one recorded input basis, not a selected measurement."""

    frame_indexes: tuple[int, int]
    delivery_sequences: tuple[int, int]
    original_luma_sha256: tuple[str, str]
    models: BallMotionReview


def compare_native_contact_models(profile, observations, report, shot):
    """Compare using retained live luma and tracker observations, not synthetic timing.

    This developer-only API requires the active native evidence contract and
    never fills missing contours or marker poses. Only the ball's assumed
    trajectory differs between the two models.
    """
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=True,
    )
    before, after = prepared.bracket
    first, last = (sha256(image.tobytes()).hexdigest() for image in prepared.images)
    if first == last:
        raise ValueError("Both original departure luma images must be distinct")
    left, right = (ContactHypothesis(*geometry) for geometry in prepared.geometries)
    return NativeContactComparison(
        (before, after),
        (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last),
        review_contact_ball_motion(profile, left, right),
    )
