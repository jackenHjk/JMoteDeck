"""Regression tests for "重启服务失败" caused by a stale runtime-status file.

``BridgeExitResult.cleanup_failed`` means the old bridge process really did
exit but its published status could not be removed. The restart path must not
treat that as a fatal stop failure: ``_start_bridge_process`` already clears a
stopped bridge's stale status, and a genuinely live second instance is caught
by the single-instance guard.
"""

import unittest
from unittest import mock

from motedeck import bridge_control_windows, qt_settings_app


class BridgeRestartCleanupTests(unittest.TestCase):
    from tests.test_qt_settings_app import SettingsControllerTests as _Fixture
    setUp = _Fixture.setUp
    tearDown = _Fixture.tearDown
    _make_controller = _Fixture._make_controller

    def _ready_to_restart(self, *, recovering=True):
        controller, _ = self._make_controller()
        controller._set_bridge_running(True)
        controller._bridge_recovery_running = recovering
        return controller

    @staticmethod
    def _immediate_single_shot():
        from PySide6.QtCore import QTimer
        return mock.patch.object(
            QTimer, "singleShot",
            side_effect=lambda _delay, callback: callback(),
        )

    def test_stop_failure_still_fails_the_restart(self):
        controller = self._ready_to_restart()
        controller._on_bridge_restart_stop_ready(
            (False, "遥控器服务没有在限定时间内停止。", False))
        self.assertEqual(controller.bridgeLaunchPhase, "failed")
        self.assertTrue(controller.bridgeRestartRecommended)
        self.assertFalse(controller._bridge_recovery_running)

    def test_legacy_two_item_payload_keeps_the_old_behaviour(self):
        controller = self._ready_to_restart()
        controller._on_bridge_restart_stop_ready((False, "旧版本结果"))
        self.assertEqual(controller.bridgeLaunchPhase, "failed")

    def test_cleanup_failure_continues_into_the_launch(self):
        controller = self._ready_to_restart()
        started = []
        controller._start_bridge_process = lambda: started.append(True)
        with self._immediate_single_shot():
            controller._on_bridge_restart_stop_ready(
                (False, "遥控器服务已停止，但检测到另一份运行状态。", True))
        self.assertEqual(started, [True])
        self.assertEqual(controller.bridgeLaunchPhase, "starting")
        self.assertFalse(controller.bridgeRunning)
        self.assertIn("清理残留状态", controller.launchStatusText)
        self.assertFalse(controller.bridgeRestartRecommended)

    def test_normal_stop_keeps_the_original_message(self):
        controller = self._ready_to_restart()
        started = []
        controller._start_bridge_process = lambda: started.append(True)
        with self._immediate_single_shot():
            controller._on_bridge_restart_stop_ready((True, "", False))
        self.assertEqual(started, [True])
        self.assertEqual(controller.launchStatusText,
                         "旧服务已退出；正在启动当前版本…")

    def test_stop_worker_forwards_the_cleanup_flag(self):
        controller = self._ready_to_restart(recovering=False)
        emitted = []
        controller._emit_background_result = (
            lambda signal, payload: emitted.append(payload))
        result = bridge_control_windows.BridgeExitResult(
            requested=True, stopped=False,
            error="遥控器服务已停止，但检测到另一份运行状态。",
            cleanup_failed=True,
        )
        with mock.patch.object(
            bridge_control_windows, "request_bridge_exit", return_value=result
        ):
            controller._begin_bridge_restart(automatic=True)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], False)
        self.assertTrue(emitted[0][2])


if __name__ == "__main__":
    unittest.main()
