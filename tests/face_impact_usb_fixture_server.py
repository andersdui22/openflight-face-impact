"""Loopback-only backend entry point for hardware-free browser and Windows smoke tests."""

import os
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import sleep
from uuid import uuid4

import numpy as np

from openflight import server
from openflight.camera import camera_setup_routes as setup_routes
from openflight.camera.calibration_profile import CameraCalibrationProfile
from openflight.camera.calibration_store import save_calibration_profile
from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.offline_capture_preflight import preflight_offline_capture
from openflight.camera.real_shot_tracking import synthetic_two_shot_sequence
from openflight.camera.windows_usb import UsbCameraSettings, WindowsUsbCamera


class FixtureDevice:
    """Deterministic images, including a different raster after reopening."""

    def __init__(self, width, height, level):
        self.image = np.tile(np.arange(width, dtype=np.uint8) + level, (height, 1))
        self.failure = None
        self.released = False

    def isOpened(self):
        return True

    def set(self, _prop, _value):
        return True

    def get(self, prop):
        return {3: 640, 4: 400, 5: 120}[prop]

    def read(self):
        sleep(0.015)
        if self.failure == "disconnect":
            return False, None
        if self.failure == "invalid":
            return True, self.image.astype(np.uint16)
        return True, self.image

    def release(self):
        self.released = True


class TrainingDevice(FixtureDevice):
    """Simulate the native adapter boundary, not contact or metric validation."""

    opened_identity = "synthetic-training-camera"
    capture_backend = "media_foundation"
    _width = 320
    _height = 200
    _fps = 30

    def __init__(self):
        super().__init__(self._width, self._height, 0)
        self.play = Event()
        self.sample_metadata = None
        self.native_payload = None
        self.sequence = 0
        self.stamp_pixels = True
        self.resume_delivery_after_play_frames = None
        frames = synthetic_two_shot_sequence()["frames"]
        blank = np.full_like(frames[0], 12)
        self.setup = frames[0].copy()
        self.setup[self.setup == 180] = 12
        self.scene = iter([*frames, *[blank] * 12])

    def get(self, prop):
        return {3: self._width, 4: self._height, 5: self._fps}[prop]

    def mode_diagnostics(self):
        """Report the generated raster mode through the native adapter shape."""
        return {
            "width": self._width, "height": self._height, "numerator": self._fps,
            "denominator": 1, "pixel_format": "NV12", "format": 2,
        }

    def exposure_diagnostics(self):
        """There is no driver exposure for generated images."""
        return None

    def show_second_club_at_address(self):
        """Change only the reflector pattern while keeping the same locked ball."""
        address = synthetic_two_shot_sequence()["frames"][0].copy()
        address[address == 255] = 12
        yy, xx = np.ogrid[:address.shape[0], :address.shape[1]]
        for x, y in ((25, 25), (56, 28), (23, 65), (64, 74)):
            address[(xx - x) ** 2 + (yy - y) ** 2 <= 4] = 255
        self.setup = address

    def read(self):
        sleep(1 / self._fps)
        if self.play.is_set():
            scene = next(self.scene, np.full_like(self.setup, 12))
        else:
            scene = self.setup
        image = np.full((self._height, self._width), 12, np.uint8)
        image[30:150, 50:210] = scene
        image[image == 180] = 230
        result = self._publish(image)
        remaining = self.resume_delivery_after_play_frames
        if remaining is not None and remaining > 0:
            self.sample_metadata.pop("delivery_sequence")
            if self.play.is_set():
                self.resume_delivery_after_play_frames -= 1
        return result

    def _publish(self, image):
        self.sequence += 1
        if self.stamp_pixels:
            image[0, 0] = self.sequence % 251
        self.native_payload = image.tobytes() + bytes(image.size // 2)
        self.sample_metadata = {
            "delivery_sequence": self.sequence,
            "python_received_sha256": sha256(self.native_payload).hexdigest(),
        }
        return True, image


class MetricTrainingDevice(TrainingDevice):
    """Emit the synthetic measured planar/curved contact scene in live order."""

    _width = 640
    _height = 480

    def __init__(self, *, with_native_receipts):
        from synthetic_live_metric_scene import synthetic_curved_contact

        super().__init__()
        self.with_native_receipts = with_native_receipts
        self.club, self.metric_setup, frames = synthetic_curved_contact(self.mode_diagnostics())
        self.opened_identity = self.club["camera_identity"]
        self.setup, post = frames
        self.scene = iter([self.setup] * 4 + [np.roll(post, n * 20, axis=1) for n in range(6)])

    def read(self):
        sleep(1 / self._fps)
        image = next(self.scene, np.full_like(self.setup, 12)) if self.play.is_set() else self.setup
        result = self._publish(image.copy())
        if self.with_native_receipts:
            self.sample_metadata.update(
                provenance="media_foundation_stream_sample", discontinuity=False,
            )
        else:
            self.sample_metadata.pop("delivery_sequence")
        return result


def install_fixture(directory):
    """Install mutually exclusive loopback test feeds and their controls."""
    devices = []

    def open_device(_index):
        if devices and not devices[-1].released:
            raise RuntimeError("fixture tried to open a competing camera")
        device = FixtureDevice(96, 64, 32) if not devices else FixtureDevice(80, 48, 64)
        devices.append(device)
        return device

    camera = WindowsUsbCamera(
        UsbCameraSettings(pre_frames=1, post_frames=1), camera_factory=open_device,
    )
    server.windows_usb_runtime = camera
    lifecycle = Lock()
    training = None

    @server.app.post("/api/test/synthetic-guided-replay")
    def guided_replay_fixture():
        if server.request.remote_addr != "127.0.0.1" or server.request.headers.get(
            "X-OpenFlight-Smoke"
        ) != "usb-fixture":
            return {"error": "fixture control unavailable"}, 404

        payload = server.request.get_json(silent=True) or {}
        family = payload.get("family", "iron")
        if family not in ("iron", "wood"):
            return {"error": "fixture family unavailable"}, 422

        from synthetic_guided_recordings import make_guided_recordings

        with lifecycle:
            os.environ["OPENFLIGHT_PHYSICAL_CAMERA_TOKEN"] = "synthetic-guided-authorization"
            setup_routes._managed = server.windows_usb_runtime  # pylint: disable=protected-access
            archive = directory / f"guided-{uuid4().hex}.sqlite3"
            server.app.config["OFFLINE_IMPACT_ARCHIVE_PATH"] = archive
            return make_guided_recordings(archive, family)

    @server.app.post("/api/test/usb-training/<action>")
    def training_fixture(action):
        nonlocal training
        if server.request.remote_addr != "127.0.0.1" or server.request.headers.get(
            "X-OpenFlight-Smoke"
        ) != "usb-fixture":
            return {"error": "fixture control unavailable"}, 404
        with lifecycle:
            if action in ("connect", "connect-metric", "connect-metric-missing-receipts"):
                current = server.windows_usb_runtime
                if current is not None:
                    current.stop()
                    recording = current.continuous_recording
                    if recording is not None and not recording.finished.wait(2):
                        return {"error": "previous training observer still active"}, 409
                training = (TrainingDevice() if action == "connect" else MetricTrainingDevice(
                    with_native_receipts=action == "connect-metric",
                ))
                mode = training.mode_diagnostics()
                os.environ["OPENFLIGHT_PHYSICAL_CAMERA_TOKEN"] = "synthetic-training-authorization"
                archive = directory / f"training-{uuid4().hex}.sqlite3"
                server.app.config["OFFLINE_IMPACT_ARCHIVE_PATH"] = archive
                training_camera = WindowsUsbCamera(
                    UsbCameraSettings(width=mode["width"], height=mode["height"], requested_fps=30),
                    selected_identity=training.opened_identity,
                    identity_factory=lambda _, device=training: device,
                )
                # Exercise the actual camera routes with a managed adapter.
                setup_routes._managed = training_camera  # pylint: disable=protected-access
                server.windows_usb_runtime = training_camera
                training_camera.start()
                if isinstance(training, MetricTrainingDevice):
                    return {"connected": True, "club": training.club, "setup": training.metric_setup}
                return {"connected": True}
            if action in (
                "prepare-face-landmarks", "prepare-face-surface",
                "prepare-fit-texture", "fit-texture-hashes",
            ) and training is not None:
                from synthetic_face_landmark_recording import (
                    fit_patch_fixture_hashes,
                    make_club_surface_recording,
                    make_face_landmark_recording,
                )

                archive_path = server.app.config["OFFLINE_IMPACT_ARCHIVE_PATH"]
                if action == "fit-texture-hashes":
                    return fit_patch_fixture_hashes(archive_path)
                if action in ("prepare-face-surface", "prepare-fit-texture"):
                    return make_club_surface_recording(archive_path, patch_case=action == "prepare-fit-texture")
                return make_face_landmark_recording(archive_path)
            if isinstance(training, TrainingDevice) and not training.released:
                if action == "repeat-luma":
                    training.stamp_pixels = False
                    return {"repeating_luma": True}
                if action == "hold-address":
                    training.stamp_pixels = True
                    training.setup = synthetic_two_shot_sequence()["frames"][0]
                    return {"stationary_address": True}
                if action == "pause-delivery-through-first-shot" and not isinstance(training, MetricTrainingDevice):
                    training.resume_delivery_after_play_frames = 19
                    return {"delivery_evidence_paused": True}
                if action == "second-club-at-address" and not isinstance(training, MetricTrainingDevice):
                    training.show_second_club_at_address()
                    return {"second_club_at_address": True}
            if action == "play" and training is not None and not training.released:
                training.play.set()
                return {"playing": True}
            return {"error": "unknown or unavailable training fixture action"}, 404

    @server.app.post("/api/test/usb-camera/<action>")
    def control_fixture(action):
        if server.request.remote_addr != "127.0.0.1" or server.request.headers.get(
            "X-OpenFlight-Smoke"
        ) != "usb-fixture":
            return {"error": "fixture control unavailable"}, 404
        with lifecycle:
            if action in ("disconnect", "invalid"):
                devices[-1].failure = action
                return {"action": action}
            if action == "restart":
                camera.stop()
                camera.start()
                return {"previous_handle_released": devices[-2].released}
            if action != "trigger":
                return {"error": "unknown fixture action"}, 404
            if not camera.trigger():
                return {"error": "fixture trigger unavailable"}, 409
            capture = camera.ring.wait_for_capture(2.0)
            if capture is None:
                return {"error": "fixture capture did not complete"}, 503
            try:
                preflight_offline_capture(capture)
            except ValueError as error:
                return {
                    "frame_sizes": [[f.image.shape[1], f.image.shape[0]] for f in capture.frames],
                    "pixel_levels": [int(f.image[0, 0]) for f in capture.frames],
                    "host_clock_aliases": [f.sensor_timestamp_is_host_alias for f in capture.frames],
                    "rejection": str(error),
                }
            raise RuntimeError("fixture capture unexpectedly passed independent timing preflight")


def main():
    port = str(int(os.environ.get("OPENFLIGHT_USB_TEST_PORT", "8080")))
    sys.argv[1:] = ["--mock", "--host", "127.0.0.1", "--web-port", port, "--no-logging"]
    with TemporaryDirectory(prefix="openflight-usb-fixture-") as directory:
        profile = Path(directory) / "optics.json"
        calibration = CheckerboardCalibration(
            (96, 64), np.array([[100., 0., 48.], [0., 100., 32.], [0., 0., 1.]]),
            np.zeros(5), 0., (0.25,),
        )
        save_calibration_profile(profile, CameraCalibrationProfile(calibration, "fixture:96x64"))
        os.environ["OPENFLIGHT_FACE_IMPACT_CALIBRATION_PROFILE"] = str(profile)
        install_fixture(Path(directory))
        server.windows_usb_runtime.start()
        try:
            server.main()
        finally:
            server.windows_usb_runtime.stop()


if __name__ == "__main__":
    main()
