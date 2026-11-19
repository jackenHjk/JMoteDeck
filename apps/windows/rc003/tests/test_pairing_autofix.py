"""Contract tests for the Chromecast link-flapping repair policy.

The Qt controller only executes what these pure decisions allow: the *only*
automatic trigger is a previously paired remote flipping between "已连接" and
"已配对" repeatedly inside a short window.
"""

import json
import tempfile
import unittest
from pathlib import Path

from motedeck import pairing_autofix

KEY = "a" * 64
OTHER = "b" * 64


class StateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_state_starts_empty(self):
        self.assertEqual(pairing_autofix.load_state(self.root),
                         pairing_autofix.empty_state())

    def test_state_round_trip_includes_flap_history(self):
        state = pairing_autofix.empty_state()
        pairing_autofix.mark_previously_connected(state, KEY)
        for index, value in enumerate((True, False, True, False, True)):
            pairing_autofix.observe_connection(state, KEY, value, now=100.0 + index)
        self.assertEqual(len(state["devices"][KEY]["transitions"]), 4)
        self.assertTrue(pairing_autofix.save_state(self.root, state))
        self.assertEqual(pairing_autofix.load_state(self.root), state)
        self.assertTrue(
            pairing_autofix.flapping_detected(state, KEY, now=105.0))

    def test_damaged_or_old_schema_state_is_ignored(self):
        path = pairing_autofix.state_path(self.root)
        for payload in (
            "not json",
            json.dumps({"schema": 1, "devices": {}}),
            json.dumps({"schema": pairing_autofix.SCHEMA_VERSION,
                        "devices": {"bad-key": {}}}),
            json.dumps({"schema": pairing_autofix.SCHEMA_VERSION,
                        "devices": []}),
        ):
            path.write_text(payload, encoding="utf-8")
            self.assertEqual(pairing_autofix.load_state(self.root),
                             pairing_autofix.empty_state())

    def test_oversized_state_is_ignored(self):
        pairing_autofix.state_path(self.root).write_text(
            "x" * (pairing_autofix._MAX_STATE_BYTES + 1), encoding="utf-8")
        self.assertEqual(pairing_autofix.load_state(self.root),
                         pairing_autofix.empty_state())


class FlapTests(unittest.TestCase):
    def _state(self):
        state = pairing_autofix.empty_state()
        pairing_autofix.mark_previously_connected(state, KEY)
        return state

    def test_single_reconnect_is_not_flapping(self):
        state = self._state()
        results = [
            pairing_autofix.observe_connection(state, KEY, value, now=100.0 + i)
            for i, value in enumerate((True, False, True))
        ]
        self.assertFalse(any(flapping for _, flapping in results))
        self.assertFalse(pairing_autofix.flapping_detected(state, KEY, now=110.0))

    def test_repeated_switches_are_flapping(self):
        state = self._state()
        results = [
            pairing_autofix.observe_connection(state, KEY, value, now=100.0 + i)
            for i, value in enumerate((True, False, True, False, True))
        ]
        self.assertEqual([flapping for _, flapping in results],
                         [False, False, False, False, True])
        self.assertTrue(pairing_autofix.flapping_detected(state, KEY, now=110.0))

    def test_disconnected_alone_never_flaps(self):
        state = self._state()
        for i in range(6):
            _, flapping = pairing_autofix.observe_connection(
                state, KEY, False, now=100.0 + i)
            self.assertFalse(flapping)

    def test_unknown_state_cannot_fake_a_flip(self):
        state = self._state()
        for i, value in enumerate((True, None, False, None, True)):
            _, flapping = pairing_autofix.observe_connection(
                state, KEY, value, now=100.0 + i)
            self.assertFalse(flapping)
        self.assertEqual(len(state["devices"][KEY]["transitions"]), 2)

    def test_old_transitions_expire_out_of_the_window(self):
        state = self._state()
        for i, value in enumerate((True, False, True, False)):
            pairing_autofix.observe_connection(state, KEY, value, now=10.0 + i)
        self.assertEqual(len(state["devices"][KEY]["transitions"]), 3)
        late = 10.0 + pairing_autofix.FLAP_WINDOW_SECONDS + 5
        _, flapping = pairing_autofix.observe_connection(
            state, KEY, True, now=late)
        self.assertFalse(flapping)
        self.assertEqual(len(state["devices"][KEY]["transitions"]), 1)

    def test_flapping_detected_uses_the_short_window(self):
        state = self._state()
        for i, value in enumerate((True, False, True, False, True)):
            pairing_autofix.observe_connection(state, KEY, value, now=1.0 + i)
        self.assertTrue(pairing_autofix.flapping_detected(state, KEY, now=10.0))
        self.assertFalse(pairing_autofix.flapping_detected(
            state, KEY, now=10.0 + pairing_autofix.FLAP_WINDOW_SECONDS))

    def test_repair_rebaselines_and_clears_flap_history(self):
        state = self._state()
        for i, value in enumerate((True, False, True, False, True)):
            pairing_autofix.observe_connection(state, KEY, value, now=100.0 + i)
        pairing_autofix.record_repair(state, KEY, ok=True, now=110.0)
        self.assertFalse(pairing_autofix.flapping_detected(state, KEY, now=110.0))
        _, flapping = pairing_autofix.observe_connection(
            state, KEY, True, now=111.0)
        self.assertFalse(flapping, "the repair's own reconnect is not a trigger")
        for i, value in enumerate((False, True, False, True)):
            _, flapping = pairing_autofix.observe_connection(
                state, KEY, value, now=120.0 + i)
        self.assertTrue(flapping)

    def test_state_is_keyed_per_remote(self):
        state = self._state()
        for i, value in enumerate((True, False, True, False)):
            pairing_autofix.observe_connection(state, KEY, value, now=1.0 + i)
        self.assertFalse(pairing_autofix.flapping_detected(state, OTHER, now=10.0))
        self.assertEqual(len(state["devices"][KEY]["transitions"]), 3)

    def test_transition_history_is_capped(self):
        state = self._state()
        for i in range(200):
            pairing_autofix.observe_connection(
                state, KEY, bool(i % 2), now=100.0 + i,
                min_transitions=10 ** 9)
        self.assertLessEqual(
            len(state["devices"][KEY]["transitions"]),
            pairing_autofix._MAX_TRANSITION_SAMPLES)


class RepairGateTests(unittest.TestCase):
    def setUp(self):
        self.state = pairing_autofix.empty_state()
        pairing_autofix.mark_previously_connected(self.state, KEY)
        for i, value in enumerate((True, False, True, False, True)):
            pairing_autofix.observe_connection(
                self.state, KEY, value, now=20.0 + i)

    def test_allowed_after_flapping_and_no_previous_repair(self):
        self.assertEqual(
            pairing_autofix.repair_gate(self.state, KEY, now=1000.0), "")

    def test_paired_not_connected_still_allowed(self):
        # Flapping may end on the "已配对" side; that is the broken state.
        pairing_autofix.observe_connection(self.state, KEY, False, now=30.0)
        self.assertEqual(
            pairing_autofix.repair_gate(self.state, KEY, now=1000.0), "")

    def test_never_paired_remote_is_blocked(self):
        self.assertEqual(
            pairing_autofix.repair_gate(
                pairing_autofix.empty_state(), KEY, now=1000.0),
            "never_connected")

    def test_cooldown_blocks_a_second_repair(self):
        pairing_autofix.record_repair(self.state, KEY, ok=True, now=100.0)
        self.assertEqual(
            pairing_autofix.repair_gate(self.state, KEY, now=200.0), "cooldown")
        self.assertEqual(
            pairing_autofix.repair_gate(
                self.state, KEY,
                now=100.0 + pairing_autofix.REPAIR_COOLDOWN_SECONDS + 1),
            "")

    def test_repeated_failures_slow_retries_without_locking_them_out(self):
        self.assertGreaterEqual(
            pairing_autofix.MAX_CONSECUTIVE_REPAIR_FAILURES, 8)
        for index in range(pairing_autofix.MAX_CONSECUTIVE_REPAIR_FAILURES):
            pairing_autofix.record_repair(
                self.state, KEY, ok=False, now=100.0 + index)
        self.assertTrue(pairing_autofix.repairs_exhausted(self.state, KEY))
        # A hard "too_many_failures" lock used to strand installations whose
        # earlier build burned all attempts. Failures now only back off.
        self.assertEqual(
            pairing_autofix.repair_gate(
                self.state, KEY,
                now=200.0 + pairing_autofix.REPAIR_COOLDOWN_SECONDS * 2),
            "cooldown")
        self.assertEqual(
            pairing_autofix.repair_gate(
                self.state, KEY,
                now=200.0 + pairing_autofix.REPAIR_BACKOFF_COOLDOWN_SECONDS + 1),
            "")

    def test_success_clears_accumulated_failures(self):
        for index in range(3):
            pairing_autofix.record_repair(
                self.state, KEY, ok=False, now=100.0 + index)
        pairing_autofix.record_repair(self.state, KEY, ok=True, now=200.0)
        self.assertEqual(self.state["devices"][KEY]["consecutive_failures"], 0)
        self.assertFalse(pairing_autofix.repairs_exhausted(self.state, KEY))

    def test_invalid_key_is_rejected_without_raising(self):
        state = pairing_autofix.empty_state()
        self.assertFalse(pairing_autofix.mark_previously_connected(state, "bad"))
        self.assertEqual(
            pairing_autofix.observe_connection(state, "bad", True), (False, False))
        self.assertIs(pairing_autofix.record_repair(state, "bad", ok=True), state)


class WiringContractTests(unittest.TestCase):
    """The QML timer must keep driving the controller's automatic loop."""

    ROOT = Path(__file__).resolve().parents[1] / "src" / "motedeck"

    def _read(self, relative):
        return (self.ROOT / relative).read_text(encoding="utf-8")

    def test_global_status_timer_calls_automatic_maintenance(self):
        main_qml = self._read("qml/main.qml")
        timer = main_qml.split('id: bridgeStatusRefreshTimer', 1)[1].split(
            'Timer {', 1)[0]
        self.assertIn("onTriggered: {", timer)
        self.assertIn("SettingsController.refreshBridgeState()", timer)
        self.assertIn("SettingsController.runAutomaticMaintenance(", timer)
        self.assertIn("devicePage.restartActionReady()", timer)
        # The restart-failed flag is deliberately NOT an automatic repair
        # trigger: only link flapping is. (The timer's interval expression
        # legitimately mentions bridgeLaunchPhase, so check onTriggered only.)
        triggered = timer.split("onTriggered: {", 1)[1]
        self.assertNotIn("bridgeLaunchPhase", triggered)
        self.assertNotIn(",", triggered.split("runAutomaticMaintenance(", 1)[1]
                         .split(")", 1)[0])

    def test_device_page_owns_the_single_restart_decision(self):
        page = self._read("qml/DevicePage.qml")
        self.assertIn("function restartActionReady()", page)
        self.assertIn("root.bridgeNeedsRestartAction()", page)
        self.assertIn("id: bridgeActionButton", page)

    def test_controller_exposes_a_qml_slot_and_the_state_is_packaged(self):
        # 0.2.7 split the monolithic controller out of qt_settings_app.py.
        controller = self._read("qt_settings_controller.py")
        self.assertIn("@Slot(bool)", controller)
        self.assertIn("def runAutomaticMaintenance(", controller)
        self.assertIn("pairing_autofix.load_state(self._config_root)", controller)
        spec = (self.ROOT.parents[1] / "build" / "MoteDeck.spec").read_text(
            encoding="utf-8")
        self.assertIn('"motedeck.pairing_autofix"', spec)
        self.assertIn('"motedeck.bluetooth_repair"', spec)
        self.assertIn('"winrt.windows.devices.bluetooth.advertisement"', spec)

    def test_bridge_publishes_the_link_state_used_by_flap_detection(self):
        runtime = self._read("app_runtime_status.py")
        self.assertIn("self._start_connection_monitor()", runtime)
        self.assertIn("self._stop_connection_monitor()", runtime)
        app_module = self._read("app.py")
        self.assertIn("self._connection_monitor = None", app_module)
        dialog = self._read("qml/RemoteDeviceDialog.qml")
        # The repair action lives on the Bluetooth service tile, not in the
        # device picker; the picker must stay a plain selection dialog.
        self.assertNotIn("repairRemoteButton", dialog)
        self.assertNotIn("repairPairConfirm", dialog)
        self.assertNotIn("SettingsController.repairRemotePairing(", dialog)

    def test_bluetooth_tile_is_driven_only_by_the_flap_policy(self):
        page = self._read("qml/DevicePage.qml")
        self.assertIn('objectName: "bluetoothRepairButton"', page)
        self.assertIn('qsTr("蓝牙服务")', page)
        self.assertIn('qsTr("修复连接")', page)
        self.assertIn('iconName: "bluetooth"', page)
        self.assertIn("SettingsController.bluetoothRepairNeeded", page)
        self.assertIn("SettingsController.bluetoothRepairBusy", page)
        self.assertIn("SettingsController.repairRemotePairing(", page)
        # The button is permanent, not gated on the flap policy showing up.
        self.assertNotIn(
            "visible: SettingsController.bluetoothRepairNeeded", page)
        # The online-update entry is gone from the device page.
        self.assertNotIn('qsTr("检查更新")', page)
        self.assertNotIn("SettingsController.checkForApplicationUpdate()", page)
        controller = self._read("qt_settings_controller.py")
        self.assertIn("def bluetoothRepairNeeded(", controller)
        self.assertIn("def bluetoothRepairBusy(", controller)
        self.assertIn("def bluetoothStateText(", controller)
        self.assertIn("repair_signal and not self._bluetooth_repair_needed", controller)
        self.assertIn("def _pairing_host_unconfirmed(", controller)
        self.assertIn("def _pairing_identity_mismatch(", controller)
        self.assertIn("identity_mismatch = self._pairing_identity_mismatch()", controller)
        self.assertIn('"input_identity_unconfirmed", "unsupported_layout"', controller)
        self.assertIn('raw.startswith("chromecast_")', controller)
        self.assertIn("if host_unconfirmed:", controller)
        self.assertIn("QTimer.singleShot(0, self.restartBridge)", controller)
        self.assertIn("STAGES_AFTER_UNPAIR", controller)
        self.assertIn("if ok or removed:", controller)
        self.assertIn("def _log_pairing_repair(", controller)
        repair = self._read("bluetooth_repair.py")
        self.assertIn("async def _find_paired_by_name(", repair)
        self.assertIn("async def _paired_devices(", repair)
        self.assertIn("ENUM_TIMEOUT_SECONDS", repair)
        self.assertIn("if info is not None:", repair)
        self.assertIn(
            "asyncio.wait_for(", self._read("ble_connection_monitor.py"))
        self.assertIn('"bluetooth":', self._read("qml/SvgIcon.qml"))
        self.assertNotIn(
            "startupUpdateTimer", self._read("qml/main.qml"))


if __name__ == "__main__":
    unittest.main()
