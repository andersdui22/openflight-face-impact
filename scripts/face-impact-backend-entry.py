"""PyInstaller entry point for the development-only Windows mock backend."""

import json
import os
import sys


def _stage(name):
    if os.environ.get("OPENFLIGHT_DESKTOP_INSTANCE"):
        print(f"OPENFLIGHT_STARTUP_STAGE:{name}", file=sys.stderr, flush=True)

if __name__ == "__main__":
    if sys.argv[1:2] == ["--offline-recording"]:
        from openflight.camera.offline_recording_cli import main as recording_main

        del sys.argv[1]
        recording_main()
    elif sys.argv[1:] == ["--static-reference-contract"]:
        from openflight.camera.static_reference_capture import REFERENCE

        print(json.dumps(REFERENCE))
    elif sys.argv[1:] == ["--static-reference-worker"]:
        from openflight.camera.static_reference_capture import worker_main

        worker_main()
    elif sys.argv[1:] == ["--media-foundation-inventory"]:
        from openflight.camera.windows_media_foundation import scan_devices

        print(json.dumps({"devices": scan_devices()}))
    elif sys.argv[1:] == ["--media-foundation-mode-contract"]:
        from openflight.camera.windows_media_foundation import validated_mode

        print(json.dumps([validated_mode(mode).settings() for mode in json.load(sys.stdin)]))
    else:
        _stage("entry-reached")
        _stage("server-import-start")
        from openflight.server import main

        _stage("server-import-complete")
        main()
