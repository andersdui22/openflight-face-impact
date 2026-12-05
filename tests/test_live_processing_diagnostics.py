"""Measure runtime work and queue saturation without claiming sensor timing."""

from threading import Event

import numpy as np
from test_live_shot_recording import _frame, _live, _wait_for

from openflight.camera.live_shot_recording import LiveShotRecording


def test_detector_work_is_measured_separately_from_arrival_and_queue_losses(monkeypatch):
    entered, resume = Event(), Event()
    observe = LiveShotRecording._observe

    def controlled_observe(self, index, frame):
        if index == 0:
            entered.set()
            assert resume.wait(2)
        return observe(self, index, frame)

    monkeypatch.setattr(LiveShotRecording, "_observe", controlled_observe)
    live = _live()
    try:
        image = np.zeros((120, 160), dtype=np.uint8)
        live.offer(_frame(0, image, content_index=0))
        assert entered.wait(2)
        for index in range(1, live.queue.maxsize + 15):
            live.offer(_frame(index, image, content_index=index))
        snapshot = live.diagnostics()
        assert snapshot["input_diagnostics"]["queue_skipped_frames"] == 14
        assert snapshot["processing_diagnostics"]["detector_queue_peak"] == live.queue.maxsize
        assert snapshot["processing_diagnostics"]["detector"]["samples"] == 0
        resume.set()
        _wait_for(lambda: live.diagnostics()["processing_diagnostics"]["detector"]["samples"] > 0)
    finally:
        resume.set()
        live.stop()
        assert live.finished.wait(2)
    timing = live.diagnostics()["processing_diagnostics"]
    assert timing["detector"]["p95_ns"] > 0
    assert timing["detector"]["max_ns"] >= timing["detector"]["p95_ns"]
    assert timing["analysis_and_save"]["samples"] == 0
    assert timing["clock"] == "process_monotonic_wall"
