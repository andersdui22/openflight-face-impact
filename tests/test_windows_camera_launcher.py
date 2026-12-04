"""The portable Windows folder must start the ELP camera without a manual env edit."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_elp_launcher_is_copied_into_the_portable_folder():
    command = (ROOT / "scripts" / "Record-with-ELP-camera.cmd").read_text(encoding="utf-8")
    build = (ROOT / "scripts" / "build-face-impact-windows.ps1").read_text(encoding="utf-8")
    assert "set OPENFLIGHT_FACE_IMPACT_CAMERA=1" in command
    assert "OpenFlight Face Impact.exe" in command
    assert "Record-with-ELP-camera.cmd" in build
    assert "Record with ELP camera.cmd" in build
