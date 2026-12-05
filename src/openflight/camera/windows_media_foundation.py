"""Media Foundation native capture handle used by the existing USB owner."""

from __future__ import annotations

import ctypes as c
import math
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns, perf_counter_ns

import numpy as np

_CONTROLS = {
    "exposure": 15, "gain": 14, "brightness": 100, "contrast": 101, "hue": 102,
    "saturation": 103, "sharpness": 104, "gamma": 105, "color_enable": 106,
    "white_balance": 107, "backlight_compensation": 108, "anti_flicker": 109,
    "pan": 200, "tilt": 201, "roll": 202, "zoom": 203, "iris": 205, "focus": 206,
    "low_light_compensation": 207,
}
# These are SDK enum labels, not camera ranges or defaults.
_ENUM_CONTROLS = {
    "anti_flicker": ("Off", "50 Hz", "60 Hz", "Automatic"),
    "low_light_compensation": ("Off", "On"),
}
_FORMATS = {1: "YUY2", 2: "NV12", 3: "MJPG"}
# Owner's requested training preset, not driver defaults or supported ranges.
ELP_IR_PICTURE_SETTINGS = {
    "contrast": 15, "brightness": 0, "gamma": 100, "sharpness": 7,
    "backlight_compensation": 64, "hue": 0, "saturation": 0, "white_balance": 4600,
}


class Mode(c.Structure):
    _fields_ = [(key, c.c_uint32) for key in ("width", "height", "numerator", "denominator", "format")]

    def settings(self):
        return {key: getattr(self, key) for key, _ in self._fields_} | {"pixel_format": _FORMATS[self.format]}


class Sample(c.Structure):
    _fields_ = [("time_100ns", c.c_int64), ("duration_100ns", c.c_int64), ("callback_time_100ns", c.c_int64),
                ("size", c.c_uint32), ("flags", c.c_uint32), ("discontinuity", c.c_uint32),
                ("callback_qpc_ticks", c.c_int64), ("qpc_frequency_hz", c.c_int64), ("readout_qpc_ticks", c.c_int64),
                ("delivery_sequence", c.c_uint64)]


_DEVICE = c.CFUNCTYPE(None, c.c_wchar_p, c.c_wchar_p)
_MODE = c.CFUNCTYPE(None, c.POINTER(Mode))


def _library():
    if sys.platform != "win32":
        raise OSError("Media Foundation is available on Windows")
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3] / "out/face-impact-native"))
    # Only load the bundled or locally built absolute DLL. No search path fallback.
    library = c.CDLL(str(root / "face_impact_mf.dll"))
    signatures = {
        "ofi_scan": (c.c_int32, [_DEVICE]),
        "ofi_modes": (c.c_int32, [c.c_wchar_p, _MODE]),
        "ofi_open": (c.c_int32, [c.c_wchar_p, c.POINTER(Mode), c.POINTER(c.c_void_p)]),
        "ofi_identity": (c.c_wchar_p, [c.c_void_p]),
        "ofi_read": (c.c_int32, [c.c_void_p, c.c_void_p, c.c_uint32, c.POINTER(Sample)]),
        "ofi_control": (c.c_int32, [c.c_void_p, c.c_uint32, c.c_int32, c.POINTER(c.c_int32), c.POINTER(c.c_int32)]),
        "ofi_control_range": (c.c_int32, [c.c_void_p, c.c_uint32, *([c.POINTER(c.c_int32)] * 5)]),
        "ofi_close": (None, [c.c_void_p]),
    }
    for name, (result, arguments) in signatures.items():
        function = getattr(library, name)
        function.restype = result
        function.argtypes = arguments
    return library


def _check(result, action):
    if result < 0:
        raise RuntimeError(f"Media Foundation {action} failed (0x{result & 0xffffffff:08X})")


def scan_devices():
    devices = []
    _check(_library().ofi_scan(_DEVICE(lambda link, name: devices.append({
        "identity": link, "name": name, "status": "Media Foundation",
    }))), "enumeration")
    counts = {}
    for device in devices:
        identity = device["identity"].casefold()
        counts[identity] = counts.get(identity, 0) + 1
    return [device for device in devices if counts[device["identity"].casefold()] == 1]


def announced_modes(identity):
    modes = {}

    def add(pointer):
        mode = pointer.contents
        if 0 < mode.width * mode.height <= 1920 * 1080 and mode.format in _FORMATS:
            row = mode.settings()
            modes[tuple(row.values())] = row

    _check(_library().ofi_modes(identity, _MODE(add)), "mode enumeration")
    return sorted(modes.values(), key=lambda m: (-m["numerator"] / m["denominator"], m["width"], m["format"]))


def validated_mode(data):
    keys = ("width", "height", "numerator", "denominator", "format")
    if not isinstance(data, dict):
        raise ValueError("Select an advertised native camera mode")
    for key in keys:
        if type(data.get(key)) is not int or not 0 < data[key] <= 0xFFFFFFFF:
            raise ValueError(f"Invalid native mode {key}: expected a positive 32-bit unsigned integer")
    mode = Mode(*(data[key] for key in keys))
    pixels = mode.width * mode.height
    if mode.format not in _FORMATS:
        raise ValueError("Unsupported native pixel format")
    if (pixels > 1920 * 1080 or (mode.format in (1, 2) and mode.width % 2)
            or (mode.format == 2 and mode.height % 2)):
        raise ValueError("Unsupported native raster dimensions for this pixel format")
    return mode


def preferred_elp_capture(devices, modes_for):
    """Resolve one preferred device and its exact announced mode without opening capture."""
    devices = [
        row for row in devices
        if isinstance(row.get("identity"), str) and _is_elp_ov9281(row["identity"])
    ]
    if not devices:
        return {"state": "not-found"}
    if len(devices) != 1:
        return {"state": "ambiguous-device"}
    camera = devices[0]
    matches = {}
    for row in modes_for(camera["identity"]):
        if (row["width"], row["height"], row["pixel_format"]) != (640, 480, "NV12"):
            continue
        mode = validated_mode(row).settings()
        if mode["pixel_format"] == "NV12" and abs(mode["numerator"] / mode["denominator"] - 210) < .05:
            matches[tuple(mode.values())] = mode
    if not matches:
        return {"state": "no-preferred-mode"}
    if len(matches) != 1:
        return {"state": "ambiguous-mode"}
    return {"state": "preferred", "device": camera, "mode": next(iter(matches.values()))}


def _is_elp_ov9281(identity):
    fields = identity.casefold().split("#")
    if len(fields) < 3 or fields[0] != "\\\\?\\usb":
        return False
    hardware = fields[1].split("&")
    return "vid_32e4" in hardware and "pid_9281" in hardware


def is_elp_ir_training_mode(identity, mode):
    """Match the same existing ELP/native mode selected by preferred startup."""
    row = mode.settings()
    return (_is_elp_ov9281(identity) and (mode.width, mode.height, row["pixel_format"]) == (640, 480, "NV12")
            and abs(mode.numerator / mode.denominator - 210) < .05)


class MediaFoundationCamera:
    """Read native samples on the existing camera reader thread."""

    capture_backend = "media_foundation"

    def __init__(self, identity, mode, exposure_mode, *, trace_payload=False):
        self._dll = _library()
        self._handle = c.c_void_p()
        self.mode = mode
        self._exposure_mode = exposure_mode
        self._trace_payload = trace_payload
        self.sample_metadata = None
        self.native_frames_received = 0
        self.native_payload = None
        self.host_arrival_ns = None
        self._buffer = c.create_string_buffer(4 * mode.width * mode.height)
        result = self._dll.ofi_open(identity, c.byref(mode), c.byref(self._handle))
        if result & 0xFFFFFFFF == 0xC00D36B4:  # MF_E_INVALIDMEDIATYPE
            raise RuntimeError("The exact native mode is unavailable or was rejected by the driver. Reload advertised modes.")
        _check(result, "exact-device open")
        self.opened_identity = self._dll.ofi_identity(self._handle)
        self._auto_accepted = None
        self.startup_preset_controls = None

    def isOpened(self):
        return bool(self._handle)

    def _control(self, prop, setting, value=0, flags=2):
        current, flag = c.c_int32(value), c.c_int32(flags)
        status = self._dll.ofi_control(self._handle, prop, setting, c.byref(current), c.byref(flag))
        return (current.value, flag.value) if status >= 0 else None

    def set(self, prop, value):
        if prop not in (14, 15) or (prop == 15 and self._exposure_mode != "manual"):
            return False
        return self._control(prop, True, int(value)) is not None

    def validate_manual_profile(self, exposure, gain):
        for label, prop, value in (("exposure", 15, exposure), ("gain", 14, gain)):
            limits = self.control_range(prop)
            if (value is None or limits is None or not limits["supports_manual"]
                    or not limits["minimum"] <= value <= limits["maximum"]
                    or (limits["step"] > 0 and (value - limits["minimum"]) % limits["step"])):
                raise ValueError(f"Profile {label} is unsupported by this camera. Select a supported manual value.")

    def apply_elp_ir_picture_settings(self):
        """Apply driver-supported IR picture settings without blocking camera startup on failure."""
        self.startup_preset_controls = {
            name: {"requested": value, "reported": None, "state": "not_exposed"}
            for name, value in ELP_IR_PICTURE_SETTINGS.items()
        }
        try:
            inventory = self.control_inventory()
        except (ValueError, RuntimeError, OSError):
            for row in self.startup_preset_controls.values():
                row["state"] = "readback_unavailable"
            return
        changes = {}
        for name, value in ELP_IR_PICTURE_SETTINGS.items():
            row, receipt = inventory.get(name), self.startup_preset_controls[name]
            if not row:
                continue
            receipt["reported"] = row["reported"]
            if (not row["supports_manual"] or not row["minimum"] <= value <= row["maximum"]
                    or (row["step"] > 0 and (value - row["minimum"]) % row["step"])):
                receipt["state"] = "unsupported"
                continue
            changes[name] = {"mode": "manual", "value": value}
        if not changes:
            return
        try:
            result = self.change_controls({"changes": changes})
        except (ValueError, RuntimeError, OSError):
            for name in changes:
                self.startup_preset_controls[name]["state"] = "request_failed"
            return
        for name, change in changes.items():
            receipt = self.startup_preset_controls[name]
            value = change["value"]
            actual = result["controls"].get(name, {})
            receipt["reported"] = actual.get("reported")
            if not result["results"][name]["accepted_by_driver"]:
                receipt["state"] = "rejected"
            elif receipt["reported"] is None or actual.get("reported_mode") is None:
                receipt["state"] = "readback_unavailable"
            elif receipt["reported"] == value and actual["reported_mode"] == "manual":
                receipt["state"] = "confirmed"
            else:
                receipt["state"] = "different"

    def get(self, prop):
        negotiation = {3: self.mode.width, 4: self.mode.height, 5: self.mode.numerator / self.mode.denominator}
        if prop in negotiation:
            return negotiation[prop]
        control = self._control(prop, False)
        return control[0] if control is not None else math.nan

    def control_range(self, prop):
        values = [c.c_int32() for _ in range(5)]
        if self._dll.ofi_control_range(self._handle, prop, *(c.byref(value) for value in values)) < 0:
            return None
        minimum, maximum, step, default, flags = (value.value for value in values)
        return {"minimum": minimum, "maximum": maximum, "step": step, "default": default,
                "supports_auto": bool(flags & 1), "supports_manual": bool(flags & 2)}

    @staticmethod
    def _enum_control_row(name, limits, current):
        if current is None:
            return None
        labels = _ENUM_CONTROLS[name]
        low, high, step, default = (limits[key] for key in ("minimum", "maximum", "step", "default"))
        if not 0 <= low <= high < len(labels) or (step <= 0 and low != high):
            return None
        options = {
            value: labels[value] for value in range(low, high + 1, max(step, 1))
        }
        if default not in options or current[0] not in options:
            return None
        return {
            **limits, "reported": current[0], "reported_mode": "manual",
            "supports_auto": False, "options": options,
            "requires_exposure_auto": name == "low_light_compensation",
        }

    def control_inventory(self):
        rows = {}
        for name, prop in _CONTROLS.items():
            limits = self.control_range(prop)
            if limits is None or limits["minimum"] > limits["maximum"]:
                continue
            current = self._control(prop, False)
            if name in _ENUM_CONTROLS:
                enum_row = self._enum_control_row(name, limits, current)
                if enum_row is not None:
                    rows[name] = enum_row
                continue
            rows[name] = {**limits, "reported": current[0] if current else None,
                          "reported_mode": {1: "auto", 2: "manual"}.get(current[1]) if current else None}
        return rows

    def change_controls(self, data):
        """Apply a validated batch on the active native handle and read actual values."""
        inventory = self.control_inventory()
        changes = data.get("changes", {})
        if not isinstance(changes, dict) or type(data.get("restore_all", False)) is not bool:
            raise ValueError("Invalid camera control request")
        if data.get("restore_all"):
            if changes:
                raise ValueError("Restore defaults must be a separate request")
            changes = {name: {"mode": "default"} for name, row in inventory.items()
                       if row["supports_manual"]}
        planned = {}
        for name, change in changes.items():
            if name not in inventory or not isinstance(change, dict):
                raise ValueError(f"Unsupported camera control: {name}")
            row = inventory[name]
            mode = change.get("mode")
            value = change.get("value")
            if mode == "auto" and row["supports_auto"]:
                raw = row["reported"] if row["reported"] is not None else row["default"]
            elif mode in ("manual", "default") and row["supports_manual"]:
                raw = row["default"] if mode == "default" else value
                if (type(raw) is not int or not row["minimum"] <= raw <= row["maximum"]
                        or (row["step"] > 0 and (raw - row["minimum"]) % row["step"])):
                    raise ValueError(f"{name} value is outside the driver range or step")
            else:
                raise ValueError(f"{name} does not support requested camera control mode")
            planned[name] = (raw, mode)
        low_light = "low_light_compensation"
        if low_light in planned and "exposure" in planned:
            # Low-light compensation is only writable in driver-reported auto exposure.
            # When switching away from Auto, apply it before the exposure change.
            first = "exposure" if planned["exposure"][1] == "auto" else low_light
            planned = {first: planned[first], **planned}
        results = {}
        for name, (value, mode) in planned.items():
            accepted = self._control(_CONTROLS[name], True, value, 1 if mode == "auto" else 2) is not None
            if name == "exposure" and accepted:
                self._exposure_mode = "auto" if mode == "auto" else "manual"
                self._auto_accepted = accepted if mode == "auto" else None
            results[name] = {"requested": value, "requested_mode": mode, "accepted_by_driver": accepted}
        readback = self.control_inventory() if results else inventory
        for name in results.keys() & _ENUM_CONTROLS.keys():
            actual = readback.get(name, {}).get("reported")
            results[name]["observed_as_requested"] = (
                results[name]["accepted_by_driver"] and actual == results[name]["requested"]
                if actual is not None else None
            )
        return {"controls": readback, "results": results}

    def configure_driver_exposure(self):
        if self._exposure_mode == "auto":
            self._auto_accepted = self._control(15, True, 0, 1) is not None

    def mode_diagnostics(self):
        return self.mode.settings()

    def exposure_diagnostics(self):
        reported = self._control(15, False)
        return {"requested_mode": self._exposure_mode, "auto_request_accepted": self._auto_accepted,
                "reported_mode": {1: "auto", 2: "manual"}.get(reported[1]) if reported else None}

    def read(self):
        for _ in range(32):
            sample = Sample(-1, -1, -1)
            result = self._dll.ofi_read(self._handle, self._buffer, len(self._buffer), c.byref(sample))
            _check(result, "sample read")
            if result == 0:
                self.host_arrival_ns = monotonic_ns()
                arrival_perf_ns = perf_counter_ns()
                self.native_frames_received += 1
                break
        else:
            raise RuntimeError("Media Foundation supplied no usable samples")
        payload = c.string_at(self._buffer, sample.size)
        image = analysis_raster(payload, self.mode)
        self.native_payload = payload
        self.sample_metadata = {
            "sample_time_100ns": sample.time_100ns if sample.time_100ns >= 0 else None,
            "sample_duration_100ns": sample.duration_100ns if sample.duration_100ns >= 0 else None,
            "source_reader_time_100ns": sample.callback_time_100ns if sample.callback_time_100ns >= 0 else None,
            "native_callback_qpc_ticks": sample.callback_qpc_ticks if sample.qpc_frequency_hz > 0 else None,
            "native_readout_qpc_ticks": sample.readout_qpc_ticks if sample.qpc_frequency_hz > 0 else None,
            "qpc_frequency_hz": sample.qpc_frequency_hz or None,
            "frame_processed_monotonic_ns": monotonic_ns(),
            "delivery_sequence": sample.delivery_sequence or None,
            "python_received_sha256": sha256(payload).hexdigest() if self._trace_payload else None,
            "python_arrival_perf_ns": arrival_perf_ns,
            "python_processed_perf_ns": perf_counter_ns(),
            "flags": sample.flags, "discontinuity": bool(sample.discontinuity),
            "sequence": None, "provenance": "media_foundation_stream_sample",
        }
        return True, image

    def release(self):
        if self._handle:
            self._dll.ofi_close(self._handle)
            self._handle = c.c_void_p()


def analysis_raster(payload, mode):
    width, height = mode.width, mode.height
    if mode.format == 3:
        import cv2

        # Verify JPEG dimensions before invoking a decoder, which allocates based on its header.
        _check_jpeg_dimensions(payload, width, height)
        image = cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_GRAYSCALE)
        if image is None or image.shape != (height, width):
            raise ValueError("Invalid Media Foundation MJPG sample")
        return image
    size = width * height
    expected = 2 * size if mode.format == 1 else size * 3 // 2
    if len(payload) != expected:
        raise ValueError("Unsupported Media Foundation raster stride or sample size")
    raw = np.frombuffer(payload, np.uint8)
    luminance = raw[::2] if mode.format == 1 else raw[:size]
    return luminance.reshape(height, width)


def _check_jpeg_dimensions(payload, width, height):
    # Bound JPEG decoding to the advertised native mode.
    if payload[:2] != b"\xff\xd8":
        raise ValueError("Invalid Media Foundation JPEG header")
    position = 2
    while position + 4 <= len(payload) and payload[position] == 255:
        marker = payload[position + 1]
        if marker == 255:
            position += 1
            continue
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(payload[position + 2:position + 4], "big")
        if length < 2 or position + 2 + length > len(payload):
            break
        if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
            dimensions = (int.from_bytes(payload[position + 7:position + 9], "big"),
                          int.from_bytes(payload[position + 5:position + 7], "big"))
            if dimensions == (width, height):
                return
            break
        position += 2 + length
    raise ValueError("Media Foundation JPEG dimensions differ from negotiated mode")
