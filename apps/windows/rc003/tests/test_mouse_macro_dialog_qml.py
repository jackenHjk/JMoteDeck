"""Drive the mouse-path editor QML component without live device I/O."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1]

_PROBE = r'''
import json
import os
import time
from PySide6.QtCore import QMetaObject
from PySide6.QtQml import QQmlComponent
from PySide6.QtTest import QTest
from motedeck import qt_settings_app as m, mouse_macro

classes = m._load_qt_classes()
classes['QQuickStyle'].setStyle(os.environ.get('MOUSE_DIALOG_STYLE', 'Basic'))
app = classes['QGuiApplication'].instance() or classes['QGuiApplication']([])
model = classes['ButtonMappingModel']()
controller = classes['SettingsController'](
    model, background_task_runner=lambda target, name: target())
classes['qmlRegisterSingletonInstance'](
    classes['SettingsController'], 'MoteDeckSettings', 1, 0,
    'SettingsController', controller)

engine = classes['QQmlApplicationEngine']()
warnings = []
engine.warnings.connect(
    lambda messages: warnings.extend(str(message) for message in messages))
qml_dir = m._qml_directory()
token_component = QQmlComponent(
    engine, classes['QUrl'].fromLocalFile(str(qml_dir / 'Tokens.qml')))
tokens = token_component.create()
assert tokens is not None, token_component.errors()
component = QQmlComponent(
    engine,
    classes['QUrl'].fromLocalFile(str(qml_dir / 'MouseMacroDialog.qml')))
dialog = component.createWithInitialProperties({'tokens': tokens})
assert dialog is not None, component.errors()

QMetaObject.invokeMethod(dialog, 'open')
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)
assert dialog.property('visible'), 'dialog did not open'

engine.globalObject().setProperty('probeDialog', engine.newQObject(dialog))
setup = engine.evaluate("""(function() {
    const items = [];
    for (let i = 0; i < 40; i++) {
        items.push({kind: 'move', x: i, y: i, duration_ms: 16, button: ''});
    }
    probeDialog.steps = items;
    probeDialog.resetModel();
    probeDialog.mode = 'editing';
    return probeDialog.steps.length;
})()""")
assert not setup.isError(), setup.toString()
assert setup.toVariant() == 40
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)

editing_geometry = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const list = find(probeDialog.contentItem, 'mouseMacroStepList');
    const row = list && list.contentItem.children.length
        ? list.contentItem.children[0] : null;
    const saved = find(probeDialog.contentItem, 'mouseMacroSavedCombo');
    return {
        savedVisibleOnFreshEdit: !!(saved && saved.parent.visible),
        width: probeDialog.width,
        height: probeDialog.height,
        hostWidth: probeDialog.hostWindow.width,
        hostHeight: probeDialog.hostWindow.height,
        hostX: probeDialog.hostWindow.x,
        hostY: probeDialog.hostWindow.y,
        screenVirtualX: probeDialog.hostWindow.screenVirtualX,
        screenVirtualY: probeDialog.hostWindow.screenVirtualY,
        screenAvailableWidth: probeDialog.hostWindow.screenAvailableWidth,
        screenAvailableHeight: probeDialog.hostWindow.screenAvailableHeight,
        headerDrag: !!probeDialog.dragHandle
            && probeDialog.dragHandle.objectName === 'mouseMacroHeaderDragArea',
        headerDragWindow: probeDialog.dragWindow === probeDialog.hostWindow,
        overlayDrag: !!find(
            probeDialog.overlayWindow.contentItem, 'mouseMacroOverlayDragArea'),
        editorPreferredWidth: probeDialog.editorPreferredWidth,
        editorPreferredHeight: probeDialog.editorPreferredHeight,
        recorderPreferredWidth: probeDialog.recorderPreferredWidth,
        recorderPreferredHeight: probeDialog.recorderPreferredHeight,
        listSpacing: list ? list.spacing : null,
        cacheBuffer: list ? list.cacheBuffer : null,
        rowHeight: row ? row.height : null
    };
})()""")
assert not editing_geometry.isError(), editing_geometry.toString()

idle_geometry = engine.evaluate("""(function() {
    probeDialog.mode = 'idle';
    probeDialog.showHostAfterRecording();
    const host = probeDialog.hostWindow;
    return {
        width: probeDialog.width,
        height: probeDialog.height,
        idleHostWidth: host.width,
        idleHostHeight: host.height,
        hostVisible: host.visible
    };
})()""")
assert not idle_geometry.isError(), idle_geometry.toString()
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)

visual_separation = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const start = find(probeDialog.contentItem, 'mouseMacroStartButton');
    const saved = find(probeDialog.contentItem, 'mouseMacroSavedCombo');
    const createHeader = find(probeDialog.contentItem, 'mouseMacroCreateHeader');
    const savedHeader = find(probeDialog.contentItem, 'mouseMacroSavedHeader');
    const createCard = find(probeDialog.contentItem, 'mouseMacroCreateCard');
    const savedCard = find(probeDialog.contentItem, 'mouseMacroSavedCard');
    return {
        startText: start ? String(start.text || '') : '',
        startWidth: start ? start.width : 0,
        startHeight: start ? start.height : 0,
        createHeaderVisible: !!(createHeader && createHeader.visible),
        mouseSavedHeaderVisible: !!(savedHeader && savedHeader.visible),
        mouseSavedHeaderText: savedHeader ? String(savedHeader.text || '') : '',
        createHeaderX: createHeader
            ? createHeader.mapToItem(probeDialog.contentItem, 0, 0).x : 0,
        savedHeaderX: savedHeader
            ? savedHeader.mapToItem(probeDialog.contentItem, 0, 0).x : 0,
        savedHeight: saved ? saved.height : 0,
        savedFontPixelSize: saved ? saved.font.pixelSize : 0,
        createCardHeight: createCard ? createCard.height : 0,
        savedCardHeight: savedCard ? savedCard.height : 0
    };
})()""")
assert not visual_separation.isError(), visual_separation.toString()

host_visibility = engine.evaluate("""(function() {
    const host = probeDialog.hostWindow;
    probeDialog.hideHostForRecording();
    const hiddenOnStart = !host.visible;
    probeDialog.showHostAfterRecording();
    const shownOnFinish = host.visible;
    return { hiddenOnStart: hiddenOnStart, shownOnFinish: shownOnFinish };
})()""")
assert not host_visibility.isError(), host_visibility.toString()

loaded_saved_state = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const saved = find(probeDialog.contentItem, 'mouseMacroSavedCombo');
    probeDialog.mode = 'editing';
    probeDialog.loadedFromSaved = true;
    probeDialog.editingStarted = false;
    const before = saved ? saved.parent.visible : null;
    probeDialog.updateField(0, 'duration_ms', 1);
    const after = saved ? saved.parent.visible : null;
    return {
        savedVisibleWhenLoaded: !!before,
        savedVisibleAfterEdit: !!after,
        mouseEditStarted: !!probeDialog.editingStarted
    };
})()""")
assert not loaded_saved_state.isError(), loaded_saved_state.toString()

batch = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    probeDialog.resetSelection(5);
    probeDialog.selectRow(30, true);
    probeDialog.removeSelectedRange();
    const afterDelete = probeDialog.steps.map(item => item.x);
    const undoDepth = probeDialog.undoStack.length;
    probeDialog.undoDelete();
    const afterUndo = probeDialog.steps.map(item => item.x);
    return {
        afterDelete: afterDelete,
        afterDeleteCount: afterDelete.length,
        undoDepth: undoDepth,
        afterUndo: afterUndo,
        afterUndoCount: afterUndo.length,
        undoDepthAfterUndo: probeDialog.undoStack.length,
        transitionsRestored: (function() {
            const list = find(probeDialog.contentItem, 'mouseMacroStepList');
            return !!(list && list.add && list.remove && list.displaced
                && list.move && list.removeDisplaced);
        })()
    };
})()""")
assert not batch.isError(), batch.toString()

clear_setup = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const list = find(probeDialog.contentItem, 'mouseMacroStepList');
    if (list) list.positionViewAtEnd();
    const beforeY = list ? list.contentY : null;
    const all = [];
    for (let i = 0; i < probeDialog.steps.length; i++) all.push(i);
    probeDialog.removeSteps(all);
    return { beforeY: beforeY };
})()""")
assert not clear_setup.isError(), clear_setup.toString()
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)

clear_state = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const list = find(probeDialog.contentItem, 'mouseMacroStepList');
    const hint = find(probeDialog.contentItem, 'mouseMacroEmptyHint');
    return {
        cleared: probeDialog.steps.length,
        contentY: list ? list.contentY : null,
        listVisible: list ? list.visible : null,
        hintVisible: hint ? hint.visible : null,
        transitionsRestored: !!(list && list.add && list.remove && list.displaced
            && list.move && list.removeDisplaced)
    };
})()""")
assert not clear_state.isError(), clear_state.toString()

overlay_start = engine.evaluate("""(function() {
    probeDialog.startRecording();
    const overlay = probeDialog.overlayWindow;
    return {
        recordingDuringOverlay: !!probeDialog.recording,
        overlayErrorText: String(probeDialog.errorText || ''),
        hostVisibleDuringRecording: !!probeDialog.hostWindow.visible,
        overlayTransientParent: overlay.transientParent
            ? String(overlay.transientParent.objectName || 'window') : null
    };
})()""")
assert not overlay_start.isError(), overlay_start.toString()
# 无头测试环境里 GetCursorPos 可能失败，录制线程拿不到步骤；start() 已经
# 清空过步骤，这里再塞一个合成移动点，让“结束录制”走完整序列化路径。
mouse_macro.MouseMacroRecorder.shared()._append(
    (mouse_macro.MOUSE_MACRO_MOVE, 120, 90,
     mouse_macro.MIN_MOVE_DURATION_MS, ""), time.monotonic())
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)
overlay_visible = engine.evaluate("""(function() {
    const overlay = probeDialog.overlayWindow;
    return {
        overlayVisibleAfterEvents: !!overlay.visible,
        overlayX: overlay.x,
        overlayY: overlay.y,
        overlayEffectiveVisible: !!overlay.visible
            && !isNaN(overlay.x) && !isNaN(overlay.y)
    };
})()""")
assert not overlay_visible.isError(), overlay_visible.toString()
overlay_finish = engine.evaluate("""(function() {
    probeDialog.finishRecording();
    return { overlayVisibleAfterFinish: !!probeDialog.overlayWindow.visible };
})()""")
assert not overlay_finish.isError(), overlay_finish.toString()

host_component = QQmlComponent(engine)
host_component.setData(
    b"import QtQuick\nItem { width: 800; height: 600 }", classes['QUrl']())
composite_host = host_component.create()
assert composite_host is not None, host_component.errors()
composite_component = QQmlComponent(
    engine,
    classes['QUrl'].fromLocalFile(str(qml_dir / 'CompositeActionDialog.qml')))
composite_dialog = composite_component.createWithInitialProperties({
    'tokens': tokens, 'parent': composite_host})
assert composite_dialog is not None, composite_component.errors()
engine.globalObject().setProperty('probeComposite', engine.newQObject(composite_dialog))
QMetaObject.invokeMethod(composite_dialog, 'open')
for _ in range(12):
    app.processEvents()
    QTest.qWait(5)
named_text = controller.compositeActionTextFromJson(
    json.dumps([{"kind": "key_combo", "keys": ["return"]}], ensure_ascii=False),
    "签到流程")
assert named_text, 'composite action with note was not registered'
engine.globalObject().setProperty('compositeText', engine.toScriptValue(named_text))
composite_state = engine.evaluate("""(function() {
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        const kids = item.children || [];
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], name);
            if (found) return found;
        }
        return null;
    }
    const savedComboBefore = probeComposite.footer
        ? find(probeComposite.footer, 'compositeSavedActionCombo') : null;
    const footerPlaceholder = savedComboBefore && savedComboBefore.contentItem
        ? String(savedComboBefore.contentItem.text || '') : '';
    const footerLabel = probeComposite.footer
        ? find(probeComposite.footer, 'compositeSavedLabel') : null;
    const footerLabelText = footerLabel ? String(footerLabel.text || '') : '';
    probeComposite.openFor(compositeText);
    const field = find(probeComposite.contentItem, 'compositeNameField');
    const savedHeader = find(probeComposite.contentItem, 'compositeSavedHeader');
    const editorHeader = find(probeComposite.contentItem, 'compositeEditorHeader');
    const savedCombo = probeComposite.footer
        ? find(probeComposite.footer, 'compositeSavedActionCombo') : null;
    const catalog = probeComposite.catalog || [];
    return {
        actionName: String(probeComposite.actionName || ''),
        fieldVisible: !!(field && field.visible),
        fieldText: field ? String(field.text || '') : '',
        compositeEditStarted: !!probeComposite.editingStarted,
        focusInCatalog: catalog.some(row => row.kind === 'focus_input'),
        footerPlaceholder: footerPlaceholder,
        footerLabelText: footerLabelText,
        footerLabelX: footerLabel
            ? footerLabel.mapToItem(probeComposite.contentItem, 0, 0).x : -1,
        footerLabelWidth: footerLabel ? footerLabel.width : 0,
        footerComboFound: !!savedCombo,
        savedStatusText: savedHeader ? String(savedHeader.text || '') : '',
        stepsLoadedCount: probeComposite.steps.length,
        compositeSavedHeaderVisible: !!(savedHeader && savedHeader.visible),
        compositeEditorHeaderVisible: !!(editorHeader && editorHeader.visible),
        editorHeaderText: editorHeader ? String(editorHeader.text || '') : '',
        savedComboHeight: savedCombo ? savedCombo.height : 0
    };
})()""")
assert not composite_state.isError(), composite_state.toString()

def find_qobject(root, name):
    if root is None:
        return None
    try:
        if root.objectName() == name:
            return root
        for child in root.children():
            found = find_qobject(child, name)
            if found is not None:
                return found
    except RuntimeError:
        pass
    return None

composite_obj = engine.globalObject().property('probeComposite').toQObject()
footer_buttons = find_qobject(
    composite_obj.property('footer'), 'compositeFooterButtons')
cancel_before = bool(composite_obj.property('visible'))
if footer_buttons is not None:
    footer_buttons.rejected.emit()
cancel_state = {
    'cancelButtonBoxFound': footer_buttons is not None,
    'compositeVisibleBeforeCancel': cancel_before,
    'compositeVisibleAfterCancel': bool(composite_obj.property('visible')),
}

anchor_state = engine.evaluate("""(function() {
    const host = probeDialog.hostWindow;
    const screen = host.screen;
    const fake = {
        x: screen.virtualX + 120,
        y: screen.virtualY + 90,
        width: 820,
        height: 560,
        screen: screen
    };
    probeDialog.mainWindow = fake;
    host.centerOnScreen();
    const safeMargin = 28;
    const targetX = fake.x + (fake.width - host.width) / 2;
    const targetY = fake.y + (fake.height - host.height) / 2;
    return {
        hostX: host.x,
        hostY: host.y,
        expectedX: Math.round(Math.min(Math.max(
            targetX, screen.virtualX + safeMargin),
            screen.virtualX + screen.desktopAvailableWidth - host.width - safeMargin)),
        expectedY: Math.round(Math.min(Math.max(
            targetY, screen.virtualY + safeMargin),
            screen.virtualY + screen.desktopAvailableHeight - host.height - safeMargin)),
        fakeCenterX: fake.x + fake.width / 2,
        fakeCenterY: fake.y + fake.height / 2
    };
})()""")
assert not anchor_state.isError(), anchor_state.toString()

data = editing_geometry.toVariant()
idle = idle_geometry.toVariant()
data['idleWidth'] = idle['width']
data['idleHeight'] = idle['height']
data['idleHostWidth'] = idle['idleHostWidth']
data['idleHostHeight'] = idle['idleHostHeight']
data['hostVisible'] = idle['hostVisible']
data.update(host_visibility.toVariant())
data.update(visual_separation.toVariant())
data.update(loaded_saved_state.toVariant())
data.update(batch.toVariant())
data['dim'] = bool(dialog.property('dim'))
data['contentYBeforeClear'] = clear_setup.toVariant()['beforeY']
data.update(clear_state.toVariant())
data.update(overlay_start.toVariant())
data.update(overlay_visible.toVariant())
data.update(overlay_finish.toVariant())
data.update(composite_state.toVariant())
data.update(cancel_state)
data.update(anchor_state.toVariant())
data['warnings'] = len(warnings)
screen = app.screens()[0].availableSize()
data['screenWidth'] = screen.width()
data['screenHeight'] = screen.height()
QMetaObject.invokeMethod(composite_dialog, 'close')
QMetaObject.invokeMethod(dialog, 'close')
for _ in range(6):
    app.processEvents()
controller.shutdownBackgroundTasks()
print(json.dumps(data))
'''


class MouseMacroDialogQmlTests(unittest.TestCase):
    def test_editor_geometry_and_batch_delete(self):
        env = dict(os.environ)
        env['PYTHONUTF8'] = '0'
        env.pop('PYTHONIOENCODING', None)
        env.update({
            'QT_QPA_PLATFORM': 'offscreen',
            'MOTEDECK_DISABLE_LIVE_INPUT': '1',
            'PYTHONPATH': os.pathsep.join(
                filter(None, [str(_ROOT / 'src'), env.get('PYTHONPATH', '')])),
        })
        with tempfile.TemporaryDirectory() as directory:
            env['LOCALAPPDATA'] = directory
            result = subprocess.run(
                [sys.executable, '-c', _PROBE], cwd=_ROOT, env=env,
                capture_output=True, text=True, encoding='utf-8', timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['warnings'], 0, data)

        # 弹窗跟随当前屏幕，宽高占满安全区；宿主与弹窗各自留边距不越界。
        self.assertGreaterEqual(
            data['width'], min(900, data['screenWidth'] - 96), data)
        self.assertGreaterEqual(
            data['height'], min(700, data['screenHeight'] - 96), data)
        self.assertLessEqual(data['width'], data['screenWidth'], data)
        self.assertLessEqual(data['height'], data['screenHeight'], data)

        # 宿主窗口不能贴边；标题栏和录制提示窗都能拖动，按钮始终够得到。
        self.assertGreaterEqual(
            data['hostX'] - data['screenVirtualX'], 16, data)
        self.assertGreaterEqual(
            data['hostY'] - data['screenVirtualY'], 16, data)
        self.assertLessEqual(
            data['hostX'] + data['hostWidth'],
            data['screenVirtualX'] + data['screenAvailableWidth'] - 8, data)
        self.assertLessEqual(
            data['hostY'] + data['hostHeight'],
            data['screenVirtualY'] + data['screenAvailableHeight'] - 8, data)
        self.assertTrue(data['headerDrag'], data)
        self.assertTrue(data['headerDragWindow'], data)
        self.assertTrue(data['overlayDrag'], data)

        # 放大的只能是「编辑已录制路径」；空闲/录制宿主保持紧凑。
        self.assertEqual(data['editorPreferredWidth'], 1120, data)
        self.assertEqual(data['recorderPreferredWidth'], 840, data)
        self.assertEqual(data['editorPreferredHeight'], 900, data)
        self.assertEqual(data['recorderPreferredHeight'], 320, data)
        self.assertGreaterEqual(data['hostHeight'] - data['idleHostHeight'], 300, data)
        if data['screenWidth'] >= 1200 and data['screenHeight'] >= 1000:
            self.assertGreaterEqual(data['width'] - data['idleWidth'], 200, data)
            self.assertGreaterEqual(
                data['hostWidth'] - data['idleHostWidth'], 200, data)
        self.assertTrue(data['hostVisible'], data)
        # 点击开始录制后宿主窗口隐藏；结束录制后重新显示供编辑/确认。
        self.assertTrue(data['hiddenOnStart'], data)
        self.assertTrue(data['shownOnFinish'], data)

        # 行高从 46 压到 34，行距与缓存也随之收紧。
        self.assertEqual(data['rowHeight'], 34, data)
        self.assertEqual(data['listSpacing'], 3, data)
        self.assertEqual(data['cacheBuffer'], 160, data)

        expected_after_delete = list(range(5)) + list(range(31, 40))
        self.assertEqual(data['afterDeleteCount'], 14, data)
        self.assertEqual(data['afterDelete'], expected_after_delete, data)
        self.assertEqual(data['undoDepth'], 1, data)
        self.assertEqual(data['afterUndo'], list(range(40)), data)
        self.assertEqual(data['afterUndoCount'], 40, data)
        self.assertEqual(data['undoDepthAfterUndo'], 0, data)
        self.assertTrue(data['transitionsRestored'], data)

        # 录制弹窗不带灰色半透明遮罩；一次删光后列表隐藏、空态出现且滚动归零。
        self.assertFalse(data['dim'], data)
        self.assertEqual(data['cleared'], 0, data)
        self.assertFalse(data['listVisible'], data)
        self.assertTrue(data['hintVisible'], data)
        self.assertEqual(data['contentY'], 0, data)

        # 组合动作备注在编辑弹窗里可回填、可修改；聚焦输入框也在步骤目录里。
        self.assertEqual(data['actionName'], '签到流程', data)
        self.assertEqual(data['fieldText'], '签到流程', data)
        self.assertTrue(data['focusInCatalog'], data)
        self.assertEqual(data['editorHeaderText'], '编辑已保存的组合动作', data)
        self.assertTrue(data['footerComboFound'], data)
        self.assertEqual(data['footerLabelText'], '选择已保存的动作', data)
        self.assertEqual(data['footerPlaceholder'], '未选择', data)
        self.assertGreaterEqual(data['stepsLoadedCount'], 1, data)
        self.assertIn('已载入已保存的动作', data['savedStatusText'], data)
        self.assertLessEqual(data['savedComboHeight'], 36, data)
        # 底部标签必须有足够宽度；左右内边距由 QML 静态契约校验
        # （离屏探针里弹窗没有可显示的窗口，几何坐标不可靠）。
        self.assertGreaterEqual(data['footerLabelWidth'], 112, data)
        # 自定义按钮栏的“取消”必须接回弹窗的 reject()。
        self.assertTrue(data['cancelButtonBoxFound'], data)
        self.assertFalse(data['compositeVisibleAfterCancel'], data)

        # 新建路径不显示“选择已保存”；载入已保存路径后一改就隐藏。
        self.assertFalse(data['savedVisibleOnFreshEdit'], data)
        self.assertTrue(data['savedVisibleWhenLoaded'], data)
        self.assertFalse(data['savedVisibleAfterEdit'], data)
        self.assertTrue(data['mouseEditStarted'], data)

        # 新建区与已保存区一眼可分：主按钮更大、文字明确，保存入口缩小。
        self.assertEqual(data['startText'], '开始录制新的方案', data)
        self.assertGreaterEqual(data['startWidth'], 200, data)
        self.assertGreaterEqual(data['startHeight'], 40, data)
        self.assertTrue(data['createHeaderVisible'], data)
        self.assertTrue(data['mouseSavedHeaderVisible'], data)
        self.assertEqual(data['mouseSavedHeaderText'], '选择已保存的方案', data)
        self.assertLess(data['createHeaderX'], data['savedHeaderX'], data)
        self.assertGreater(data['createCardHeight'], 100, data)
        self.assertLessEqual(
            abs(data['savedCardHeight'] - data['createCardHeight']), 1, data)
        self.assertLessEqual(data['savedHeight'], 30, data)
        self.assertLessEqual(data['savedFontPixelSize'], 12, data)

        # 开始录制后“结束录制”提示窗必须独立显示，不能随宿主窗口一起隐藏。
        self.assertTrue(data['recordingDuringOverlay'], data)
        self.assertEqual(data['overlayErrorText'], '', data)
        self.assertFalse(data['hostVisibleDuringRecording'], data)
        self.assertIsNone(data['overlayTransientParent'], data)
        self.assertTrue(data['overlayVisibleAfterEvents'], data)
        self.assertTrue(data['overlayEffectiveVisible'], data)
        self.assertFalse(data['overlayVisibleAfterFinish'], data)

        # 独立窗口按主窗口中心定位，并夹在安全区内，不会跑到屏幕最右侧。
        self.assertLessEqual(abs(data['hostX'] - data['expectedX']), 1, data)
        self.assertLessEqual(abs(data['hostY'] - data['expectedY']), 1, data)


if __name__ == '__main__':
    unittest.main()
