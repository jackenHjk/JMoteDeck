// 「录制鼠标路径」编辑弹窗：空闲 / 录制中 / 已录制编辑三种状态互不混淆。
// SettingsController is a QML singleton - see main.qml.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import MoteDeckSettings 1.0

SettingsDialog {
    id: root
    objectName: "mouseMacroDialog"
    // 录制时宿主窗口已经隐藏；不要再给周围压一层灰色半透明遮罩。
    dim: false
    title: qsTr("录制鼠标路径")
    titleNote: root.mode === "recording"
        ? qsTr("正在录制：按右 Ctrl 或点击「结束录制」停止。")
        : root.mode === "editing"
            ? qsTr("编辑已录制路径；点击一行后添加的动作会插到它后面。")
            : qsTr("点击「开始录制」后按右 Ctrl 或「结束录制」停止。")
    // 只有「编辑已录制路径」需要大窗口；空闲和录制中保持紧凑，
    // 录制开始后整个宿主窗口会隐藏，只留置顶的结束录制提示窗。
    readonly property real editorPreferredWidth: 1120
    readonly property real editorPreferredHeight: 900
    readonly property real recorderPreferredWidth: 840
    readonly property real recorderPreferredHeight: 320
    preferredWidth: root.mode === "editing"
        ? editorPreferredWidth : recorderPreferredWidth
    property real preferredHeight: root.mode === "editing"
        ? editorPreferredHeight : recorderPreferredHeight
    parent: editorWindow.contentItem
    height: Math.min(preferredHeight, Math.max(280, parent.height - 32))
    closeButtonObjectName: "mouseMacroCloseButton"
    // 宿主是无边框顶层窗口，标题栏空白处拖动它，避免贴边后够不到按钮。
    dragWindow: editorWindow
    dragHandleObjectName: "mouseMacroHeaderDragArea"
    // 空闲/录制中不需要确认；关闭按钮始终可用。
    standardButtons: root.mode === "editing" ? (Dialog.Ok | Dialog.Cancel) : Dialog.NoButton
    helpText: ""

    // 主窗口引用只用于把独立窗口锚定回主窗口，不做业务读写。
    property var mainWindow: null
    // 新建路径不显示“选择已保存”；载入已保存路径后，一旦开始修改也立即隐藏。
    property bool loadedFromSaved: false
    property bool editingStarted: false

    // idle：尚未录制；recording：正在录制；editing：已有路径可编辑。
    property string mode: "idle"
    readonly property bool recording: root.mode === "recording"
    property var steps: []
    property var undoStack: []
    readonly property bool hasUndo: root.undoStack.length > 0
    property string actionName: ""
    // 打开时的一行原文；确认改名后用它同步引用了旧名称的组合动作。
    property string sourceText: ""
    property var savedMacros: []
    property int selectedIndex: -1
    property int selectionAnchor: -1
    property int selectionStart: -1
    property int selectionEnd: -1
    readonly property int selectionCount: selectionStart >= 0 && selectionEnd >= selectionStart
        ? selectionEnd - selectionStart + 1 : 0
    property string errorText: ""
    property string noticeText: ""

    signal stepsAccepted(string text)

    // 供离屏契约测试确认录制期间宿主窗口确实隐藏/恢复。
    readonly property alias hostWindow: editorWindow
    readonly property alias overlayWindow: recordingOverlay

    component CompactNumberField: TextField {
        // 副屏坐标可能为负，X/Y 字段必须能输入负数。
        property int minValue: -65535
        property int maxValue: 65535
        property int fieldValue: 0
        signal valueCommitted(int value)

        text: String(fieldValue)
        maximumLength: 6
        validator: IntValidator { bottom: minValue; top: maxValue }
        color: root.tokens ? root.tokens.textPrimary : "#202124"
        font.family: root.tokens ? root.tokens.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
        verticalAlignment: Text.AlignVCenter
        Layout.preferredWidth: 68
        Layout.preferredHeight: 26
        implicitHeight: 26
        topPadding: 2
        bottomPadding: 2
        leftPadding: 4
        rightPadding: 4
        background: Rectangle {
            radius: root.tokens ? root.tokens.cornerRadiusControl : 4
            color: root.tokens ? root.tokens.fieldBackground : "white"
            border.width: root.tokens ? root.tokens.hairlineWidth : 1
            border.color: parent.activeFocus && root.tokens
                ? root.tokens.accent
                : (root.tokens ? root.tokens.border : "#cccccc")
        }
        onEditingFinished: {
            const parsed = parseInt(text, 10)
            if (isNaN(parsed)) {
                text = String(fieldValue)
                return
            }
            const clamped = Math.max(minValue, Math.min(maxValue, parsed))
            fieldValue = clamped
            text = String(clamped)
            valueCommitted(clamped)
        }
    }

    ListModel { id: stepModel }

    function modelRoles(item) {
        return {
            kind: String(item.kind || "delay"),
            posX: Number(item.x || 0),
            posY: Number(item.y || 0),
            duration_ms: Number(item.duration_ms || 0),
            button: String(item.button || "")
        }
    }

    function replaceModelFrom(items) {
        stepModel.clear()
        for (const item of items)
            stepModel.append(modelRoles(item))
    }

    function resetModel() {
        replaceModelFrom(steps)
    }

    // 批量操作时临时摘掉过渡动画：否则每一行 remove 都会触发一次
    // 布局/重绘与 displaced 动画，几百步时表现为连续卡顿。
    function suspendListTransitions() {
        const saved = {
            add: stepList.add,
            remove: stepList.remove,
            displaced: stepList.displaced,
            move: stepList.move,
            removeDisplaced: stepList.removeDisplaced
        }
        stepList.add = null
        stepList.remove = null
        stepList.displaced = null
        stepList.move = null
        stepList.removeDisplaced = null
        return saved
    }

    function restoreListTransitions(saved) {
        stepList.add = saved.add
        stepList.remove = saved.remove
        stepList.displaced = saved.displaced
        stepList.move = saved.move
        stepList.removeDisplaced = saved.removeDisplaced
    }

    // 局部增删/排序时不重建模型，只改对应行，避免列表跳回顶部。
    // focusIndex 给批量删除用：删除后按保留行定位，而不是把旧 contentY
    // 强行塞回已经缩短/清空的新内容里（那样会整片空白）。
    function preserveScroll(operation, withoutTransitions, focusIndex) {
        const currentY = stepList.contentY
        const saved = withoutTransitions ? suspendListTransitions() : null
        try {
            operation()
        } finally {
            if (saved)
                restoreListTransitions(saved)
        }
        Qt.callLater(function() {
            if (focusIndex !== undefined && focusIndex >= 0 && focusIndex < stepList.count) {
                stepList.positionViewAtIndex(focusIndex, ListView.Contain)
                return
            }
            const maxY = Math.max(0, stepList.contentHeight - stepList.height)
            stepList.contentY = Math.min(currentY, maxY)
        })
    }

    function openFor(text) {
        // 上一次若未正常关闭（例如录制中直接按 ✕），先把录制线程清干净。
        if (root.visible)
            root.close()
        if (SettingsController.mouseMacroRecordingActive())
            SettingsController.stopMouseMacroRecording()
        recordingOverlay.visible = false
        pollTimer.stop()

        errorText = ""
        noticeText = ""
        undoStack = []
        let raw = []
        const source = String(text || "")
        sourceText = source
        try {
            raw = JSON.parse(SettingsController.mouseMacroStepsJson(source))
        } catch (error) {
            raw = []
        }
        steps = Array.isArray(raw) ? raw : []
        resetModel()
        actionName = SettingsController.mouseMacroNameForText(source)
        resetSelection(steps.length > 0 ? 0 : -1)
        mode = steps.length > 0 ? "editing" : "idle"
        loadedFromSaved = steps.length > 0
        editingStarted = false
        root.open()
    }

    function resetSelection(index) {
        selectedIndex = index
        selectionAnchor = index
        selectionStart = index
        selectionEnd = index
    }

    function selectRow(index, shiftHeld) {
        if (index < 0 || index >= steps.length)
            return
        if (shiftHeld && selectionAnchor >= 0) {
            selectionStart = Math.min(selectionAnchor, index)
            selectionEnd = Math.max(selectionAnchor, index)
            selectedIndex = index
            return
        }
        resetSelection(index)
    }

    function isSelected(index) {
        return selectionStart >= 0
            && index >= selectionStart
            && index <= selectionEnd
    }

    function updateField(index, key, value) {
        if (index < 0 || index >= steps.length)
            return
        preserveScroll(function() {
            const next = steps.slice()
            const item = Object.assign({}, next[index])
            item[key] = value
            next[index] = item
            steps = next
            const patch = {}
            patch[key === "x" ? "posX" : key === "y" ? "posY" : key] = value
            stepModel.set(index, patch)
        })
        errorText = ""
        noticeText = ""
        editingStarted = true
    }

    function removeSteps(indices) {
        const ordered = []
        for (const i of indices) {
            if (i >= 0 && i < steps.length && ordered.indexOf(i) === -1)
                ordered.push(i)
        }
        if (ordered.length === 0)
            return 0
        editingStarted = true
        ordered.sort(function(a, b) { return a - b })
        const entries = []
        for (const i of ordered)
            entries.push({ index: i, item: Object.assign({}, steps[i]) })

        const start = ordered[0]
        const contiguous = ordered[ordered.length - 1] - start + 1 === ordered.length
        const remaining = steps.length - ordered.length
        const focusAt = remaining > 0 ? Math.min(start, remaining - 1) : -1
        preserveScroll(function() {
            const next = steps.slice()
            if (contiguous) {
                // 连续区间只通知模型一次，不再逐行 remove + 动画。
                stepModel.remove(start, ordered.length)
                next.splice(start, ordered.length)
            } else {
                // 非连续选择同样只重置一次模型。
                for (let i = ordered.length - 1; i >= 0; --i)
                    next.splice(ordered[i], 1)
                replaceModelFrom(next)
            }
            steps = next
        }, true, focusAt)
        // 一次批量删除只留一个撤销快照。
        undoStack = undoStack.concat([{ entries: entries }]).slice(-50)
        resetSelection(focusAt)
        return entries.length
    }

    function removeStep(index) {
        if (index < 0 || index >= steps.length)
            return
        removeSteps([index])
        noticeText = qsTr("已删除第 %1 步，可点击「撤销删除」恢复。").arg(index + 1)
    }

    function removeSelectedRange() {
        if (root.selectionCount <= 0)
            return
        const first = root.selectionStart + 1
        const last = root.selectionEnd + 1
        const indices = []
        for (let i = root.selectionStart; i <= root.selectionEnd; ++i)
            indices.push(i)
        const count = root.removeSteps(indices)
        noticeText = qsTr("已删除第 %1 至 %2 步（共 %3 步），可点击「撤销删除」恢复。")
            .arg(first).arg(last).arg(count)
    }

    function undoDelete() {
        if (!hasUndo)
            return
        editingStarted = true
        const last = undoStack[undoStack.length - 1]
        const entries = (last.entries || [{ index: last.index, item: last.item }])
            .slice()
            .sort(function(a, b) { return a.index - b.index })
        preserveScroll(function() {
            const next = steps.slice()
            for (const entry of entries) {
                const at = Math.min(entry.index, next.length)
                next.splice(at, 0, entry.item)
            }
            steps = next
            // 撤销也只重置一次模型，避免批量插回时逐行动画。
            replaceModelFrom(next)
        }, true)
        undoStack = undoStack.slice(0, -1)
        const focusAt = steps.length > 0
            ? Math.min(entries[0].index, steps.length - 1) : -1
        resetSelection(focusAt)
        noticeText = qsTr("已撤销删除。")
        mode = "editing"
        Qt.callLater(function() { stepList.positionViewAtIndex(focusAt, ListView.Contain) })
    }

    function moveStep(index, delta) {
        const target = index + delta
        if (index < 0 || target < 0 || target >= steps.length)
            return
        editingStarted = true
        preserveScroll(function() {
            const next = steps.slice()
            const moved = next.splice(index, 1)[0]
            next.splice(target, 0, moved)
            steps = next
            stepModel.move(index, target, 1)
        })
        let nextSelection = selectedIndex
        if (selectedIndex === index)
            nextSelection = target
        else if (selectedIndex === target)
            nextSelection = index
        resetSelection(nextSelection)
    }

    function addStep(kind) {
        editingStarted = true
        let item
        if (kind === "move")
            item = { kind: "move", x: 0, y: 0, duration_ms: 200, button: "" }
        else if (kind === "click")
            item = { kind: "click", x: 0, y: 0, duration_ms: 0, button: "left" }
        else
            item = { kind: "delay", x: 0, y: 0, duration_ms: 500, button: "" }

        const at = selectedIndex >= 0 && selectedIndex < steps.length
            ? selectedIndex + 1 : steps.length
        preserveScroll(function() {
            const next = steps.slice()
            next.splice(at, 0, item)
            steps = next
            stepModel.insert(at, modelRoles(item))
        })
        resetSelection(at)
        mode = "editing"
        errorText = ""
        noticeText = ""
        Qt.callLater(function() { stepList.positionViewAtIndex(at, ListView.Contain) })
    }

    function hideHostForRecording() {
        editorWindow.hide()
    }

    function showHostAfterRecording() {
        editorWindow.show()
        editorWindow.centerOnScreen()
    }

    function startRecording() {
        // 重新录制视为新建：不再把旧步骤当作“已保存路径”展示。
        loadedFromSaved = false
        editingStarted = false
        errorText = ""
        noticeText = ""
        undoStack = []
        if (SettingsController.mouseMacroRecordingActive())
            SettingsController.stopMouseMacroRecording()
        if (!SettingsController.startMouseMacroRecording()) {
            errorText = qsTr("无法开始录制，请稍后重试。")
            return
        }
        mode = "recording"
        resetSelection(-1)
        hideHostForRecording()
        recordingOverlay.visible = true
        recordingOverlay.raise()
        pollTimer.start()
    }

    function finishRecording() {
        if (!root.recording)
            return
        pollTimer.stop()
        const raw = SettingsController.stopMouseMacroRecording()
        let parsed = []
        try {
            parsed = JSON.parse(raw)
        } catch (error) {
            parsed = []
        }
        steps = Array.isArray(parsed) ? parsed : []
        resetModel()
        loadedFromSaved = false
        editingStarted = false
        undoStack = []
        noticeText = ""
        resetSelection(steps.length > 0 ? 0 : -1)
        mode = steps.length > 0 ? "editing" : "idle"
        recordingOverlay.visible = false
        showHostAfterRecording()
        if (steps.length === 0)
            errorText = qsTr("没有录到操作，请重试。")
    }

    onOpened: {
        editorWindow.show()
        editorWindow.centerOnScreen()
    }

    onClosed: {
        pollTimer.stop()
        recordingOverlay.visible = false
        if (SettingsController.mouseMacroRecordingActive())
            SettingsController.stopMouseMacroRecording()
        mode = steps.length > 0 ? "editing" : "idle"
        editorWindow.hide()
    }

    // 独立的无边框宿主窗口：编辑已录制路径时放大；空闲/录制中紧凑，
    // 录制期间整个宿主隐藏。优先相对主窗口居中，回退到当前屏幕居中；
    // 两种情况下都留出安全边距，不会跑到屏幕最右侧。
    Window {
        id: editorWindow
        objectName: "mouseMacroEditorWindow"
        visible: false
        color: "transparent"
        flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        readonly property bool editingHost: root.mode === "editing"
        readonly property int safeMargin: 28
        readonly property int screenVirtualX: Screen.virtualX
        readonly property int screenVirtualY: Screen.virtualY
        readonly property int screenAvailableWidth: Screen.desktopAvailableWidth
        readonly property int screenAvailableHeight: Screen.desktopAvailableHeight
        width: Math.min(editingHost ? 1160 : 880,
            Math.max(320, screenAvailableWidth - safeMargin * 2))
        height: Math.min(editingHost ? 920 : 340,
            Math.max(240, screenAvailableHeight - safeMargin * 2))

        function boundsForHost() {
            const screen = (root.mainWindow && root.mainWindow.screen)
                ? root.mainWindow.screen : editorWindow.Screen
            return {
                x: screen.virtualX,
                y: screen.virtualY,
                width: screen.desktopAvailableWidth,
                height: screen.desktopAvailableHeight
            }
        }

        function clampPosition(value, lower, upper) {
            return Math.round(Math.min(Math.max(value, lower), Math.max(lower, upper)))
        }

        function centerOnScreen() {
            const bounds = boundsForHost()
            const targetX = root.mainWindow
                ? root.mainWindow.x + (root.mainWindow.width - width) / 2
                : bounds.x + safeMargin
                    + Math.max(0, (bounds.width - width - safeMargin * 2) / 2)
            const targetY = root.mainWindow
                ? root.mainWindow.y + (root.mainWindow.height - height) / 2
                : bounds.y + safeMargin
                    + Math.max(0, (bounds.height - height - safeMargin * 2) / 2)
            // 主窗口居中后仍夹在屏幕安全区内，小屏也不会溢出或贴边。
            x = clampPosition(
                targetX, bounds.x + safeMargin,
                bounds.x + bounds.width - width - safeMargin)
            y = clampPosition(
                targetY, bounds.y + safeMargin,
                bounds.y + bounds.height - height - safeMargin)
        }

        onVisibleChanged: if (visible) centerOnScreen()
        Connections {
            target: root
            function onModeChanged() {
                if (editorWindow.visible)
                    editorWindow.centerOnScreen()
            }
        }
    }

    Timer {
        id: pollTimer
        interval: 300
        repeat: true
        running: false
        onTriggered: {
            if (!SettingsController.mouseMacroRecordingActive())
                root.finishRecording()
        }
    }

    // 始终置顶的录制提示窗：宿主窗口在录制期间隐藏，只留这个结束录制入口。
    Window {
        id: recordingOverlay
        objectName: "mouseMacroRecordingOverlay"
        visible: false
        width: 360
        height: 118
        // 宿主窗口录制时会隐藏；不能让它成为本提示窗的 transientParent，
        // 否则宿主一隐藏就会把「结束录制」提示窗一起带隐。
        transientParent: null
        flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        color: "transparent"

        function boundsForOverlay() {
            const screen = (root.mainWindow && root.mainWindow.screen)
                ? root.mainWindow.screen : recordingOverlay.Screen
            return {
                x: screen.virtualX,
                y: screen.virtualY,
                width: screen.desktopAvailableWidth,
                height: screen.desktopAvailableHeight
            }
        }

        function clampPosition(value, lower, upper) {
            return Math.round(Math.min(Math.max(value, lower), Math.max(lower, upper)))
        }

        function centerOnScreen() {
            const bounds = boundsForOverlay()
            // 跟随主窗口靠上区域，仍夹在屏幕安全区内；可直接拖动。
            const targetX = root.mainWindow
                ? root.mainWindow.x + (root.mainWindow.width - width) / 2
                : bounds.x + Math.max(24, (bounds.width - width) / 2)
            const targetY = root.mainWindow
                ? root.mainWindow.y + 48
                : bounds.y + Math.max(48, bounds.height * 0.06)
            x = clampPosition(
                targetX, bounds.x + 24, bounds.x + bounds.width - width - 24)
            y = clampPosition(
                targetY, bounds.y + 48, bounds.y + bounds.height - height - 48)
        }

        onVisibleChanged: {
            if (visible) {
                centerOnScreen()
                raise()
            }
        }

        Timer {
            interval: 1000
            repeat: true
            running: recordingOverlay.visible
            onTriggered: recordingOverlay.raise()
        }

        Rectangle {
            anchors.fill: parent
            radius: 12
            color: "#20242b"
            border.width: 1
            border.color: "#5b8cff"

            MouseArea {
                objectName: "mouseMacroOverlayDragArea"
                anchors.fill: parent
                z: -1
                cursorShape: Qt.SizeAllCursor
                onPressed: recordingOverlay.startSystemMove()
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 10

                Label {
                    Layout.fillWidth: true
                    text: qsTr("● 正在录制鼠标路径")
                    color: "white"
                    font.pixelSize: 16
                    font.weight: Font.Medium
                    horizontalAlignment: Text.AlignHCenter
                }
                Label {
                    Layout.fillWidth: true
                    text: qsTr("移动鼠标并点击左右键；按右 Ctrl 也可结束。")
                    color: "#d5dae2"
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                }
                Button {
                    objectName: "mouseMacroOverlayStopButton"
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("结束录制")
                    onClicked: root.finishRecording()
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        UiLabel {
            objectName: "mouseMacroIdleHint"
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: root.mode === "idle"
            text: qsTr("新建方案从零录制；已保存方案只用于载入，不会覆盖原方案。")
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                objectName: "mouseMacroCreateCard"
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.preferredHeight: createCardColumn.implicitHeight + 20
                visible: root.mode === "idle"
                implicitHeight: createCardColumn.implicitHeight + 20
                radius: root.tokens ? root.tokens.cornerRadiusCard : 8
                color: root.tokens ? root.tokens.accentSoft : "#eef3ff"
                border.width: 1
                border.color: root.tokens ? root.tokens.accent : "#5b8cff"
                ColumnLayout {
                    id: createCardColumn
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 6
                    UiLabel {
                        objectName: "mouseMacroCreateHeader"
                        tokens: root.tokens
                        kind: sectionTitleKind
                        Layout.fillWidth: true
                        text: qsTr("创建新方案")
                    }
                    UiLabel {
                        tokens: root.tokens
                        kind: noteKind
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: qsTr("移动鼠标、点击左右键即可录制；按右 Ctrl 或顶层提示窗的「结束录制」停止。")
                    }
                    Button {
                        objectName: "mouseMacroStartButton"
                        text: qsTr("开始录制新的方案")
                        Layout.preferredWidth: 220
                        Layout.preferredHeight: 44
                        font.pixelSize: root.tokens
                            ? Math.max(root.tokens.fontSizeBody, 15) : 15
                        onClicked: root.startRecording()
                    }
                }
            }

            Rectangle {
                objectName: "mouseMacroSavedCard"
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                // 与左侧卡片等高，内容在卡片内垂直居中。
                Layout.preferredHeight: createCardColumn.implicitHeight + 20
                visible: root.mode !== "recording"
                    && (root.mode === "idle"
                        || (root.loadedFromSaved && !root.editingStarted))
                implicitHeight: savedCardColumn.implicitHeight + 16
                radius: root.tokens ? root.tokens.cornerRadiusCard : 8
                color: root.tokens ? root.tokens.surface : "white"
                border.width: 1
                border.color: root.tokens ? root.tokens.border : "#cccccc"
                ColumnLayout {
                    id: savedCardColumn
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 4
                    Item { Layout.fillHeight: true }
                    UiLabel {
                        objectName: "mouseMacroSavedHeader"
                        tokens: root.tokens
                        kind: noteKind
                        Layout.fillWidth: true
                        font.pixelSize: root.tokens
                            ? root.tokens.fontSizeSmall : 11
                        color: root.tokens ? root.tokens.textSecondary : "#666666"
                        text: qsTr("选择已保存的方案")
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        ComboBox {
                            objectName: "mouseMacroSavedCombo"
                            Layout.fillWidth: true
                            Layout.preferredHeight: 26
                            font.pixelSize: root.tokens
                                ? root.tokens.fontSizeSmall : 11
                            model: root.savedMacros
                            textRole: "name"
                            currentIndex: -1
                            onActivated: function(index) {
                                const item = root.savedMacros[index]
                                if (item && item.text)
                                    root.openFor(item.text)
                            }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            visible: root.mode === "recording"
            implicitHeight: 64
            radius: 8
            color: "#eef3ff"
            border.width: 1
            border.color: "#5b8cff"
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 4
                Label {
                    Layout.fillWidth: true
                    text: qsTr("正在录制中…顶层提示窗已显示，按右 Ctrl 或点击下方按钮结束。")
                    wrapMode: Text.WordWrap
                    color: "#1c3f8f"
                }
                Button {
                    objectName: "mouseMacroStopButton"
                    text: qsTr("结束录制")
                    onClicked: root.finishRecording()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: root.mode === "editing"
            spacing: 6
            Label {
                text: root.loadedFromSaved
                    ? qsTr("路径名称（可修改）") : qsTr("新路径名称")
                font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 13
            }
            TextField {
                objectName: "mouseMacroNameField"
                Layout.fillWidth: true
                placeholderText: qsTr("必填，最多 12 个字符，例如：签到点击")
                maximumLength: 12
                text: root.actionName
                font.family: root.tokens ? root.tokens.fontFamily : "Microsoft YaHei UI"
                font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 13
                onTextEdited: {
                    root.actionName = text
                    root.editingStarted = true
                }
                background: Rectangle {
                    radius: root.tokens ? root.tokens.cornerRadiusControl : 4
                    color: root.tokens ? root.tokens.fieldBackground : "white"
                    border.width: root.tokens ? root.tokens.hairlineWidth : 1
                    border.color: parent.activeFocus && root.tokens
                        ? root.tokens.accent
                        : (root.tokens ? root.tokens.border : "#cccccc")
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: root.mode !== "recording"
            spacing: 6
            Button {
                objectName: "mouseMacroRestartButton"
                visible: root.mode === "editing"
                text: qsTr("重新录制")
                onClicked: root.startRecording()
            }
            Button {
                visible: root.mode === "editing"
                text: qsTr("添加移动")
                onClicked: root.addStep("move")
            }
            Button {
                visible: root.mode === "editing"
                text: qsTr("添加点击")
                onClicked: root.addStep("click")
            }
            Button {
                visible: root.mode === "editing"
                text: qsTr("添加延时")
                onClicked: root.addStep("delay")
            }
            Button {
                objectName: "mouseMacroDeleteSelectedButton"
                visible: root.mode === "editing"
                enabled: root.selectionCount > 0
                text: root.selectionCount > 1
                    ? qsTr("删除选中（%1）").arg(root.selectionCount)
                    : qsTr("删除选中")
                onClicked: root.removeSelectedRange()
            }
            Button {
                objectName: "mouseMacroUndoDeleteButton"
                visible: root.mode === "editing" && root.hasUndo
                text: qsTr("撤销删除")
                onClicked: root.undoDelete()
            }
            Item { Layout.fillWidth: true }
        }

        UiLabel {
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: root.mode === "editing" && root.steps.length > 0
            text: qsTr("共 %1 步。点击一行选中，按住 Shift 再点另一行可选中首尾区间并批量删除；「添加」会插到选中行后面。移动步的时长决定速度（毫秒越短越快）。").arg(root.steps.length)
            wrapMode: Text.WordWrap
        }

        UiLabel {
            objectName: "mouseMacroEmptyHint"
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: root.mode === "editing" && root.steps.length === 0
            text: qsTr("步骤已清空，可继续添加或重新录制。")
            wrapMode: Text.WordWrap
        }

        ListView {
            id: stepList
            objectName: "mouseMacroStepList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 160
            visible: root.mode === "editing" && root.steps.length > 0
            model: stepModel
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            spacing: 3
            cacheBuffer: 160

            add: Transition {
                NumberAnimation { properties: "opacity"; from: 0; to: 1; duration: 120 }
            }
            remove: Transition {
                NumberAnimation { properties: "opacity"; to: 0; duration: 100 }
            }
            displaced: Transition {
                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
            }
            move: Transition {
                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
            }
            removeDisplaced: Transition {
                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
            }

            delegate: Rectangle {
                property int rowIndex: index
                property bool rowSelected: root.isSelected(rowIndex)
                width: ListView.view.width
                height: 34
                radius: 4
                color: rowSelected ? "#eaf2ff" : "transparent"
                border.width: rowSelected ? 2 : 1
                border.color: rowSelected ? "#4b8cff" : "#dddddd"

                MouseArea {
                    anchors.fill: parent
                    z: -1
                    acceptedButtons: Qt.LeftButton
                    onClicked: root.selectRow(rowIndex, mouse.modifiers & Qt.ShiftModifier)
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 4
                    Label {
                        text: (rowIndex + 1) + "."
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 22
                    }
                    Label {
                        text: kind === "move" ? qsTr("移动")
                            : kind === "click" ? qsTr("点击") : qsTr("延时")
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 38
                    }

                    Label {
                        visible: kind === "move"
                        text: qsTr("X：")
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                    }
                    CompactNumberField {
                        visible: kind === "move"
                        objectName: "mouseMacroX_" + rowIndex
                        minValue: -65535
                        maxValue: 65535
                        fieldValue: Number(posX || 0)
                        onValueCommitted: function(value) {
                            root.updateField(rowIndex, "x", value)
                        }
                    }
                    Label {
                        visible: kind === "move"
                        text: qsTr("Y：")
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                    }
                    CompactNumberField {
                        visible: kind === "move"
                        objectName: "mouseMacroY_" + rowIndex
                        minValue: -65535
                        maxValue: 65535
                        fieldValue: Number(posY || 0)
                        onValueCommitted: function(value) {
                            root.updateField(rowIndex, "y", value)
                        }
                    }

                    ComboBox {
                        visible: kind === "click"
                        model: [qsTr("左键"), qsTr("右键")]
                        currentIndex: button === "right" ? 1 : 0
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 76
                        Layout.preferredHeight: 26
                        onActivated: root.updateField(
                            rowIndex, "button", index === 1 ? "right" : "left")
                    }

                    CompactNumberField {
                        visible: kind !== "click"
                        objectName: "mouseMacroDuration_" + rowIndex
                        minValue: kind === "move" ? 16 : 1
                        maxValue: 60000
                        fieldValue: Number(duration_ms || (kind === "move" ? 200 : 500))
                        onValueCommitted: function(value) {
                            root.updateField(rowIndex, "duration_ms", value)
                        }
                    }
                    Label {
                        visible: kind !== "click"
                        text: qsTr("毫秒")
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                    }
                    Item { Layout.fillWidth: true }
                    Button {
                        text: "↑"
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 26
                        Layout.preferredHeight: 26
                        padding: 2
                        onClicked: root.moveStep(rowIndex, -1)
                    }
                    Button {
                        text: "↓"
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 26
                        Layout.preferredHeight: 26
                        padding: 2
                        onClicked: root.moveStep(rowIndex, 1)
                    }
                    Button {
                        text: qsTr("删除")
                        font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 12
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 26
                        padding: 2
                        onClicked: root.removeStep(rowIndex)
                    }
                }
            }
        }

        UiLabel {
            objectName: "mouseMacroNotice"
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: text.length > 0
            text: root.noticeText
            wrapMode: Text.WordWrap
        }

        UiLabel {
            objectName: "mouseMacroMessage"
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: text.length > 0
            text: root.errorText
            color: tokens ? tokens.errorColor : "#c62828"
            wrapMode: Text.WordWrap
        }
    }

    Component.onCompleted: savedMacros = SettingsController.savedMouseMacroActions()
    onAboutToShow: savedMacros = SettingsController.savedMouseMacroActions()

    onAccepted: {
        const name = String(root.actionName || "").trim()
        if (!name || name.length > 12) {
            errorText = qsTr("请填写操作名称，最多 12 个字符。")
            Qt.callLater(function() { root.open() })
            return
        }
        const text = SettingsController.mouseMacroTextFromJson(
            JSON.stringify(root.steps), name)
        if (!text) {
            errorText = qsTr("步骤不合法，请检查坐标与等待时间。")
            Qt.callLater(function() { root.open() })
            return
        }
        stepsAccepted(text)
    }
}
