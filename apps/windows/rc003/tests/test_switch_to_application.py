"""「切换到指定应用」的数据模型、窗口匹配与设置界面契约。

全部测试注入假的窗口枚举/激活函数，不启动真实程序、不改前台窗口。
"""

import unittest

from motedeck import key_mapping, settings_ui, switch_to_application_windows as switch_windows
from motedeck.switch_to_application_windows import ApplicationWindow


def _window(hwnd, pid, executable, class_name, title, *, area=100, style=0x00C00000):
    return ApplicationWindow(
        hwnd=hwnd,
        pid=pid,
        executable=executable,
        process=executable.rsplit("\\", 1)[-1],
        class_name=class_name,
        title=title,
        style=style,
        area=area,
        screen_area=1_000_000,
    )


class SwitchActionDataTests(unittest.TestCase):
    def test_round_trip_keeps_application_identity_and_slideshow_hint(self):
        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION,
            target="wpp.exe",
            label="WPS 演示",
            switch_hint=key_mapping.SWITCH_HINT_SLIDESHOW,
        )
        data = action.to_dict()
        self.assertEqual(
            data,
            {
                "kind": "switch_to_application",
                "keys": [],
                "target": "wpp.exe",
                "switch_hint": "slideshow",
                "label": "WPS 演示",
            },
        )
        self.assertEqual(key_mapping.ButtonAction.from_dict(data), action)

    def test_plain_switch_action_has_no_hint_or_label_field(self):
        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION, target="chrome.exe"
        )
        self.assertEqual(
            action.to_dict(),
            {"kind": "switch_to_application", "keys": [], "target": "chrome.exe"},
        )
        self.assertEqual(
            key_mapping.ButtonAction.from_dict(action.to_dict()), action
        )

    def test_unknown_hint_and_hint_on_other_actions_are_rejected(self):
        with self.assertRaises(ValueError):
            key_mapping.ButtonAction(
                key_mapping.ActionKind.SWITCH_TO_APPLICATION,
                target="wpp.exe",
                switch_hint="window-title",
            ).to_dict()
        with self.assertRaises(ValueError):
            key_mapping.ButtonAction.from_dict(
                {
                    "kind": "open_application",
                    "target": "chrome.exe",
                    "switch_hint": "slideshow",
                }
            )

    def test_composite_action_can_contain_switch_step(self):
        step = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION,
            target="POWERPNT.EXE",
            switch_hint=key_mapping.SWITCH_HINT_SLIDESHOW,
        )
        self.assertIn(step.kind, key_mapping.COMPOSITE_STEP_KINDS)
        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.COMPOSITE, steps=(step,)
        )
        self.assertEqual(key_mapping.ButtonAction.from_dict(action.to_dict()), action)


class WindowMatchingTests(unittest.TestCase):
    def setUp(self):
        self.word_one = _window(
            11, 101, r"C:\Office\WINWORD.EXE", "OpusApp", "季度报告.docx - Word",
            area=400,
        )
        self.word_two = _window(
            12, 102, r"C:\Office\WINWORD.EXE", "OpusApp", "会议纪要.docx - Word",
            area=900,
        )
        self.ppt_edit = _window(
            21, 201, r"C:\Office\POWERPNT.EXE", "PPTFrameClass",
            "slide show deck.pptx - PowerPoint", area=1200,
        )
        self.ppt_show = _window(
            22, 201, r"C:\Office\POWERPNT.EXE", "pwrap", "deck.pptx",
            area=800_000, style=0,
        )
        self.wps_show = _window(
            31, 301, r"C:\WPS\wpp.exe", "wpsslideshow", "演示文稿",
            area=800_000, style=0,
        )
        self.chrome = _window(
            41, 401, r"C:\Chrome\chrome.exe", "Chrome_WidgetWin_1",
            "PowerPoint 教程 - Chrome", area=1500,
        )
        self.windows = [
            self.word_one, self.word_two, self.ppt_edit,
            self.ppt_show, self.wps_show, self.chrome,
        ]

    def test_family_normalizes_office_documents_and_wps_components(self):
        self.assertEqual(
            switch_windows.application_family("WINWORD.EXE"),
            switch_windows.application_family(self.word_two.executable),
        )
        # WPS 文字和 WPS 演示是用户眼中不同的软件，不能互相命中。
        self.assertNotEqual(
            switch_windows.application_family("wps.exe"),
            switch_windows.application_family("wpp.exe"),
        )

    def test_select_window_prefers_a_matching_document_without_title_matching(self):
        selected = switch_windows.select_window(self.windows, "WINWORD.EXE")
        self.assertIs(selected, self.word_two)
        self.assertIsNone(
            switch_windows.select_window(self.windows, r"C:\Other\WINWORD.EXE")
        )

    def test_slideshow_hint_never_falls_back_to_editor_or_another_app(self):
        selected = switch_windows.select_window(
            self.windows,
            "POWERPNT.EXE",
            key_mapping.SWITCH_HINT_SLIDESHOW,
        )
        self.assertIs(selected, self.ppt_show)
        self.assertFalse(
            switch_windows.window_matches(
                self.ppt_edit,
                "POWERPNT.EXE",
                key_mapping.SWITCH_HINT_SLIDESHOW,
            )
        )
        self.assertIsNone(
            switch_windows.select_window(
                self.windows, "chrome.exe", key_mapping.SWITCH_HINT_SLIDESHOW
            )
        )

    def test_switch_action_reports_failure_when_target_is_not_running(self):
        activated = []

        def activate(hwnd):
            activated.append(hwnd)
            return True

        missing = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION, target="notepad.exe"
        )
        self.assertFalse(
            switch_windows.switch_to_application(
                missing, enumerator=lambda: self.windows, activate=activate
            )
        )
        self.assertEqual(activated, [])

    def test_slideshow_action_activates_the_show_window_only(self):
        activated = []

        def activate(hwnd):
            activated.append(hwnd)
            return True

        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION,
            target="POWERPNT.EXE",
            switch_hint=key_mapping.SWITCH_HINT_SLIDESHOW,
        )
        self.assertTrue(
            switch_windows.switch_to_application(
                action, enumerator=lambda: self.windows, activate=activate
            )
        )
        self.assertEqual(activated, [self.ppt_show.hwnd])

    def test_failed_activation_is_reported(self):
        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION, target="chrome.exe"
        )
        self.assertFalse(
            switch_windows.switch_to_application(
                action, enumerator=lambda: self.windows, activate=lambda hwnd: False
            )
        )

    def test_picker_groups_documents_and_keeps_slideshow_representative(self):
        rows = switch_windows.list_switch_targets(enumerator=lambda: self.windows)
        by_process = {row["process"].casefold(): row for row in rows}
        self.assertEqual(len(by_process["winword.exe"]["name"].split()), 2)
        self.assertEqual(
            by_process["powerpnt.exe"]["name"], "Microsoft PowerPoint"
        )
        self.assertTrue(by_process["powerpnt.exe"]["slideshow"])
        self.assertEqual(
            by_process["powerpnt.exe"]["hint"], key_mapping.SWITCH_HINT_SLIDESHOW
        )
        self.assertEqual(by_process["chrome.exe"]["hint"], "")
        self.assertNotIn("slide show deck.pptx", str(rows))


class SettingsUiTests(unittest.TestCase):
    def test_switch_action_is_in_system_group_and_round_trips_display(self):
        self.assertEqual(
            settings_ui.ACTION_OPTION_GROUP_BY_LABEL["切换到指定应用"],
            "系统与媒体",
        )
        text = settings_ui.switch_application_text(
            "wpp.exe", "WPS 演示", key_mapping.SWITCH_HINT_SLIDESHOW
        )
        self.assertEqual(text, "切换到指定应用：WPS 演示（放映中）")
        self.assertTrue(settings_ui.is_switch_application_text(text))
        self.assertTrue(settings_ui.is_switch_application_text("切换到指定应用"))
        action = settings_ui._display_to_action(text)
        self.assertEqual(action.kind, key_mapping.ActionKind.SWITCH_TO_APPLICATION)
        self.assertEqual(action.target, "wpp.exe")
        self.assertEqual(action.label, "WPS 演示")
        self.assertEqual(action.switch_hint, key_mapping.SWITCH_HINT_SLIDESHOW)
        self.assertEqual(settings_ui._action_to_display(action), text)

    def test_plain_action_display_and_controller_style_accessors(self):
        text = settings_ui.switch_application_text("chrome.exe", "Chrome")
        self.assertEqual(text, "切换到指定应用：Chrome")
        self.assertEqual(settings_ui.switch_application_target_for_text(text), "chrome.exe")
        self.assertEqual(settings_ui.switch_application_hint_for_text(text), "")
        self.assertFalse(settings_ui.is_switch_application_choice_text(text))
        self.assertTrue(
            settings_ui.is_switch_application_choice_text("切换到指定应用")
        )

    def test_composite_catalog_exposes_switch_application(self):
        entries = {
            kind: (label, param)
            for kind, label, param in settings_ui.composite_step_catalog()
        }
        self.assertEqual(
            entries["switch_to_application"],
            ("切换到指定应用", "switch_application"),
        )

    def test_composite_display_round_trip_keeps_switch_identity(self):
        step = key_mapping.ButtonAction(
            key_mapping.ActionKind.SWITCH_TO_APPLICATION,
            target="wpp.exe",
            label="WPS 演示",
            switch_hint=key_mapping.SWITCH_HINT_SLIDESHOW,
        )
        text = settings_ui.switch_application_text(
            "wpp.exe", "WPS 演示", key_mapping.SWITCH_HINT_SLIDESHOW
        )
        composite = key_mapping.ButtonAction(
            key_mapping.ActionKind.COMPOSITE, steps=(step,)
        )
        display = settings_ui._action_to_display(composite)
        self.assertIn(text, display)
        restored = settings_ui._display_to_action(display)
        self.assertEqual(restored, composite)

    def test_validation_requires_a_chosen_application(self):
        self.assertIn(
            "请先选择要切换到的应用程序",
            settings_ui.button_action_validation_message(
                "up", "single_click", "切换到指定应用"
            ),
        )
        text = settings_ui.switch_application_text("wpp.exe", "WPS 演示", "slideshow")
        self.assertEqual(
            settings_ui.button_action_validation_message("up", "single_click", text),
            "",
        )
        self.assertIn(
            "不是普通按键动作",
            settings_ui.button_action_validation_message(
                "up", "single_click", text, inject_mode=key_mapping.INJECT_MODE_WINUHID
            ),
        )


if __name__ == "__main__":
    unittest.main()
