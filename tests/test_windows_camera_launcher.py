"""The ELP launcher is staged with the complete Windows camera backend."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_elp_launcher_requires_and_is_staged_with_the_camera_backend():
    command = (ROOT / "scripts" / "Record-with-ELP-camera.cmd").read_text(encoding="utf-8")
    build = (ROOT / "scripts" / "build-face-impact-windows.ps1").read_text(encoding="utf-8")
    assert "OPENFLIGHT_FACE_IMPACT_CAMERA" not in command
    assert r"resources\backend\OpenFlightFaceImpactBackend.exe" in command
    assert "OpenFlight Face Impact.exe" in command
    assert "face_impact_mf.dll" in build
    assert "cv2/cv2.pyd" in build
    assert "Record-with-ELP-camera.cmd" in build
    assert "Record with ELP camera.cmd" in build
