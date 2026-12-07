"""常驻广播监听的契约测试：不依赖真实 WinRT / 蓝牙硬件。"""

import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from motedeck import ble_advertisement_watcher as watcher_mod


class FakeAdvertisement:
    def __init__(self, name="", services=(), companies=()):
        self.local_name = name
        self.service_uuids = list(services)
        self.manufacturer_data = [types.SimpleNamespace(company_id=item) for item in companies]


class FakeEvent:
    def __init__(self, advertisement, rssi=-55):
        self.advertisement = advertisement
        self.signal_strength_in_dbm = rssi


class FakeWatcher:
    status = 1
    instances = []

    def __init__(self):
        self.handlers = []
        self.started = False
        self.stopped = False
        FakeWatcher.instances.append(self)

    def add_received(self, handler):
        self.handlers.append(handler)
        return handler

    def remove_received(self, token):
        if token in self.handlers:
            self.handlers.remove(token)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def emit(self, event):
        for handler in list(self.handlers):
            handler(self, event)


def _install_fake_winrt():
    module = types.ModuleType("winrt.windows.devices.bluetooth.advertisement")
    module.BluetoothLEAdvertisementWatcher = FakeWatcher
    module.BluetoothLEScanningMode = types.SimpleNamespace(ACTIVE=1, PASSIVE=0)
    mods = {}
    for name in ("winrt", "winrt.windows", "winrt.windows.devices",
                 "winrt.windows.devices.bluetooth"):
        mods[name] = types.ModuleType(name)
    mods["winrt.windows.devices.bluetooth.advertisement"] = module
    return mock.patch.dict(sys.modules, mods)


class AdvertisementMatchTests(unittest.TestCase):
    def test_name_match(self):
        self.assertTrue(watcher_mod.is_target_advertisement(name="Chromecast Remote"))
        self.assertTrue(watcher_mod.is_target_advertisement(name="  chromecast remote  "))

    def test_signature_match(self):
        self.assertTrue(watcher_mod.is_target_advertisement(
            service_uuids=[watcher_mod.bluetooth_repair.HID_SERVICE,
                           "0000180f-0000-1000-8000-00805f9b34fb"],
            company_ids=[0x00E0],
        ))

    def test_partial_signature_and_unrelated_names_do_not_match(self):
        self.assertFalse(watcher_mod.is_target_advertisement(
            service_uuids=[watcher_mod.bluetooth_repair.HID_SERVICE], company_ids=[0x0001]))
        self.assertFalse(watcher_mod.is_target_advertisement(
            service_uuids=[], company_ids=[0x00E0]))
        self.assertFalse(watcher_mod.is_target_advertisement(name="MI RC"))
        self.assertFalse(watcher_mod.is_target_advertisement(company_ids=["not-a-number"]))


class StatusFileTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ad-watcher-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_valid_status_is_read(self):
        path = watcher_mod.status_path(self.root)
        payload = {"schema": 1, "seq": 3, "observed_at": 1000.0, "rssi": -60}
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(watcher_mod.read_status(self.root, now=1000.5), payload)

    def test_stale_and_malformed_status_are_ignored(self):
        path = watcher_mod.status_path(self.root)
        cases = (
            {"schema": 1, "seq": 1, "observed_at": 1.0, "rssi": -60},  # 过期
            {"schema": 2, "seq": 1, "observed_at": 1000.0, "rssi": -60},
            {"schema": 1, "seq": 0, "observed_at": 1000.0, "rssi": -60},
            {"schema": 1, "seq": 1, "observed_at": float("nan"), "rssi": -60},
            {"schema": 1, "seq": 1, "observed_at": 1000.0, "rssi": 40},
            {"schema": 1, "seq": 1, "observed_at": 1000.0, "rssi": -60, "address": 123},
        )
        for payload in cases:
            with self.subTest(payload=payload):
                path.write_text(json.dumps(payload), encoding="utf-8")
                self.assertIsNone(watcher_mod.read_status(self.root, now=1000.5))


class WatchLoopTests(unittest.TestCase):
    def setUp(self):
        FakeWatcher.instances = []

    def test_first_target_advertisement_is_written_without_address(self):
        written = []
        stop = threading.Event()

        def write(path, text):
            written.append(json.loads(text))

        ticks = iter([True, False, False])

        def sleep(_seconds):
            if next(ticks, False):
                FakeWatcher.instances[0].emit(FakeEvent(FakeAdvertisement(
                    services=[watcher_mod.bluetooth_repair.HID_SERVICE],
                    companies=[0x00E0])))
            else:
                stop.set()

        with _install_fake_winrt():
            code = watcher_mod.watch_main(
                ["status.json"], clock=lambda: 1000.0, sleep=sleep,
                write=write, stop_event=stop)
        self.assertEqual(code, 0)
        self.assertEqual(len(written), 1)
        row = written[0]
        self.assertEqual(row["seq"], 1)
        self.assertEqual(row["observed_at"], 1000.0)
        self.assertEqual(row["rssi"], -55)
        self.assertEqual(set(row), {"schema", "seq", "observed_at", "rssi"})
        self.assertTrue(FakeWatcher.instances[0].started)

    def test_unrelated_advertisement_is_not_written(self):
        written = []
        stop = threading.Event()
        ticks = iter([True, False])

        def sleep(_seconds):
            if next(ticks, False):
                FakeWatcher.instances[0].emit(FakeEvent(FakeAdvertisement(name="MI RC")))
            else:
                stop.set()

        with _install_fake_winrt():
            watcher_mod.watch_main(
                ["status.json"], clock=lambda: 1000.0, sleep=sleep,
                write=lambda path, text: written.append(text), stop_event=stop)
        self.assertEqual(written, [])


class ControllerReactionTests(unittest.TestCase):
    """广播命中必须绕过「已连接才自动启动」和重启预算耗尽这两个闸门。"""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ad-reaction-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        from motedeck.qt_settings_controller import SettingsController
        self.method = SettingsController._react_to_advertisement
        patcher = mock.patch(
            "motedeck.qt_settings_controller.logging_setup.get_logger",
            return_value=mock.Mock())
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write(self, seq, observed_at):
        watcher_mod.status_path(self.root).write_text(json.dumps({
            "schema": watcher_mod.SCHEMA_VERSION, "seq": seq,
            "observed_at": observed_at, "rssi": -55,
        }), encoding="utf-8")

    def _controller(self, *, running):
        from types import SimpleNamespace
        fake = SimpleNamespace(
            _advertisement_watcher_enabled=True,
            _config_root=self.root,
            _last_advertisement_seq=0,
            _last_advertisement_observed_at=0.0,
            _last_advertisement_reaction_at=0.0,
            _auto_restart_attempts=5,
            _auto_restart_last_at=1.0,
            _auto_start_last_at=1.0,
            _bridge_stopped_by_user=True,
            _bridge_running=running,
            _bridge_connected=False,
            startBridge=mock.Mock(),
            restartBridge=mock.Mock(),
            _verify_advertisement_reconnect=mock.Mock(),
            _set_launch_status=mock.Mock(),
            _automatic_restart_allowed=mock.Mock(return_value=True),
            _log_pairing_repair=mock.Mock(),
        )
        return fake

    def test_burst_starts_a_stopped_service_and_clears_budgets(self):
        self._write(1, 999.5)
        fake = self._controller(running=False)
        self.method(fake, now=1000.0)
        fake.startBridge.assert_called_once_with()
        self.assertEqual(fake._auto_restart_attempts, 0)
        self.assertFalse(fake._bridge_stopped_by_user)

    def test_burst_wakes_a_running_receiver_and_schedules_verification(self):
        from PySide6.QtCore import QTimer
        self._write(1, 999.5)
        fake = self._controller(running=True)
        with mock.patch("motedeck.qt_settings_controller.bridge_launcher."
                        "reconnect_in_process_bridge_now", return_value=True) as wake, \
                mock.patch.object(QTimer, "singleShot") as timer:
            self.method(fake, now=1000.0)
        wake.assert_called_once_with()
        timer.assert_called_once()
        self.assertEqual(timer.call_args.args[0], 2500)

    def test_one_burst_only_reacts_once(self):
        self._write(1, 999.5)
        fake = self._controller(running=False)
        self.method(fake, now=1000.0)
        self._write(2, 999.9)  # 同一场广播的下一帧
        self.method(fake, now=1000.4)
        fake.startBridge.assert_called_once()

    def test_stale_status_does_not_start_the_service(self):
        self._write(1, 1.0)
        fake = self._controller(running=False)
        self.method(fake, now=1000.0)
        fake.startBridge.assert_not_called()


class ProcessManagerTests(unittest.TestCase):
    def test_command_shape(self):
        command = watcher_mod.build_watcher_command(Path("status.json"))
        self.assertEqual(command, [sys.executable, "-m", "motedeck",
                                   watcher_mod.FLAG, "status.json"])

    def test_start_is_idempotent_and_stop_confirms_exit(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        popen = mock.Mock(return_value=proc)
        watcher = watcher_mod.AdvertisementWatcher(
            Path("."), popen=popen, clock=lambda: 1000.0)
        self.assertTrue(watcher.start())
        self.assertTrue(watcher.start())
        popen.assert_called_once()
        with mock.patch.object(watcher_mod.windows_diagnostics,
                               "_terminate_and_confirm_exit", return_value=True) as terminate:
            self.assertTrue(watcher.stop())
        terminate.assert_called_once()
        self.assertFalse(watcher.running)

    def test_restart_is_throttled_after_a_crash(self):
        proc = mock.Mock()
        proc.poll.return_value = 1
        popen = mock.Mock(return_value=proc)
        watcher = watcher_mod.AdvertisementWatcher(
            Path("."), popen=popen, clock=lambda: 1000.0)
        self.assertTrue(watcher.start())
        self.assertFalse(watcher.start())  # 首次启动后仍在节流窗内
        popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
