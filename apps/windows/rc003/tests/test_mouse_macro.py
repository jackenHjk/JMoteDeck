import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from motedeck import key_mapping, mouse_macro, settings_ui


class MouseMacroModelTests(unittest.TestCase):
    def test_normalize_serializes_and_rejects_bad_steps(self):
        steps = [
            {"kind": "move", "x": 120, "y": 80, "duration_ms": 250},
            {"kind": "click", "button": "left"},
            {"kind": "delay", "duration_ms": 700},
            {"kind": "click", "button": "right"},
        ]
        normalized = mouse_macro.normalize_steps(steps)
        self.assertEqual(normalized[0], ("move", 120, 80, 250, ""))
        self.assertEqual(normalized[1], ("click", 0, 0, 0, "left"))
        self.assertEqual(normalized[3], ("click", 0, 0, 0, "right"))
        self.assertEqual(mouse_macro.serialize_steps(normalized), steps)
        # 副屏位于主屏左侧/上方时坐标是负数，必须原样保留。
        negative = mouse_macro.normalize_steps(
            [{"kind": "move", "x": -1920, "y": -120, "duration_ms": 16}]
        )
        self.assertEqual(negative[0], ("move", -1920, -120, 16, ""))
        with self.assertRaises(ValueError):
            mouse_macro.normalize_steps([{"kind": "move", "x": -65536, "y": 0}])
        with self.assertRaises(ValueError):
            mouse_macro.normalize_steps([{"kind": "click", "button": "middle"}])
        with self.assertRaises(ValueError):
            mouse_macro.normalize_steps([])

    def test_every_movement_sample_is_kept_without_compression(self):
        steps = [
            {"kind": "move", "x": 100, "y": 100, "duration_ms": 16},
            {"kind": "move", "x": 120, "y": 110, "duration_ms": 20},
            {"kind": "move", "x": 130, "y": 120, "duration_ms": 20},
            {"kind": "move", "x": 160, "y": 140, "duration_ms": 40},
            {"kind": "click", "button": "left"},
            {"kind": "delay", "duration_ms": 500},
            {"kind": "move", "x": 200, "y": 200, "duration_ms": 16},
            {"kind": "move", "x": 220, "y": 220, "duration_ms": 250},
            {"kind": "click", "button": "right"},
        ]
        normalized = mouse_macro.normalize_steps(steps)
        self.assertEqual(
            normalized,
            (
                ("move", 100, 100, 16, ""),
                ("move", 120, 110, 20, ""),
                ("move", 130, 120, 20, ""),
                ("move", 160, 140, 40, ""),
                ("click", 0, 0, 0, "left"),
                ("delay", 0, 0, 500, ""),
                ("move", 200, 200, 16, ""),
                ("move", 220, 220, 250, ""),
                ("click", 0, 0, 0, "right"),
            ),
        )
        self.assertEqual(mouse_macro.serialize_steps(normalized), steps)

    def test_button_action_round_trip(self):
        steps = [
            {"kind": "move", "x": 640, "y": 360, "duration_ms": 180},
            {"kind": "click", "button": "right"},
            {"kind": "delay", "duration_ms": 400},
        ]
        action = key_mapping.ButtonAction(
            key_mapping.ActionKind.MOUSE_MACRO,
            mouse_steps=mouse_macro.normalize_steps(steps),
        )
        data = action.to_dict()
        self.assertEqual(data["kind"], "mouse_macro")
        reparsed = key_mapping.ButtonAction.from_dict(data)
        self.assertEqual(reparsed.kind, key_mapping.ActionKind.MOUSE_MACRO)
        self.assertEqual(mouse_macro.serialize_steps(reparsed.mouse_steps), steps)

    def test_button_action_round_trip_with_secondary_screen_coordinates(self):
        steps = [
            {"kind": "move", "x": -1920, "y": 240, "duration_ms": 180},
            {"kind": "click", "button": "left"},
        ]
        action = mouse_macro.action_for_steps(steps, "副屏点击")
        data = action.to_dict()
        reparsed = key_mapping.ButtonAction.from_dict(data)
        self.assertEqual(
            mouse_macro.serialize_steps(reparsed.mouse_steps), steps
        )

    def test_registering_same_text_replaces_the_mouse_steps(self):
        first = mouse_macro.action_for_steps(
            [{"kind": "move", "x": 10, "y": 10, "duration_ms": 16}], "同名改步骤"
        )
        text = settings_ui.mouse_macro_action_text(first)
        settings_ui.register_mouse_macro_action(text, first)
        second = mouse_macro.action_for_steps(
            [{"kind": "move", "x": 900, "y": 500, "duration_ms": 16}], "同名改步骤"
        )
        settings_ui.register_mouse_macro_action(text, second)
        self.assertEqual(text, settings_ui.mouse_macro_action_text(first))
        self.assertEqual(
            mouse_macro.serialize_steps(
                settings_ui.mouse_macro_action_for_text(text).mouse_steps
            ),
            mouse_macro.serialize_steps(second.mouse_steps),
        )

    def test_non_macro_action_rejects_mouse_steps(self):
        data = {"kind": "escape", "keys": [], "mouse_steps": []}
        with self.assertRaises(ValueError):
            key_mapping.ButtonAction.from_dict(data)

    def test_non_macro_action_rejects_mouse_name(self):
        data = {"kind": "escape", "keys": [], "mouse_name": "签到点击"}
        with self.assertRaises(ValueError):
            key_mapping.ButtonAction.from_dict(data)

    def test_named_action_round_trip_and_name_validation(self):
        steps = [
            {"kind": "move", "x": 320, "y": 240, "duration_ms": 120},
            {"kind": "move", "x": 640, "y": 400, "duration_ms": 300},
            {"kind": "click", "button": "left"},
        ]
        action = mouse_macro.action_for_steps(steps, "签到点击")
        self.assertEqual(action.mouse_name, "签到点击")
        data = action.to_dict()
        self.assertEqual(data["mouse_name"], "签到点击")
        reparsed = key_mapping.ButtonAction.from_dict(data)
        self.assertEqual(reparsed.mouse_name, "签到点击")

        text = settings_ui.mouse_macro_action_text(action)
        self.assertEqual(text, "录制鼠标路径：签到点击")
        self.assertEqual(settings_ui.mouse_macro_name_for_text(text), "签到点击")
        self.assertEqual(settings_ui.mouse_macro_card_display_text(text), "签到点击")
        self.assertEqual(
            settings_ui.mouse_macro_card_display_text(
                "录制鼠标路径：移动 2 · 点击 1"
            ),
            "移动 2 · 点击 1",
        )
        settings_ui.register_mouse_macro_action(text, action)
        parsed = settings_ui._display_to_action(text)
        self.assertEqual(parsed.mouse_name, "签到点击")
        self.assertEqual(mouse_macro.serialize_steps(parsed.mouse_steps),
                         mouse_macro.serialize_steps(action.mouse_steps))

        with self.assertRaises(ValueError):
            mouse_macro.action_for_steps(steps, "")
        with self.assertRaises(ValueError):
            mouse_macro.action_for_steps(steps, "名称" * 7)
        # 旧摘要文本不应被误认成用户设置的操作名称。
        self.assertEqual(settings_ui.mouse_macro_name_for_text(
            "录制鼠标路径：移动 2 · 点击 1"), "")


class MouseMacroReplayTests(unittest.TestCase):
    def test_replay_runs_steps_in_order_with_injected_io(self):
        moves, clicks, waits = [], [], []

        def move(x, y):
            moves.append((x, y))

        def click(button):
            clicks.append(button)

        def wait(seconds):
            waits.append(seconds)

        steps = [
            {"kind": "move", "x": 200, "y": 100, "duration_ms": 32},
            {"kind": "click", "button": "left"},
            {"kind": "delay", "duration_ms": 500},
            {"kind": "click", "button": "right"},
        ]
        mouse_macro.replay_steps(
            mouse_macro.normalize_steps(steps),
            move_to=move,
            click=click,
            sleep=wait,
        )
        self.assertEqual(clicks, ["left", "right"])
        self.assertIn((200, 100), moves)
        self.assertIn(0.5, waits)

    def test_replay_reaches_negative_secondary_screen_coordinates(self):
        moves = []
        mouse_macro.replay_steps(
            mouse_macro.normalize_steps(
                [{"kind": "move", "x": -1800, "y": -160, "duration_ms": 32}]
            ),
            move_to=lambda x, y: moves.append((x, y)),
            click=lambda button: None,
            sleep=lambda seconds: None,
        )
        self.assertIn((-1800, -160), moves)


class MouseMacroRecorderTests(unittest.TestCase):
    def test_recorder_keeps_initial_position_every_sample_and_left_click(self):
        clock = [0.0]

        def get_cursor_pos(ref):
            t = clock[0]
            if t < 0.02:
                x, y = 100, 100
            elif t < 0.04:
                x, y = 120, 110
            elif t < 0.08:
                x, y = 140, 120
            else:
                x, y = 160, 140
            point = ref._obj
            point.x = x
            point.y = y
            return 1

        def get_async_key_state(vk):
            if vk == mouse_macro.VK_RCONTROL:
                return 0x8000 if clock[0] >= 0.15 else 0
            if vk == 0x01:
                return 0x8000 if 0.13 <= clock[0] < 0.15 else 0
            return 0

        class FakeUser32:
            pass

        fake = FakeUser32()
        fake.GetCursorPos = get_cursor_pos
        fake.GetCursorPos.argtypes = None
        fake.GetCursorPos.restype = None
        fake.GetAsyncKeyState = get_async_key_state
        fake.GetAsyncKeyState.argtypes = None
        fake.GetAsyncKeyState.restype = None

        recorder = mouse_macro.MouseMacroRecorder()
        recorder._stop = mouse_macro.threading.Event()
        with (
            mock.patch.object(mouse_macro.ctypes, "WinDLL", return_value=fake),
            mock.patch.object(
                mouse_macro.time, "monotonic", side_effect=lambda: clock[0]
            ),
            mock.patch.object(
                mouse_macro.time,
                "sleep",
                side_effect=lambda _: clock.__setitem__(0, clock[0] + 0.02),
            ),
        ):
            recorder._run(0.02)

        self.assertEqual(
            recorder._steps,
            [
                ("move", 100, 100, 16, ""),
                ("move", 120, 110, 20, ""),
                ("move", 140, 120, 20, ""),
                ("move", 160, 140, 40, ""),
                ("click", 0, 0, 0, "left"),
            ],
        )

    def test_recorder_filters_jitter_and_long_stay_to_one_move(self):
        clock = [0.0]

        def get_cursor_pos(ref):
            t = clock[0]
            if t < 0.02:
                x, y = 100, 100
            elif t < 0.04:
                x, y = 101, 100
            elif t < 0.06:
                x, y = 100, 101
            elif t < 0.08:
                x, y = 102, 102
            else:
                # 仍是首点附近的手抖，随后长时间停在这里。
                x, y = 103, 103
            point = ref._obj
            point.x = x
            point.y = y
            return 1

        def get_async_key_state(vk):
            if vk == mouse_macro.VK_RCONTROL:
                return 0x8000 if clock[0] >= 1.20 else 0
            if vk == 0x01:
                return 0x8000 if 1.18 <= clock[0] < 1.20 else 0
            return 0

        class FakeUser32:
            pass

        fake = FakeUser32()
        fake.GetCursorPos = get_cursor_pos
        fake.GetCursorPos.argtypes = None
        fake.GetCursorPos.restype = None
        fake.GetAsyncKeyState = get_async_key_state
        fake.GetAsyncKeyState.argtypes = None
        fake.GetAsyncKeyState.restype = None

        recorder = mouse_macro.MouseMacroRecorder()
        recorder._stop = mouse_macro.threading.Event()
        with (
            mock.patch.object(mouse_macro.ctypes, "WinDLL", return_value=fake),
            mock.patch.object(
                mouse_macro.time, "monotonic", side_effect=lambda: clock[0]
            ),
            mock.patch.object(
                mouse_macro.time,
                "sleep",
                side_effect=lambda _: clock.__setitem__(0, clock[0] + 0.02),
            ),
        ):
            recorder._run(0.02)

        self.assertEqual(
            recorder._steps,
            [
                ("move", 100, 100, 16, ""),
                ("move", 103, 103, 80, ""),
                ("click", 0, 0, 0, "left"),
            ],
        )

    def test_recorder_keeps_secondary_screen_negative_coordinates(self):
        clock = [0.0]

        def get_cursor_pos(ref):
            t = clock[0]
            x, y = (-1920, 240) if t < 0.02 else (-1900, 240)
            point = ref._obj
            point.x = x
            point.y = y
            return 1

        def get_async_key_state(vk):
            if vk == mouse_macro.VK_RCONTROL:
                return 0x8000 if clock[0] >= 0.06 else 0
            return 0

        class FakeUser32:
            pass

        fake = FakeUser32()
        fake.GetCursorPos = get_cursor_pos
        fake.GetCursorPos.argtypes = None
        fake.GetCursorPos.restype = None
        fake.GetAsyncKeyState = get_async_key_state
        fake.GetAsyncKeyState.argtypes = None
        fake.GetAsyncKeyState.restype = None

        recorder = mouse_macro.MouseMacroRecorder()
        recorder._stop = mouse_macro.threading.Event()
        with (
            mock.patch.object(mouse_macro.ctypes, "WinDLL", return_value=fake),
            mock.patch.object(
                mouse_macro.time, "monotonic", side_effect=lambda: clock[0]
            ),
            mock.patch.object(
                mouse_macro.time,
                "sleep",
                side_effect=lambda _: clock.__setitem__(0, clock[0] + 0.02),
            ),
        ):
            recorder._run(0.02)

        self.assertEqual(
            recorder._steps,
            [
                ("move", -1920, 240, 16, ""),
                ("move", -1900, 240, 20, ""),
            ],
        )


class MouseMacroUiContractTests(unittest.TestCase):
    def test_display_text_round_trip(self):
        action = mouse_macro.action_for_steps(
            [
                {"kind": "move", "x": 10, "y": 20, "duration_ms": 100},
                {"kind": "click", "button": "left"},
                {"kind": "delay", "duration_ms": 300},
            ]
        )
        text = settings_ui.mouse_macro_action_text(action)
        settings_ui.register_mouse_macro_action(text, action)
        self.assertTrue(settings_ui.is_mouse_macro_action_text(text))
        parsed = settings_ui._display_to_action(text)
        self.assertEqual(parsed.kind, key_mapping.ActionKind.MOUSE_MACRO)
        self.assertEqual(parsed.mouse_steps, action.mouse_steps)

    def test_dialog_source_contract(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "MouseMacroDialog.qml"
        self.assertTrue(qml.is_file())
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "objectName: \"mouseMacroDialog\"",
            "dim: false",
            "property string mode: \"idle\"",
            "Qt.WindowStaysOnTopHint",
            "mouseMacroOverlayStopButton",
            "selectedIndex",
            "property int selectionAnchor: -1",
            "function selectRow(index, shiftHeld)",
            "mouse.modifiers & Qt.ShiftModifier",
            "property bool rowSelected: root.isSelected(rowIndex)",
            "function removeSelectedRange()",
            "objectName: \"mouseMacroDeleteSelectedButton\"",
            "enabled: root.selectionCount > 0",
            "minValue: -65535",
            "mouseMacroNameField",
            "objectName: \"mouseMacroSavedCombo\"",
            "SettingsController.savedMouseMacroActions",
            "maximumLength: 12",
            "qsTr(\"X：\")",
            "qsTr(\"Y：\")",
            "startMouseMacroRecording",
            "stopMouseMacroRecording",
            "mouseMacroTextFromJson",
            "duration_ms",
            "button === \"right\"",
            "standardButtons: root.mode === \"editing\"",
            "Dialog.NoButton",
            "objectName: \"mouseMacroIdleHint\"",
            "按右 Ctrl",
            "ListModel { id: stepModel }",
            "ListView {",
            "id: stepList",
            "function preserveScroll",
            "stepList.positionViewAtIndex(focusIndex, ListView.Contain)",
            "function undoDelete",
            "mouseMacroUndoDeleteButton",
            "qsTr(\"撤销删除\")",
            "move: Transition",
            "remove: Transition",
            "posX: Number(item.x || 0)",
            "posY: Number(item.y || 0)",
        ):
            self.assertIn(needle, text)

    def test_dialog_source_supports_large_editor_and_batch_delete(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "MouseMacroDialog.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "readonly property real editorPreferredWidth: 1120",
            "readonly property real recorderPreferredWidth: 840",
            "preferredWidth: root.mode === \"editing\"",
            "readonly property alias hostWindow: editorWindow",
            "readonly property alias overlayWindow: recordingOverlay",
            'objectName: "mouseMacroEditorWindow"',
            "parent: editorWindow.contentItem",
            "dragWindow: editorWindow",
            'dragHandleObjectName: "mouseMacroHeaderDragArea"',
            "startSystemMove()",
            "readonly property int safeMargin: 28",
            "readonly property int screenAvailableWidth: Screen.desktopAvailableWidth",
            "function boundsForHost()",
            "function clampPosition(value, lower, upper)",
            "root.mainWindow.screen",
            "root.mainWindow.x + (root.mainWindow.width - width) / 2",
            "function centerOnScreen()",
            "function boundsForOverlay()",
            "root.mainWindow.y + 48",
            "transientParent: null",
            'objectName: "mouseMacroOverlayDragArea"',
            "height: Math.min(preferredHeight, Math.max(280, parent.height - 32))",
            "function hideHostForRecording()",
            "function showHostAfterRecording()",
            "Layout.minimumHeight: 160",
            "spacing: 3",
            "cacheBuffer: 160",
            "height: 34",
            "function replaceModelFrom(items)",
            "function suspendListTransitions()",
            "function restoreListTransitions(saved)",
            "stepModel.remove(start, ordered.length)",
        ):
            self.assertIn(needle, text)
        # 批量删除/撤销都走一次性模型更新，不再逐行 remove/insert。
        self.assertGreaterEqual(text.count("}, true"), 2)
        self.assertNotIn("stepModel.remove(ordered[i])", text)
        self.assertNotIn("stepModel.insert(at, modelRoles(entry.item))", text)

    def test_recorder_source_filters_jitter_and_supports_virtual_screen(self):
        source = (
            Path(__file__).parents[1]
            / "src"
            / "motedeck"
            / "mouse_macro.py"
        ).read_text(encoding="utf-8")
        model_source = (
            Path(__file__).parents[1]
            / "src"
            / "motedeck"
            / "key_mapping.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("def compact_move_runs", source)
        self.assertIn("开始录制时的鼠标位置本身就是轨迹的第一点", source)
        self.assertIn("MOUSE_JITTER_THRESHOLD_PX = 3", source)
        self.assertIn("MIN_COORDINATE = -65535", source)
        self.assertIn("只过滤采样噪声；超过阈值的真实移动仍逐点保留", source)
        self.assertIn("return normalize_steps(steps)", source)
        self.assertIn("MAX_MOUSE_MACRO_STEPS = 4096", source)
        self.assertIn("MAX_MOUSE_MACRO_STEPS = 4096", model_source)
        self.assertIn("MIN_MOUSE_MACRO_COORDINATE = -65535", model_source)

    def test_buttons_page_has_edit_entry(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "ButtonsPage.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "actionEditorEditMouseMacroButton",
            "mouseMacroNameForText(binding)",
            "mouseMacroDialog.openFor(actionEditor.activeText())",
        ):
            self.assertIn(needle, text)

    def test_buttons_page_has_composite_edit_entry(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "ButtonsPage.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "actionEditorEditCompositeButton",
            "text: qsTr(\"编辑组合\")",
            "SettingsController.isCompositeText(\n                        actionEditor.activeText())",
            "compositeActionDialog.targetRow = actionEditor.rowIndex",
            "compositeActionDialog.targetTrigger = actionEditor.activeTrigger",
            "compositeActionDialog.openFor(actionEditor.activeText())",
        ):
            self.assertIn(needle, text)

    def test_settings_dialog_supports_draggable_host_window(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "SettingsDialog.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "property var dragWindow: null",
            'property string dragHandleObjectName: ""',
            "id: headerDragArea",
            "root.dragWindow.startSystemMove()",
            "readonly property alias dragHandle: headerDragArea",
        ):
            self.assertIn(needle, text)

    def test_same_name_edit_marks_page_dirty_and_forces_model_refresh(self):
        qml = (
            Path(__file__).parents[1]
            / "src" / "motedeck" / "qml" / "ButtonsPage.qml"
        ).read_text(encoding="utf-8")
        for needle in (
            "property bool mouseMacroPayloadDirty: false",
            "|| mouseMacroPayloadDirty",
            "function noteMouseMacroEdited(targetRow, trigger, chord)",
            "actionEditor.noteMouseMacroEdited(targetRow, targetTrigger, text)",
            "mouseMacroPayloadDirty: mouseMacroPayloadDirty",
        ):
            self.assertIn(needle, qml)

        model_source = (
            Path(__file__).parents[1]
            / "src" / "motedeck" / "qt_settings_mapping_model.py"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "同名重录/改步骤必须强制刷新", model_source
        )

    def test_main_card_shows_recorded_macro_name(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "MappingCard.qml"
        text = qml.read_text(encoding="utf-8")
        self.assertIn("SettingsController.isMouseMacroText(text)", text)
        self.assertIn("SettingsController.mouseMacroCardText(text)", text)
        self.assertIn("SettingsController.isCompositeText(text)", text)
        self.assertIn("SettingsController.compositeCardText(text)", text)
        self.assertIn("property var openEditorForGesture", text)

    def test_composite_dialog_supports_mouse_macro(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "CompositeActionDialog.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "signal mouseMacroConfigRequested()",
            "mouseMacroTextFromActionJson",
            "compositeMouseMacroButton",
            "requestMouseMacroConfig(stepRow.index)",
            "item.mouse_steps = rawSteps",
            'step.kind === "mouse_macro"',
        ):
            self.assertIn(needle, text)

    def test_composite_dialog_supports_note(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "CompositeActionDialog.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            "property string actionName: \"\"",
            "property bool nameEdited: false",
            "objectName: \"compositeNameField\"",
            "objectName: \"compositeSavedActionCombo\"",
            "objectName: \"compositeSavedLabel\"",
            "onRejected: root.reject()",
            "anchors.leftMargin: root.leftPadding",
            "footer: Item {",
            "DialogButtonBox {",
            "SettingsController.savedCompositeActions",
            "SettingsController.compositeNameForText",
            "JSON.stringify(payload), name)",
        ):
            self.assertIn(needle, text)

    def test_dialogs_distinguish_new_entry_from_saved_entry(self):
        qml_dir = Path(__file__).parents[1] / "src" / "motedeck" / "qml"
        mouse = (qml_dir / "MouseMacroDialog.qml").read_text(encoding="utf-8")
        composite = (qml_dir / "CompositeActionDialog.qml").read_text(encoding="utf-8")
        buttons = (qml_dir / "ButtonsPage.qml").read_text(encoding="utf-8")
        main = (qml_dir / "main.qml").read_text(encoding="utf-8")
        for needle in (
            "property var mainWindow: null",
            "root.mainWindow.screen",
            "root.mainWindow.x + (root.mainWindow.width - width) / 2",
            "root.mainWindow.y + 48",
            'text: qsTr("选择已保存的方案")',
            "root.loadedFromSaved && !root.editingStarted",
            '? qsTr("路径名称（可修改）") : qsTr("新路径名称")',
        ):
            self.assertIn(needle, mouse)
        for needle in (
            "property bool loadedFromSaved: false",
            "property bool editingStarted: false",
            'qsTr("选择已保存的动作")',
            "visible: root.loadedFromSaved && !root.editingStarted",
            'text: qsTr("名称 / 备注")',
            "必填，最多 12 个字符；新建动作在这里命名",
        ):
            self.assertIn(needle, composite)
        for needle in (
            "property var mainWindow: null",
            "mainWindow: root.mainWindow",
        ):
            self.assertIn(needle, buttons)
        self.assertIn("mainWindow: window", main)

    def test_buttons_page_links_mouse_macro_dialog_to_composite(self):
        qml = Path(__file__).parents[1] / "src" / "motedeck" / "qml" / "ButtonsPage.qml"
        text = qml.read_text(encoding="utf-8")
        for needle in (
            'property string mouseDialogSource: "mapping"',
            "onMouseMacroConfigRequested:",
            "compositeActionDialog.setMouseMacroConfig(text)",
            "SettingsController.syncCompositeMouseMacroRename(",
            "actionEditor.openMappingEditor(",
        ):
            self.assertIn(needle, text)

    def test_composite_replays_mouse_macro_before_next_step(self):
        from motedeck import app as app_module

        app_obj = object.__new__(app_module.RC003App)
        app_obj._button_action_lock = mouse_macro.threading.RLock()
        app_obj._logger = mock.Mock()
        order = []

        def apply(step):
            order.append(("apply", step.kind.value))

        app_obj._apply_button_action_locked = apply

        class ImmediateThread:
            def __init__(self, target, **kwargs):
                self._target = target

            def start(self):
                self._target()

        macro = mouse_macro.action_for_steps(
            [
                {"kind": "move", "x": 100, "y": 100, "duration_ms": 20},
                {"kind": "click", "button": "left"},
            ],
            "签到点击",
        )
        composite = key_mapping.ButtonAction(
            key_mapping.ActionKind.COMPOSITE,
            steps=(macro, key_mapping.ButtonAction(key_mapping.ActionKind.RETURN)),
        )
        with (
            mock.patch.object(
                app_module.mouse_macro,
                "replay_steps",
                side_effect=lambda steps: order.append(("replay", len(steps))),
            ),
            mock.patch.object(app_module.threading, "Thread", ImmediateThread),
            mock.patch.object(app_module.time, "sleep", side_effect=lambda _: None),
        ):
            app_obj._start_composite_action(composite)
        self.assertEqual(order, [("replay", 2), ("apply", "return")])

    def test_controller_slots_exist(self):
        source = (
            Path(__file__).parents[1]
            / "src"
            / "motedeck"
            / "qt_settings_controller.py"
        ).read_text(encoding="utf-8")
        for slot in (
            "def isMouseMacroText",
            "def mouseMacroStepsJson",
            "def mouseMacroNameForText",
            "def mouseMacroCardText",
            "def mouseMacroTextFromJson",
            "def mouseMacroTextFromActionJson",
            "def startMouseMacroRecording",
            "def stopMouseMacroRecording",
            "def mouseMacroRecordingActive",
        ):
            self.assertIn(slot, source)


if __name__ == "__main__":
    unittest.main()
