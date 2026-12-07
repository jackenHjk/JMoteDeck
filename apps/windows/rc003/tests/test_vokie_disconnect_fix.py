"""Vokie 插件临时断开不再清空语音键（上游 0.3.7 修复）的回归测试。

主动断开仍会清键；只有读线程收尾误报的“临时断开”才会保留配置。
"""
import unittest
from unittest import mock

from motedeck import qt_settings_controller, vokie_bridge


class PluginDisconnectTests(unittest.TestCase):
    def test_temporary_disconnect_keeps_plugin_voice_keys(self):
        controller = mock.Mock()
        controller._VOICE_PAGE_INDEX = 4
        qt_settings_controller.SettingsController._on_vokie_plugin_disconnected(controller)
        controller._release_voice_plugin_keys.assert_not_called()
        status = controller._set_status_message.call_args.args[0]
        self.assertIn("已保留", status)

    def test_explicit_disconnect_still_clears_plugin_voice_keys(self):
        controller = mock.Mock()
        controller._VOICE_PAGE_INDEX = 4
        qt_settings_controller.SettingsController.disconnectVoicePlugin(controller)
        controller._release_voice_plugin_keys.assert_called_once_with()

    def test_stop_then_finish_does_not_report_disconnect(self):
        bridge = vokie_bridge.VokieBridge("unused-config-root")
        connection = mock.Mock()
        with bridge._lock:
            bridge._connection = connection
            bridge._state = vokie_bridge.STATE_CONNECTED
        reported = []
        bridge.pluginDisconnected.connect(lambda: reported.append(True))
        bridge._close_connection()
        bridge._finish_connection(connection, True, "closed")
        self.assertEqual(reported, [])

    def test_real_disconnect_is_reported(self):
        bridge = vokie_bridge.VokieBridge("unused-config-root")
        connection = mock.Mock()
        with bridge._lock:
            bridge._connection = connection
            bridge._state = vokie_bridge.STATE_CONNECTED
        reported = []
        bridge.pluginDisconnected.connect(lambda: reported.append(True))
        bridge._finish_connection(connection, True, "closed")
        self.assertEqual(reported, [True])
        self.assertIsNone(bridge._connection)
        self.assertEqual(bridge.state(), vokie_bridge.STATE_IDLE)


if __name__ == "__main__":
    unittest.main()
