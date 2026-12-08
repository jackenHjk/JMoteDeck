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
from PySide6.QtCore import QMetaObject
from PySide6.QtQml import QQmlComponent
from PySide6.QtTest import QTest
from motedeck import qt_settings_app as m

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
    return {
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

host_visibility = engine.evaluate("""(function() {
    const host = probeDialog.hostWindow;
    probeDialog.hideHostForRecording();
    const hiddenOnStart = !host.visible;
    probeDialog.showHostAfterRecording();
    const shownOnFinish = host.visible;
    return { hiddenOnStart: hiddenOnStart, shownOnFinish: shownOnFinish };
})()""")
assert not host_visibility.isError(), host_visibility.toString()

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
    probeComposite.openFor(compositeText);
    const field = find(probeComposite.contentItem, 'compositeNameField');
    return {
        actionName: String(probeComposite.actionName || ''),
        fieldVisible: !!(field && field.visible),
        fieldText: field ? String(field.text || '') : ''
    };
})()""")
assert not composite_state.isError(), composite_state.toString()

data = editing_geometry.toVariant()
idle = idle_geometry.toVariant()
data['idleWidth'] = idle['width']
data['idleHeight'] = idle['height']
data['idleHostWidth'] = idle['idleHostWidth']
data['idleHostHeight'] = idle['idleHostHeight']
data['hostVisible'] = idle['hostVisible']
data.update(host_visibility.toVariant())
data.update(batch.toVariant())
data['dim'] = bool(dialog.property('dim'))
data['contentYBeforeClear'] = clear_setup.toVariant()['beforeY']
data.update(clear_state.toVariant())
data.update(composite_state.toVariant())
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

        # 组合动作备注在编辑弹窗里可回填、可修改。
        self.assertEqual(data['actionName'], '签到流程', data)
        self.assertEqual(data['fieldText'], '签到流程', data)


if __name__ == '__main__':
    unittest.main()
