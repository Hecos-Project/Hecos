import sys
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.core.vision_core.camera import device_registry, frame_broker
from hecos.core.vision_core.camera.browser_relay import get_browser_relay
from hecos.core.vision_core.config.schema import VisionCameraHubConfig


def test_camera_lock_is_shared_between_registry_and_broker():
    assert device_registry.CAMERA_HARDWARE_LOCK is device_registry._PROBE_LOCK
    assert frame_broker._CAPTURE_LOCK is device_registry.CAMERA_HARDWARE_LOCK


def test_probe_usb_cameras_yields_when_browser_claims_camera():
    relay = get_browser_relay()
    try:
        relay.claim_camera(ttl_sec=5.0)
        with patch.object(device_registry, "_open_capture_fast") as mock_open:
            res = device_registry.probe_usb_cameras(max_indices=2, force_refresh=False)
        mock_open.assert_not_called()
        assert isinstance(res, list)
    finally:
        relay.release_claim()


def test_background_capture_skips_live_probe_on_auto_max():
    cfg = VisionCameraHubConfig(
        active_camera_id="usb_0",
        prefer_browser_relay=False,
        capture_resolution_mode="auto_max",
    )
    with patch("hecos.core.vision_core.camera.device_registry.probe_usb_cameras") as mock_probe, \
         patch.object(frame_broker, "_capture_opencv_source", return_value=None) as mock_cap:
        frame_broker.capture_ephemeral_frame(cfg, allow_backoff=True)
        mock_probe.assert_not_called()
        mock_cap.assert_called_once()


def test_monitor_classifies_native_crash_for_auto_restart():
    import hecos.monitor as mon

    class FakeProc:
        def __init__(self, rc):
            self.returncode = rc

        def poll(self):
            return self.returncode

    with patch("hecos.monitor.subprocess.Popen", return_value=FakeProc(3221226356)), \
         patch("hecos.monitor.monitor_log") as mock_log:
        outcome = mon.start_and_monitor("hecos.modules.web_ui.server")
        assert isinstance(outcome, tuple) and outcome[0] == "crash"
        assert any("0xC0000374" in str(call) for call in mock_log.call_args_list)

    with patch("hecos.monitor.subprocess.Popen", return_value=FakeProc(0)), \
         patch("hecos.monitor.monitor_log"):
        assert mon.start_and_monitor("hecos.modules.web_ui.server") == "clean_exit"

