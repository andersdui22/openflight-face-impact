"""Windows USB monochrome acquisition using OpenFlight's existing frame ring.

OpenCV is imported lazily. A camera factory can be injected for hardware-free
tests. Timestamps are host arrival times, never camera exposure timestamps.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass
from queue import Empty, Full, Queue
from statistics import fmean, median, pstdev, quantiles
from typing import Callable

import numpy as np

from .native_payload_cadence import traced_payload_host_cadence
from .triggered_buffer import CameraFrame, TriggeredFrameBuffer


def interval_stats(values):
    if not values:
        return None
    percentiles = quantiles(values, n=100, method="inclusive") if len(values) > 1 else [values[0]] * 99
    return {"count": len(values), "min": min(values), "max": max(values), "mean": fmean(values),
            "median": median(values), "stddev": pstdev(values), "p05": percentiles[4], "p95": percentiles[94],
            "p99": percentiles[98]}


def diagnostic_timing(samples):
    """Compare adjacent samples in each clock domain independently."""
    clocks = {"host_arrival_ms": [], "sample_timestamp_ms": [], "native_callback_ms": [],
              "callback_to_readout_ms": [], "python_processing_ms": [], "sample_duration_ms": []}
    repeated_sample_timestamps = []
    discontinuities = []
    for (host, sample), (previous_host, previous) in zip(samples[1:], samples):
        clocks["host_arrival_ms"].append((host - previous_host) / 1e6)
        previous, sample = previous or {}, sample or {}
        old_time, new_time = previous.get("sample_time_100ns"), sample.get("sample_time_100ns")
        if old_time is not None and new_time is not None:
            clocks["sample_timestamp_ms"].append((new_time - old_time) / 10_000)
            repeated_sample_timestamps.append(new_time == old_time)
        old_tick, new_tick = previous.get("native_callback_qpc_ticks"), sample.get("native_callback_qpc_ticks")
        frequency = sample.get("qpc_frequency_hz")
        if old_tick is not None and new_tick is not None and frequency and frequency == previous.get("qpc_frequency_hz"):
            clocks["native_callback_ms"].append((new_tick - old_tick) * 1000 / frequency)
    for _, sample in samples:
        if sample is None:
            continue
        callback, readout = sample.get("native_callback_qpc_ticks"), sample.get("native_readout_qpc_ticks")
        frequency = sample.get("qpc_frequency_hz")
        if callback is not None and readout is not None and frequency and readout >= callback:
            clocks["callback_to_readout_ms"].append((readout - callback) * 1000 / frequency)
        arrived = sample.get("python_arrival_perf_ns")
        processed = sample.get("python_processed_perf_ns")
        if arrived is not None and processed is not None and processed >= arrived:
            clocks["python_processing_ms"].append((processed - arrived) / 1e6)
        duration = sample.get("sample_duration_100ns")
        if duration is not None:
            clocks["sample_duration_ms"].append(duration / 10_000)
        if sample.get("discontinuity") is not None:
            discontinuities.append(sample["discontinuity"])
    return {
        **{key: interval_stats(values) for key, values in clocks.items()},
        "adjacent_equal_sample_timestamps": sum(repeated_sample_timestamps) if repeated_sample_timestamps else None,
        "discontinuities": sum(discontinuities) if discontinuities else None,
        "dropped_frames": None,
    }


def preview_luminance(image):
    """Sample raw luminance codes for setup on the diagnostics worker."""
    stride = max(1, math.ceil(math.sqrt(image.size / 16_384)))
    sample = image[::stride, ::stride]
    bins = np.bincount((sample // 16).ravel(), minlength=16)
    return {
        "mean": float(sample.mean()), "median": float(np.median(sample)),
        "min": int(sample.min()), "max": int(sample.max()),
        "p95_minus_p05": float(np.percentile(sample, 95) - np.percentile(sample, 5)),
        "histogram": bins.tolist(), "count": int(sample.size),
        "nominal_range": None,
    }


@dataclass(frozen=True)
class UsbCameraSettings:
    device_index: int = 0
    width: int = 640
    height: int = 400
    requested_fps: float = 120.0
    pre_frames: int = 18
    post_frames: int = 6
    driver_exposure: float | None = None
    driver_gain: float | None = None


class WindowsUsbCamera:
    """Single reader owns a USB device and feeds the existing ring buffer."""

    def __init__(self, settings: UsbCameraSettings | None = None, *,
                 camera_factory: Callable | None = None, selected_identity: str | None = None,
                 identity_factory: Callable | None = None, diagnostic_capacity: int | None = None):
        self.settings = settings or UsbCameraSettings()
        if identity_factory is not None and (camera_factory is not None or not selected_identity):
            raise ValueError("identity factory requires one selected device identity")
        if selected_identity is not None and identity_factory is None:
            raise ValueError("selected identity requires an identity-capable capture provider")
        self._factory = camera_factory
        self._identity_factory = identity_factory
        self._selected_identity = selected_identity
        self._opened_identity = None
        self._identity_status = "not_opened" if selected_identity else "unverified_index"
        self.ring = TriggeredFrameBuffer(self.settings.pre_frames, self.settings.post_frames,
                                         capacity=diagnostic_capacity)
        self.continuous_recording = None
        self._camera = None
        self._thread = None
        self._stop = threading.Event()
        self._last_error: str | None = None
        self.negotiated: dict[str, float] | None = None
        self._frames = 0
        self._delivered_dimensions: tuple[int, int] | None = None
        self._started_ns = None
        self._arrival_times_ns = deque(maxlen=256)
        self._timing_samples = deque(maxlen=256)
        self._control_requests = Queue(maxsize=1)
        self._preview_lock = threading.Lock()
        self._preview_count = 0
        self._preview_wall_ns = 0
        self._preview_cache = None
        self._preview_at_ns = 0
        self._driver_ranges = {}
        self._arrival_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._recovery_stop = threading.Event()
        self._recovery = None
        self._reported_controls = {}
        self.reported_native_mode = None
        self.reported_exposure_mode = None
        self._live_control_scope = None
        self._live_control_overrides = {}
        self.live_control_restore = None

    @property
    def reported_controls(self) -> dict:
        """Unverified driver control values, without conversion to sensor units."""
        return self._reported_controls

    @property
    def startup_preset_controls(self):
        return getattr(self._camera, "startup_preset_controls", None)

    @property
    def driver_ranges(self):
        return self._driver_ranges

    @property
    def native_diagnostics(self):
        with self._arrival_lock:
            samples = tuple(self._timing_samples)
        hashes = [sample.get("python_received_sha256") for _, sample in samples if sample]
        hashes = [digest for digest in hashes if digest is not None]
        frame = self.ring.latest_frame if self.is_running and self.ring.capture_capacity is not None else None
        return {
            "luminance": preview_luminance(frame.image) if frame is not None else None,
            "timing": diagnostic_timing(samples),
            "payload_host_cadence": traced_payload_host_cadence(samples),
            "payload_window": {"frames": len(hashes), "unique": len(set(hashes)),
                               "repeated": len(hashes) - len(set(hashes))} if hashes else None,
            "buffer": self.ring.diagnostics(),
            "preview": {"encodes": self._preview_count, "encode_wall_ms": self._preview_wall_ns / 1e6},
            "processed_frames": self.frames_received,
            "received_frames": getattr(self._camera, "native_frames_received", None),
        }

    @property
    def reconnect_enabled(self) -> bool:
        """Whether this adapter owns a recovery worker."""
        return self._recovery is not None and self._recovery.is_alive()

    def start_reconnecting(self, *, interval_s: float = 2.0) -> None:
        """Retry the selected device without owning two camera handles."""
        if not math.isfinite(interval_s) or interval_s <= 0:
            raise ValueError("invalid reconnect interval")
        self._validate_settings()
        with self._lifecycle_lock:
            if self.reconnect_enabled:
                return
            if self._camera is not None:
                raise RuntimeError("stop the existing reader before enabling recovery")
            self._recovery_stop.clear()
            self._recovery = threading.Thread(
                target=self._recover, args=(interval_s,), name="openflight-usb-recovery", daemon=True,
            )
            self._recovery.start()

    def _recover(self, interval_s):
        while not self._recovery_stop.is_set():
            if not self.is_running:
                try:
                    self._stop_reader(0)
                    if not self._recovery_stop.is_set():
                        self._start_reader()
                except Exception as exc:  # pylint: disable=broad-exception-caught
                    self._last_error = str(exc)
            self._recovery_stop.wait(interval_s)

    def _validate_settings(self):
        if (self.settings.device_index < 0 or self.settings.width < 1 or self.settings.height < 1
                or not math.isfinite(self.settings.requested_fps) or self.settings.requested_fps <= 0
                or any(value is not None and not math.isfinite(value)
                       for value in (self.settings.driver_exposure, self.settings.driver_gain))):
            raise ValueError("invalid USB camera settings")

    def _read_controls(self, camera):
        result = {}
        # CAP_PROP_EXPOSURE and CAP_PROP_GAIN are driver-dependent, including their units.
        for label, prop, value in (
            ("exposure", 15, self.settings.driver_exposure),
            ("gain", 14, self.settings.driver_gain),
        ):
            native = hasattr(camera, "control_range")
            if value is not None or native:
                applied = bool(camera.set(prop, value)) if value is not None else None
                reported = camera.get(prop) if native or applied else None
                result[label] = {
                    "requested": value, "accepted_by_driver": applied,
                    "reported": reported if reported is not None and math.isfinite(reported) else None,
                }
        return result

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def frames_received(self) -> int:
        return self._frames

    @property
    def delivered_size(self) -> tuple[int, int] | None:
        """Dimensions observed by this active reader, even between ring fills."""
        return self._delivered_dimensions if self.is_running and not self._stop.is_set() else None

    @property
    def identity_diagnostics(self) -> dict:
        """Report selected identity and identity read from the actual open handle."""
        return {
            "selected": self._selected_identity,
            "opened": self._opened_identity,
            "status": self._identity_status,
            "backend": (getattr(self._camera, "capture_backend", None) or ("fixture" if (self._selected_identity or "").startswith("fixture:") else
                        "identity_provider" if self._identity_factory else
                        "injected_fixture" if self._factory else "opencv_directshow")),
        }

    @property
    def host_frame_intervals_ms(self) -> dict | None:
        """Describe the rolling delivery window without inferring exposure times."""
        with self._arrival_lock:
            samples = tuple(self._arrival_times_ns)
        intervals = [(later - earlier) / 1_000_000 for earlier, later in zip(samples, samples[1:])]
        return interval_stats(intervals)

    @property
    def delivered_fps(self) -> float | None:
        """Observed frame arrivals over a rolling window, not sensor FPS."""
        with self._arrival_lock:
            samples = tuple(self._arrival_times_ns)
        if len(samples) < 2 or samples[-1] <= samples[0]:
            return None
        return (len(samples) - 1) * 1_000_000_000 / (samples[-1] - samples[0])

    def start(self) -> None:
        with self._lifecycle_lock:
            if not self.reconnect_enabled:
                self._start_reader()

    def _start_reader(self):
        if self.is_running:
            return
        if self._camera is not None:
            raise RuntimeError("camera shutdown is still in progress")
        self._validate_settings()
        if self._identity_factory is not None:
            factory = self._identity_factory
            properties = (3, 4, 5)
        elif self._factory is None:
            try:
                import cv2  # pylint: disable=import-outside-toplevel
            except ImportError as exc:
                raise RuntimeError("Windows USB capture requires opencv-python") from exc
            factory = lambda index: cv2.VideoCapture(index, cv2.CAP_DSHOW)
            properties = (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT, cv2.CAP_PROP_FPS)
        else:
            factory = self._factory
            # OpenCV's stable numeric CAP_PROP_* IDs; fixtures use the same.
            properties = (3, 4, 5)
        self.negotiated = None
        self._reported_controls = {}
        self.reported_native_mode = None
        self.reported_exposure_mode = None
        self._opened_identity = None
        if self._selected_identity:
            self._identity_status = "opening"
        try:
            camera = factory(self._selected_identity if self._identity_factory else self.settings.device_index)
        except Exception:
            if self._selected_identity:
                self._identity_status = "identity_unavailable"
            raise
        try:
            if not camera.isOpened():
                raise RuntimeError(f"USB camera index {self.settings.device_index} could not be opened")
            if self._selected_identity:
                identity = getattr(camera, "opened_identity", None)
                if (not isinstance(identity, str)
                        or identity.casefold() != self._selected_identity.casefold()):
                    self._identity_status = "identity_mismatch"
                    raise RuntimeError("Opened camera identity does not match selected camera")
                self._opened_identity = identity
                self._identity_status = "fixture_match" if identity.startswith("fixture:") else "handle_match"
            for prop, value in zip(properties, (self.settings.width, self.settings.height, self.settings.requested_fps)):
                camera.set(prop, value)
            reported_mode = (camera.get(prop) for prop in properties)
            self.negotiated = {
                label: value if math.isfinite(value) and value > 0 else None
                for label, value in zip(("width", "height", "reported_fps"), reported_mode)
            }
            if hasattr(camera, "configure_driver_exposure"):
                camera.configure_driver_exposure()
            self._reported_controls = self._read_controls(camera)
            self._driver_ranges = (
                {name: camera.control_range(prop) for name, prop in (("exposure", 15), ("gain", 14))}
                if hasattr(camera, "control_range") else {}
            )
            if hasattr(camera, "mode_diagnostics"):
                self.reported_native_mode = camera.mode_diagnostics()
                self.reported_exposure_mode = camera.exposure_diagnostics()
            self._restore_live_controls(camera)
        except Exception:
            camera.release()
            self._opened_identity = None
            if self._selected_identity and self._identity_status != "identity_mismatch":
                self._identity_status = "identity_unavailable"
            raise
        # The previous reader is fully stopped before a new session starts.
        # Reuse the same ring while discarding stale frames and shot identity.
        self.ring.reset()
        with self._preview_lock:
            self._preview_count = 0
            self._preview_wall_ns = 0
            self._preview_cache = None
            self._preview_at_ns = 0
        self._camera = camera
        self._delivered_dimensions = None
        self._last_error = None
        with self._arrival_lock:
            self._arrival_times_ns.clear()
            self._timing_samples.clear()
            self._frames = 0
            self._started_ns = time.monotonic_ns()
        self._stop.clear()
        self._thread = threading.Thread(target=self._read_loop, name="openflight-usb-reader", daemon=True)
        self._thread.start()

    def change_native_controls(self, data):
        if not self.is_running or not hasattr(self._camera, "change_controls"):
            raise ValueError("Start a physical Media Foundation camera before changing controls")
        future = Future()
        try:
            self._control_requests.put_nowait((data, future))
            return future.result(timeout=3)
        except Full as error:
            raise RuntimeError("Another camera control request is still pending") from error
        except FutureTimeout as error:
            cancelled = future.cancel()
            message = "Camera control request cancelled before application" if cancelled else (
                "Camera control completion is unknown; refresh driver readback before retrying"
            )
            raise RuntimeError(message) from error

    def _service_native_controls(self):
        try:
            data, future = self._control_requests.get_nowait()
        except Empty:
            return
        if not future.set_running_or_notify_cancel():
            return
        # A partial application or a driver error can also change the image.
        # Mark the host-arrival boundary without resetting acquisition.
        self.ring.mark_preview_settings_change()
        try:
            result = self._camera.change_controls(data)
            self._update_control_readback(self._camera, result)
            self._remember_confirmed_live_controls(result, reset=data.get("restore_all") is True)
        except (ValueError, RuntimeError, OSError) as exc:
            future.set_exception(exc)
        else:
            future.set_result(result)

    def _update_control_readback(self, camera, receipt):
        for name in ("exposure", "gain"):
            if name in receipt["results"]:
                row = receipt["controls"].get(name, {})
                self._reported_controls = {
                    **self._reported_controls,
                    name: {**receipt["results"][name], "reported": row.get("reported")},
                }
        self.reported_exposure_mode = camera.exposure_diagnostics()

    def _control_scope(self):
        if (self._identity_status != "handle_match" or not self._opened_identity
                or not self.reported_native_mode):
            return None
        return self._opened_identity.casefold(), dict(self.reported_native_mode)

    @staticmethod
    def _confirmed_control_changes(receipt):
        confirmed = {}
        for name, result in receipt["results"].items():
            if not result.get("accepted_by_driver"):
                continue
            mode = result.get("requested_mode")
            value = result.get("requested")
            actual = receipt["controls"].get(name, {})
            if mode == "auto" and actual.get("reported_mode") == "auto":
                confirmed[name] = {"mode": "auto"}
            elif mode in ("manual", "default") and isinstance(value, int) and not isinstance(value, bool):
                matches = actual.get("reported_mode") == "manual" and actual.get("reported") == value
                if matches and result.get("observed_as_requested", True) is True:
                    confirmed[name] = {"mode": mode}
                    if mode == "manual":
                        confirmed[name]["value"] = value
        return confirmed

    def _remember_confirmed_live_controls(self, receipt, *, reset):
        scope = self._control_scope()
        if scope is None or not self.reconnect_enabled or (not receipt["results"] and not reset):
            return
        if reset or self._live_control_scope != scope:
            self._live_control_overrides = {}
        self._live_control_scope = scope
        # A newer request with missing/different readback must not leave the
        # earlier confirmed value queued for a later reconnect.
        for name in receipt["results"]:
            self._live_control_overrides.pop(name, None)
        self._live_control_overrides.update(self._confirmed_control_changes(receipt))
        self.live_control_restore = None

    def _restore_live_controls(self, camera):
        if not self.reconnect_enabled or not self._live_control_overrides:
            return
        pending = set(self._live_control_overrides)
        confirmed = {}
        notice = "different-mode"
        if self._control_scope() == self._live_control_scope:
            try:
                receipt = camera.change_controls({"changes": self._live_control_overrides})
                self._update_control_readback(camera, receipt)
                confirmed = self._confirmed_control_changes(receipt)
                notice = "partial" if pending - confirmed.keys() else "restored"
            except (ValueError, RuntimeError, OSError):
                # Loss of a driver setting must not prevent ordinary camera
                # acquisition from resuming. Report uncertainty separately.
                notice = "unavailable"
        self.live_control_restore = {
            "state": notice, "confirmed": sorted(pending & confirmed.keys()),
            "unconfirmed": sorted(pending - confirmed.keys()),
        }

    def _read_loop(self) -> None:
        shape = None
        try:
            while not self._stop.is_set():
                self._service_native_controls()
                ok, image = self._camera.read()
                host_ns = getattr(self._camera, "host_arrival_ns", None) or time.monotonic_ns()
                if not ok or image is None:
                    raise RuntimeError("USB camera read failed or disconnected")
                if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.size == 0:
                    raise RuntimeError("unsupported USB frame format")
                if image.ndim == 3 and image.shape[2] in (3, 4):
                    # BGR to grayscale without requiring another OpenCV call.
                    image = np.clip(np.rint(
                        image[:, :, 0].astype(np.float32) * 0.114
                        + image[:, :, 1].astype(np.float32) * 0.587
                        + image[:, :, 2].astype(np.float32) * 0.299
                    ), 0, 255).astype(np.uint8)
                if image.ndim != 2:
                    raise RuntimeError("unsupported USB frame format")
                if shape is not None and shape != image.shape:
                    raise RuntimeError("USB frame dimensions changed during acquisition")
                if shape is None:
                    shape = image.shape
                    height, width = shape
                    self._delivered_dimensions = (width, height)
                frame = CameraFrame(
                    image=np.array(image, copy=True, order="C"),
                    sensor_timestamp_ns=host_ns,  # host-clock alias; NOT sensor exposure
                    host_timestamp_ns=host_ns,
                    exposure_us=0,  # unknown until hardware controls are validated
                    analogue_gain=0.0,  # unknown
                    sensor_timestamp_is_host_alias=True,
                    driver_sample=getattr(self._camera, "sample_metadata", None),
                    native_payload=getattr(self._camera, "native_payload", None),
                )
                self.ring.add_frame(frame)
                recording = self.continuous_recording
                if recording is not None:
                    recording.offer(frame)
                with self._arrival_lock:
                    self._arrival_times_ns.append(host_ns)
                    self._timing_samples.append((host_ns, getattr(self._camera, "sample_metadata", None)))
                    self._frames += 1
        except Exception as exc:  # pylint: disable=broad-exception-caught
            self._last_error = str(exc)
            if self._selected_identity:
                self._opened_identity = None
                self._identity_status = "continuity_lost"
        finally:
            recording = self.continuous_recording
            if recording is not None and not recording.finished.is_set() and not recording.stopped.is_set():
                recording.stop(self._last_error or "camera stopped before recording completed")
            self._stop.set()

    def stop(self, timeout_s: float = 3.0) -> None:
        with self._lifecycle_lock:
            self._recovery_stop.set()
            if self._recovery is not None:
                self._recovery.join(timeout_s)
                if self._recovery.is_alive():
                    raise TimeoutError("USB camera recovery did not stop; device still owned")
                self._recovery = None
            self._stop_reader(timeout_s)
            self._live_control_overrides.clear()
            self._live_control_scope = None
            self.live_control_restore = None

    def _stop_reader(self, timeout_s):
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout_s)
            if thread.is_alive():
                raise TimeoutError("USB camera reader did not stop; device still owned")
        if self._camera is not None:
            self._camera.release()
            self._camera = None
        self._thread = None
        try:
            _, future = self._control_requests.get_nowait()
        except Empty:
            pass
        else:
            future.cancel()
        self._opened_identity = None
        if self._selected_identity:
            self._identity_status = "not_opened"

    @property
    def last_frame_age_ms(self) -> float | None:
        """Host-clock age of the last frame delivered by this session."""
        with self._arrival_lock:
            if not self._arrival_times_ns:
                return None
            return (time.monotonic_ns() - self._arrival_times_ns[-1]) / 1_000_000

    @property
    def delivery_stale(self) -> bool:
        """Reject old frames even if the underlying driver is still blocked in read."""
        with self._arrival_lock:
            last = self._arrival_times_ns[-1] if self._arrival_times_ns else self._started_ns
        return (last is not None
                and time.monotonic_ns() - last > max(1e9, 3e9 / self.settings.requested_fps))

    def capture_preview_jpeg(self, view=None) -> bytes | None:
        """Encode the latest buffered frame; never read the device twice.

        OpenCV is only needed when preview is requested. This method never
        owns a camera handle or consumes a triggered capture.
        """
        if not self.is_running or self._stop.is_set() or self.delivery_stale:
            return None
        frame = self.ring.latest_frame
        if frame is None:
            return None
        try:
            import cv2  # pylint: disable=import-outside-toplevel
        except ImportError as exc:
            raise RuntimeError("USB preview requires opencv-python") from exc
        if self.ring.capture_capacity is None:
            return _encode_preview(cv2, frame, view)
        if not self._preview_lock.acquire(blocking=False):
            cached = self._preview_cache
            return cached[1] if cached is not None and cached[0] == view else None
        try:
            start_ns = time.monotonic_ns()
            if (self._preview_cache is None or self._preview_cache[0] != view
                    or start_ns - self._preview_at_ns >= 100_000_000):
                self._preview_cache = (view, _encode_preview(cv2, frame, view))
                self._preview_at_ns = time.monotonic_ns()
                self._preview_count += 1
                self._preview_wall_ns += self._preview_at_ns - start_ns
            return self._preview_cache[1]
        finally:
            self._preview_lock.release()

    def trigger(self, *, window: tuple[int, int] | None = None) -> bool:
        """Explicit software trigger; shot detection is outside Gate 03."""
        return (self.is_running and not self._stop.is_set() and not self.delivery_stale
                and self.ring.trigger(time.monotonic_ns(), window=window))

def _encode_preview(cv2, frame, view):
    image = frame.image
    if view is not None:
        from .camera_preview_views import render_preview_view  # pylint: disable=import-outside-toplevel
        image = render_preview_view(image, view)
    ok, encoded = cv2.imencode(".jpg", image)
    if not ok:
        raise RuntimeError("USB camera JPEG preview encoding failed")
    return encoded.tobytes()
