// 「组合动作」编辑弹窗：用户把多个简单动作排成一列，按键时从上到下执行，
// 例如「启动应用 → 聚焦输入框」。拖动手柄的样式与语音键配置保持一致。
// SettingsController is a QML singleton - see main.qml.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import MoteDeckSettings 1.0

SettingsDialog {
    id: root
    objectName: "compositeActionDialog"
    title: qsTr("组合动作")
    titleNote: qsTr("按键时按从上到下的顺序执行。")
    preferredWidth: 540
    closeButtonObjectName: "compositeActionCloseButton"
    standardButtons: Dialog.Ok | Dialog.Cancel

    property var steps: []
    property string actionName: ""
    // 用户手动改过备注后，不再用鼠标路径名称覆盖它。
    property bool nameEdited: false
    // 已保存动作只在刚载入、尚未开始修改时可选；新建动作不显示该入口。
    property bool loadedFromSaved: false
    property bool editingStarted: false
    property var catalog: []
    // 后端目录来自编译后的 SettingsController；已安装实例如果比源码旧，
    // 这里兜底补齐引擎本来就支持的单一动作，避免「聚焦输入框」等项消失。
    readonly property var fallbackCatalog: [
        { kind: "focus_input", label: qsTr("聚焦输入框"), param: "none" },
        { kind: "quicker_uri", label: qsTr("Quicker 动作"), param: "uri" },
        { kind: "open_application", label: qsTr("启动应用"), param: "application" },
        { kind: "switch_to_application", label: qsTr("切换到指定应用"), param: "switch_application" },
        { kind: "close_application", label: qsTr("关闭应用"), param: "close" },
        { kind: "key_combo", label: qsTr("快捷键"), param: "hotkey" },
        { kind: "mouse_macro", label: qsTr("录制鼠标路径"), param: "mouse_macro" },
        { kind: "open_chrome", label: qsTr("打开 Chrome"), param: "none" },
        { kind: "open_edge", label: qsTr("打开 Edge"), param: "none" },
        { kind: "open_wechat", label: qsTr("打开微信"), param: "none" },
        { kind: "open_wecom", label: qsTr("打开企业微信"), param: "none" },
        { kind: "open_slack", label: qsTr("打开 Slack"), param: "none" },
        { kind: "open_codex", label: qsTr("打开 Codex"), param: "none" },
        { kind: "open_claude", label: qsTr("打开 Claude"), param: "none" },
        { kind: "open_cmux", label: qsTr("打开 cmux 终端"), param: "none" },
        { kind: "open_cursor", label: qsTr("打开 Cursor"), param: "none" },
        { kind: "open_zed", label: qsTr("打开 Zed"), param: "none" },
        { kind: "open_netease_music", label: qsTr("打开网易云音乐"), param: "none" },
        { kind: "open_remote_mic", label: qsTr("打开 MoteDeck"), param: "none" },
        { kind: "app_switcher", label: qsTr("应用切换"), param: "none" },
        { kind: "context_menu", label: qsTr("右键菜单"), param: "none" },
        { kind: "system_volume_up", label: qsTr("系统音量 +"), param: "none" },
        { kind: "system_volume_down", label: qsTr("系统音量 −"), param: "none" },
        { kind: "system_volume_mute", label: qsTr("系统静音"), param: "none" },
        { kind: "play_pause", label: qsTr("播放 / 暂停"), param: "none" },
        { kind: "show_desktop", label: qsTr("显示桌面"), param: "none" },
        { kind: "escape", label: "Escape", param: "none" },
        { kind: "return", label: qsTr("回车"), param: "none" },
        { kind: "delete_backward", label: qsTr("退格"), param: "none" },
        { kind: "arrow_up", label: qsTr("方向上"), param: "none" },
        { kind: "arrow_down", label: qsTr("方向下"), param: "none" },
        { kind: "arrow_left", label: qsTr("方向左"), param: "none" },
        { kind: "arrow_right", label: qsTr("方向右"), param: "none" },
        { kind: "mouse_left_click", label: qsTr("鼠标左键单击"), param: "none" },
        { kind: "mouse_right_click", label: qsTr("鼠标右键单击"), param: "none" },
        { kind: "mouse_middle_click", label: qsTr("鼠标中键单击"), param: "none" }
    ]
    property var savedActions: []
    property string errorText: ""
    property bool keepError: false
    readonly property int maxSteps: 20
    readonly property int stepRowHeight: 64
    // 拖动排序：正在拖的行、落点行，以及行高（其它行按它让位）。
    property int dragFrom: -1
    property int dragTarget: -1
    property real dragRowHeight: 0
    // 「启动应用」步骤用三级弹窗选程序，不在这里手填路径。
    property int pendingAppIndex: -1
    // 「切换到指定应用」同样从运行中的程序里选，但保留应用族身份和放映提示。
    property int pendingSwitchIndex: -1
    // 「聚焦输入框」步骤复用聚焦输入框配置弹窗（三级弹窗）。
    property int pendingFocusIndex: -1
    // 「关闭应用」步骤复用关闭应用弹窗（三级弹窗）。
    property int pendingCloseIndex: -1
    // 「录制鼠标路径」步骤复用鼠标宏编辑弹窗（三级弹窗）。
    property int pendingMouseMacroIndex: -1
    readonly property var catalogLabels: {
        const labels = []
        for (let i = 0; i < catalog.length; ++i)
            labels.push(String(catalog[i].label || ""))
        return labels
    }

    signal stepsAccepted(string text)
    signal applicationPickRequested()
    signal switchApplicationPickRequested()
    signal focusConfigRequested()
    signal closeConfigRequested()
    signal mouseMacroConfigRequested()

    function normalizeCatalog(backendRows) {
        const seen = {}
        const merged = []
        function add(row) {
            const kind = String(row && row.kind || "")
            if (!kind || seen[kind])
                return
            seen[kind] = true
            merged.push({
                kind: kind,
                label: String(row.label || kind),
                param: String(row.param || "none")
            })
        }
        // 聚焦输入框放最前面：任何单一动作都能在组合动作里调用，
        // 即使碰到旧后端目录也不会把它藏到最后。
        add(root.fallbackCatalog[0])
        for (let i = 0; i < backendRows.length; ++i)
            add(backendRows[i])
        for (let i = 1; i < root.fallbackCatalog.length; ++i)
            add(root.fallbackCatalog[i])
        return merged
    }

    Component.onCompleted: {
        catalog = normalizeCatalog(SettingsController.compositeStepCatalog())
        savedActions = SettingsController.savedCompositeActions()
    }

    function entryFor(kind) {
        for (let i = 0; i < catalog.length; ++i) {
            if (String(catalog[i].kind) === String(kind))
                return catalog[i]
        }
        return null
    }

    function openFor(text) {
        errorText = ""
        keepError = false
        const parsed = []
        let raw = []
        let firstMouseName = ""
        try {
            raw = JSON.parse(SettingsController.compositeStepsJson(String(text || "")))
        } catch (error) {
            raw = []
        }
        if (Array.isArray(raw)) {
            for (let i = 0; i < raw.length; ++i) {
                const item = raw[i] || {}
                if (item.kind === "mouse_macro" && !firstMouseName)
                    firstMouseName = String(item.mouse_name || "")
                const entry = entryFor(String(item.kind || ""))
                if (!entry)
                    continue
                parsed.push({
                    kind: String(entry.kind),
                    label: String(entry.label),
                    param: String(entry.param),
                    target: String(item.target || ""),
                    switchName: String(item.label || ""),
                    switchHint: String(item.switch_hint || ""),
                    closeMode: String(item.close_mode || ""),
                    uri: String(item.uri || ""),
                    hotkey: Array.isArray(item.keys) ? item.keys.join("+") : "",
                    // 聚焦输入框的完整配置（方式与学习数据）原样带走。
                    focusPayload: JSON.stringify({
                        mode: String(item.focus_mode || "auto"),
                        signature: String(item.focus_signature || ""),
                        keys: Array.isArray(item.focus_keys) ? item.focus_keys : [],
                        point: Array.isArray(item.focus_point) ? item.focus_point : []
                    }),
                    // 鼠标路径用控制器还原成带名称的一行配置文本。
                    mouseText: item.kind === "mouse_macro"
                        ? SettingsController.mouseMacroTextFromActionJson(
                            JSON.stringify(item)) : ""
                })
            }
        }
        steps = parsed
        const storedName = SettingsController.compositeNameForText(String(text || ""))
        actionName = storedName || firstMouseName
        nameEdited = false
        loadedFromSaved = steps.length > 0
        editingStarted = false
        addCombo.currentIndex = 0
        // 底部选择器跟随当前载入的动作；新建时不保留上一次的选择。
        footerSavedCombo.currentIndex = -1
        for (let i = 0; i < root.savedActions.length; ++i) {
            if (String(root.savedActions[i].text || "") === String(text || "")) {
                footerSavedCombo.currentIndex = i
                break
            }
        }
        open()
    }

    function addStep(kind) {
        if (steps.length >= maxSteps)
            return
        const entry = entryFor(kind)
        if (!entry)
            return
        editingStarted = true
        const next = steps.slice()
        next.push({
            kind: String(entry.kind),
            label: String(entry.label),
            param: String(entry.param),
            target: "",
            switchName: "",
            switchHint: "",
            closeMode: "",
            uri: "",
            hotkey: "",
            focusPayload: '{"mode":"auto"}',
            mouseText: ""
        })
        steps = next
        errorText = ""
    }

    function removeStep(index) {
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        const next = steps.slice()
        next.splice(index, 1)
        steps = next
        errorText = ""
    }

    function moveStep(index, delta) {
        const target = index + delta
        if (index < 0 || target < 0 || target >= steps.length)
            return
        editingStarted = true
        const next = steps.slice()
        const moved = next.splice(index, 1)[0]
        next.splice(target, 0, moved)
        steps = next
    }

    function finishDrag() {
        const from = dragFrom
        const target = dragTarget
        dragFrom = -1
        dragTarget = -1
        dragRowHeight = 0
        if (from < 0 || target < 0 || target === from)
            return
        // 延后重建列表，避免在拖动把手自己的信号里销毁它。
        Qt.callLater(function() { root.moveStep(from, target - from) })
    }

    function updateField(index, key, value) {
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index][key] = value
        errorText = ""
    }

    function focusValue(payloadJson) {
        let data = { mode: "auto" }
        try {
            data = JSON.parse(String(payloadJson || ""))
        } catch (error) {
            data = { mode: "auto" }
        }
        const mode = String(data.mode || "auto")
        if (mode === "element")
            return qsTr("学习输入框")
        if (mode === "shortcut")
            return qsTr("快捷键 %1").arg((data.keys || []).join("+"))
        if (mode === "point") {
            const point = Array.isArray(data.point) ? data.point : [0.5, 0.5]
            return qsTr("记录位置 %1% / %2%")
                .arg(Math.round(Number(point[0]) * 100))
                .arg(Math.round(Number(point[1]) * 100))
        }
        return qsTr("自动选择")
    }

    function requestFocusConfig(index) {
        if (index < 0 || index >= steps.length)
            return
        pendingFocusIndex = index
        focusConfigRequested()
    }

    function pendingFocusPayload() {
        if (pendingFocusIndex < 0 || pendingFocusIndex >= steps.length)
            return '{"mode":"auto"}'
        return String(steps[pendingFocusIndex].focusPayload || '{"mode":"auto"}')
    }

    function setFocusConfig(payloadJson) {
        const index = pendingFocusIndex
        pendingFocusIndex = -1
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index].focusPayload = String(payloadJson || '{"mode":"auto"}')
        steps = steps.slice()
        errorText = ""
    }

    function requestApplication(index) {
        if (index < 0 || index >= steps.length)
            return
        pendingAppIndex = index
        applicationPickRequested()
    }

    function pendingApplicationTarget() {
        if (pendingAppIndex < 0 || pendingAppIndex >= steps.length)
            return ""
        return String(steps[pendingAppIndex].target || "")
    }

    function setApplicationTarget(target) {
        const index = pendingAppIndex
        pendingAppIndex = -1
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index].target = String(target || "")
        steps = steps.slice()
        errorText = ""
    }

    function switchValue(target, name, hint) {
        const value = String(target || "").trim()
        return value.length > 0
            ? SettingsController.switchApplicationText(value, name, hint)
            : qsTr("未选择应用")
    }

    function requestSwitchApplication(index) {
        if (index < 0 || index >= steps.length)
            return
        pendingSwitchIndex = index
        switchApplicationPickRequested()
    }

    function pendingSwitchTarget() {
        if (pendingSwitchIndex < 0 || pendingSwitchIndex >= steps.length)
            return ""
        return String(steps[pendingSwitchIndex].target || "")
    }

    function setSwitchConfig(target, name, hint) {
        const index = pendingSwitchIndex
        pendingSwitchIndex = -1
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index].target = String(target || "")
        steps[index].switchName = String(name || "")
        steps[index].switchHint = String(hint || "")
        steps = steps.slice()
        errorText = ""
    }

    function closeValue(closeMode, target) {
        const mode = String(closeMode || "")
        if (mode.length === 0)
            return qsTr("未选择关闭方式")
        return SettingsController.closeApplicationText(mode, String(target || ""))
    }

    function requestCloseConfig(index) {
        if (index < 0 || index >= steps.length)
            return
        pendingCloseIndex = index
        closeConfigRequested()
    }

    function pendingCloseTarget() {
        if (pendingCloseIndex < 0 || pendingCloseIndex >= steps.length)
            return ""
        return String(steps[pendingCloseIndex].target || "")
    }

    function setCloseConfig(mode, target) {
        const index = pendingCloseIndex
        pendingCloseIndex = -1
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index].closeMode = String(mode || "")
        steps[index].target = String(target === undefined ? "" : target || "")
        steps = steps.slice()
        errorText = ""
    }

    function mouseValue(text) {
        const value = String(text || "").trim()
        return value.length > 0
            ? SettingsController.mouseMacroCardText(value)
            : qsTr("未录制鼠标路径")
    }

    function requestMouseMacroConfig(index) {
        if (index < 0 || index >= steps.length)
            return
        pendingMouseMacroIndex = index
        mouseMacroConfigRequested()
    }

    function pendingMouseMacroText() {
        if (pendingMouseMacroIndex < 0 || pendingMouseMacroIndex >= steps.length)
            return ""
        return String(steps[pendingMouseMacroIndex].mouseText || "")
    }

    function setMouseMacroConfig(text) {
        const index = pendingMouseMacroIndex
        pendingMouseMacroIndex = -1
        if (index < 0 || index >= steps.length)
            return
        editingStarted = true
        steps[index].mouseText = String(text || "")
        steps = steps.slice()
        errorText = ""
    }

    function commit() {
        if (steps.length === 0) {
            errorText = qsTr("请先添加至少一个动作")
            return false
        }
        const payload = []
        let firstMouseName = ""
        for (let i = 0; i < steps.length; ++i) {
            const step = steps[i]
            const item = { kind: String(step.kind) }
            if (step.kind === "focus_input") {
                let data = { mode: "auto" }
                try {
                    data = JSON.parse(String(step.focusPayload || ""))
                } catch (error) {
                    data = { mode: "auto" }
                }
                const mode = String(data.mode || "auto")
                item.focus_mode = mode
                if (mode === "element") {
                    if (String(data.signature || "").length === 0) {
                        errorText = qsTr("第 %1 步的聚焦输入框还没学习，请点「配置」").arg(i + 1)
                        return false
                    }
                    item.focus_signature = String(data.signature)
                } else if (mode === "shortcut") {
                    const keys = Array.isArray(data.keys) ? data.keys : []
                    if (keys.length === 0) {
                        errorText = qsTr("第 %1 步的聚焦输入框还没填快捷键").arg(i + 1)
                        return false
                    }
                    item.focus_keys = keys
                } else if (mode === "point") {
                    item.focus_point = Array.isArray(data.point)
                        ? data.point : [0.5, 0.5]
                }
            } else if (step.kind === "mouse_macro") {
                const text = String(step.mouseText || "").trim()
                if (!SettingsController.isMouseMacroText(text)) {
                    errorText = qsTr("第 %1 步还没录制鼠标路径，请点「录制」").arg(i + 1)
                    return false
                }
                let rawSteps = []
                try {
                    rawSteps = JSON.parse(SettingsController.mouseMacroStepsJson(text))
                } catch (error) {
                    rawSteps = []
                }
                if (!Array.isArray(rawSteps) || rawSteps.length === 0) {
                    errorText = qsTr("第 %1 步的鼠标路径已失效，请重新录制").arg(i + 1)
                    return false
                }
                item.mouse_steps = rawSteps
                const mouseName = SettingsController.mouseMacroNameForText(text)
                if (mouseName.length > 0)
                    item.mouse_name = mouseName
                if (!firstMouseName && mouseName.length > 0)
                    firstMouseName = mouseName
            } else if (step.param === "switch_application") {
                const target = String(step.target || "").trim()
                if (target.length === 0) {
                    errorText = qsTr("第 %1 步还没选择要切换到的应用程序").arg(i + 1)
                    return false
                }
                // 用同一个显示文本编解码器校验并登记身份，避免组合动作里
                // 只留下裸进程名而丢掉放映中提示或应用族显示名。
                const switchText = SettingsController.switchApplicationText(
                    target, step.switchName, step.switchHint)
                if (!SettingsController.isSwitchApplicationText(switchText)) {
                    errorText = qsTr("第 %1 步的切换目标无效，请重新选择").arg(i + 1)
                    return false
                }
                item.target = SettingsController.switchApplicationTarget(switchText)
                const switchLabel = String(step.switchName || "").trim()
                if (switchLabel.length > 0)
                    item.label = switchLabel
                const switchHint = SettingsController.switchApplicationHint(switchText)
                if (switchHint.length > 0)
                    item.switch_hint = switchHint
            } else if (step.param === "application") {
                const target = String(step.target || "").trim()
                if (target.length === 0) {
                    errorText = qsTr("第 %1 步还没填要启动的程序").arg(i + 1)
                    return false
                }
                item.target = target
            } else if (step.param === "close") {
                const mode = String(step.closeMode || "")
                if (mode.length === 0) {
                    errorText = qsTr("第 %1 步还没选择关闭方式，请点「选择」").arg(i + 1)
                    return false
                }
                item.close_mode = mode
                if (mode === "specified") {
                    const target = String(step.target || "").trim()
                    if (target.length === 0) {
                        errorText = qsTr("第 %1 步还没选择要关闭的程序").arg(i + 1)
                        return false
                    }
                    item.target = target
                }
            } else if (step.param === "uri") {
                const uri = String(step.uri || "").trim()
                if (uri.length === 0) {
                    errorText = qsTr("第 %1 步还没填 Quicker 动作地址").arg(i + 1)
                    return false
                }
                item.uri = uri
            } else if (step.param === "hotkey") {
                const tokens = String(step.hotkey || "").split("+")
                    .map(function(token) { return token.trim().toLowerCase() })
                    .filter(function(token) { return token.length > 0 })
                if (tokens.length === 0) {
                    errorText = qsTr("第 %1 步还没填快捷键").arg(i + 1)
                    return false
                }
                item.keys = tokens
            }
            payload.push(item)
        }
        const typedName = String(root.actionName || "").trim()
        const name = nameEdited ? typedName : (typedName || firstMouseName)
        if (name.length > 12) {
            errorText = qsTr("备注最多 12 个字符")
            return false
        }
        const text = SettingsController.compositeActionTextFromJson(
            JSON.stringify(payload), name)
        if (text.length === 0) {
            errorText = qsTr("组合动作里有不支持的步骤，请检查后重试")
            return false
        }
        errorText = ""
        root.stepsAccepted(text)
        return true
    }

    onAboutToShow: {
        if (!keepError)
            errorText = ""
        keepError = false
        dragFrom = -1
        dragTarget = -1
        dragRowHeight = 0
        pendingAppIndex = -1
        pendingSwitchIndex = -1
        pendingCloseIndex = -1
        pendingMouseMacroIndex = -1
        savedActions = SettingsController.savedCompositeActions()
    }
    onAccepted: {
        if (!root.commit()) {
            keepError = true
            Qt.callLater(function() { root.open() })
        }
    }

    // 底部红框位置：常驻“选择已保存的动作”，选择后把动作载入上方编辑区。
    footer: Item {
        implicitHeight: Math.max(
            36, footerRow.implicitHeight + root.tokens.dialogFooterGap
                + root.bottomPadding)
        RowLayout {
            id: footerRow
            anchors.fill: parent
            anchors.leftMargin: root.leftPadding
            anchors.rightMargin: root.rightPadding
            anchors.topMargin: root.tokens.dialogFooterGap
            anchors.bottomMargin: root.bottomPadding
            spacing: root.tokens.spacingSmall

            UiLabel {
                objectName: "compositeSavedLabel"
                tokens: root.tokens
                kind: bodyKind
                Layout.preferredWidth: 128
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("选择已保存的动作")
                elide: Text.ElideNone
                verticalAlignment: Text.AlignVCenter
            }

            ComboBox {
                id: footerSavedCombo
                objectName: "compositeSavedActionCombo"
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                enabled: root.savedActions.length > 0
                model: root.savedActions
                textRole: "name"
                currentIndex: -1
                contentItem: Text {
                    text: footerSavedCombo.currentIndex >= 0
                        ? footerSavedCombo.currentText : qsTr("未选择")
                    color: footerSavedCombo.currentIndex >= 0
                        ? root.tokens.textPrimary : root.tokens.textSecondary
                    font.family: root.tokens.fontFamily
                    font.pixelSize: root.tokens.fontSizeControl
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                background: Rectangle {
                    radius: root.tokens.cornerRadiusControl
                    color: root.tokens.fieldBackground
                    border.width: root.tokens.hairlineWidth
                    border.color: footerSavedCombo.activeFocus
                        ? root.tokens.accent : root.tokens.border
                }
                onActivated: function(index) {
                    const item = root.savedActions[index]
                    if (item && item.text)
                        root.openFor(item.text)
                }
            }

            DialogButtonBox {
                id: footerButtons
                objectName: "compositeFooterButtons"
                standardButtons: root.standardButtons
                alignment: Qt.AlignRight
                spacing: root.tokens.spacingSmall
                background: Item {}
                // 自定义 footer 不会自动接到 Dialog 的 accept/reject：
                // 必须显式转发，否则点“取消”关不掉弹窗。
                onAccepted: root.accept()
                onRejected: root.reject()
                function translateButtons() {
                    const ok = standardButton(Dialog.Ok)
                    const cancel = standardButton(Dialog.Cancel)
                    if (ok) ok.text = qsTr("确定")
                    if (cancel) cancel.text = qsTr("取消")
                }
                Component.onCompleted: translateButtons()
                onStandardButtonsChanged: Qt.callLater(translateButtons)
                delegate: CompactButton {
                    tokens: root.tokens
                    compactMinimumWidth: root.tokens.buttonWidth4Chars
                }
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: root.tokens.spacingLarge

        UiLabel {
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: qsTr("可以添加多个动作，拖动每行右侧的把手调整顺序。启动应用后会自动留出窗口打开的时间。")
        }

        // 载入已保存动作后，上方只保留状态提示；真正的“选择已保存的动作”
        // 常驻在底部红框位置，避免两处都能选造成混淆。
        Rectangle {
            Layout.fillWidth: true
            visible: root.loadedFromSaved && !root.editingStarted
            implicitHeight: savedStatusRow.implicitHeight + 16
            radius: root.tokens ? root.tokens.cornerRadiusCard : 8
            color: root.tokens ? root.tokens.surfaceMuted : "#f5f5f5"
            border.width: 1
            border.color: root.tokens ? root.tokens.border : "#cccccc"
            RowLayout {
                id: savedStatusRow
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6
                UiLabel {
                    objectName: "compositeSavedHeader"
                    tokens: root.tokens
                    kind: noteKind
                    Layout.fillWidth: true
                    font.pixelSize: root.tokens
                        ? root.tokens.fontSizeSmall : 11
                    color: root.tokens ? root.tokens.textSecondary : "#666666"
                    text: qsTr("已载入已保存的动作「%1」，可修改后确定或直接确定。").arg(
                        String(root.actionName || "").length > 0
                            ? root.actionName : qsTr("未命名"))
                    wrapMode: Text.WordWrap
                }
            }
        }

        // 新建/编辑区是主操作：用强调色边框和标题与上面的次要入口分开。
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: editorColumn.implicitHeight + 20
            radius: root.tokens ? root.tokens.cornerRadiusCard : 8
            color: root.tokens ? root.tokens.accentSoft : "#eef3ff"
            border.width: 1
            border.color: root.tokens ? root.tokens.accent : "#5b8cff"
            ColumnLayout {
                id: editorColumn
                anchors.fill: parent
                anchors.margins: 10
                spacing: 8
                UiLabel {
                    objectName: "compositeEditorHeader"
                    tokens: root.tokens
                    kind: sectionTitleKind
                    Layout.fillWidth: true
                    text: root.loadedFromSaved
                        ? qsTr("编辑已保存的组合动作")
                        : qsTr("创建新的组合动作")
                }
                RowLayout {
            Layout.fillWidth: true
            spacing: 6
            UiLabel {
                tokens: root.tokens
                kind: bodyKind
                text: qsTr("名称 / 备注")
            }
            TextField {
                objectName: "compositeNameField"
                Layout.fillWidth: true
                placeholderText: qsTr("必填，最多 12 个字符；新建动作在这里命名")
                maximumLength: 12
                text: root.actionName
                font.family: root.tokens ? root.tokens.fontFamily : "Microsoft YaHei UI"
                font.pixelSize: root.tokens ? root.tokens.fontSizeControl : 13
                onTextEdited: {
                    root.actionName = text
                    root.nameEdited = true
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

        ScrollView {
            id: stepScroll
            objectName: "compositeStepList"
            Layout.fillWidth: true
            Layout.preferredHeight: 220
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AsNeeded

            Item {
                id: stepHost
                width: stepScroll.availableWidth
                implicitHeight: stepColumn.implicitHeight
                height: implicitHeight

                ColumnLayout {
                    id: stepColumn
                    objectName: "compositeStepColumn"
                    width: stepHost.width
                    spacing: root.tokens.spacingSmall

                    Repeater {
                        id: stepRepeater
                        model: root.steps
                        delegate: Rectangle {
                            id: stepRow
                            required property var modelData
                            required property int index

                            property real dragOffset: 0
                            readonly property bool dragging: root.dragFrom === index
                            // 拖动时其它行实时让位，落点那一格空出来当占位符。
                            readonly property real shiftOffset: {
                                if (root.dragFrom < 0 || dragging)
                                    return 0
                                const from = root.dragFrom
                                const to = root.dragTarget
                                if (from < 0 || to < 0)
                                    return 0
                                if (from < to && index > from && index <= to)
                                    return -root.dragRowHeight
                                if (from > to && index >= to && index < from)
                                    return root.dragRowHeight
                                return 0
                            }

                            Layout.fillWidth: true
                            implicitHeight: root.stepRowHeight
                            radius: root.tokens.cornerRadiusControl
                            color: root.tokens.surface
                            z: dragging ? 1 : 0
                            transform: Translate {
                                y: stepRow.dragging
                                    ? stepRow.dragOffset : stepRow.shiftOffset
                                Behavior on y {
                                    enabled: !stepRow.dragging
                                    NumberAnimation {
                                        duration: 140
                                        easing.type: Easing.OutCubic
                                    }
                                }
                            }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 8
                                spacing: root.tokens.spacingSmall

                                UiLabel {
                                    tokens: root.tokens
                                    kind: noteKind
                                    Layout.preferredWidth: 18
                                    text: String(stepRow.index + 1)
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    Layout.fillHeight: false
                                    Layout.alignment: Qt.AlignVCenter
                                    spacing: 2
                                    UiLabel {
                                        tokens: root.tokens
                                        kind: bodyKind
                                        Layout.fillWidth: true
                                        text: String(stepRow.modelData.label)
                                        elide: Text.ElideRight
                                    }
                                    // 启动应用：显示已选程序，点右侧「选择」开三级弹窗。
                                    UiLabel {
                                        visible: stepRow.modelData.param === "application"
                                        tokens: root.tokens
                                        kind: noteKind
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        elide: Text.ElideMiddle
                                        color: String(stepRow.modelData.target || "").length > 0
                                            ? root.tokens.textSecondary
                                            : root.tokens.textTertiary
                                        text: String(stepRow.modelData.target || "").length > 0
                                            ? String(stepRow.modelData.target)
                                            : qsTr("未选择应用")
                                    }
                                    // 切换到指定应用：显示应用族身份与放映中提示。
                                    UiLabel {
                                        visible: stepRow.modelData.param === "switch_application"
                                        tokens: root.tokens
                                        kind: noteKind
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        elide: Text.ElideMiddle
                                        color: String(stepRow.modelData.target || "").length > 0
                                            ? root.tokens.textSecondary
                                            : root.tokens.textTertiary
                                        text: root.switchValue(
                                            stepRow.modelData.target,
                                            stepRow.modelData.switchName,
                                            stepRow.modelData.switchHint)
                                    }
                                    // 聚焦输入框：显示当前方式，点右侧「配置」开三级弹窗。
                                    UiLabel {
                                        visible: stepRow.modelData.kind === "focus_input"
                                        tokens: root.tokens
                                        kind: noteKind
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        elide: Text.ElideRight
                                        text: root.focusValue(
                                            stepRow.modelData.focusPayload)
                                    }
                                    // 录制鼠标路径：显示操作名称，点右侧「录制」开三级弹窗。
                                    UiLabel {
                                        visible: stepRow.modelData.param === "mouse_macro"
                                        tokens: root.tokens
                                        kind: noteKind
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        elide: Text.ElideRight
                                        color: String(stepRow.modelData.mouseText || "").length > 0
                                            ? root.tokens.textSecondary
                                            : root.tokens.textTertiary
                                        text: root.mouseValue(stepRow.modelData.mouseText)
                                    }
                                    // 关闭应用：显示关闭方式 / 目标，点右侧「选择」开三级弹窗。
                                    UiLabel {
                                        visible: stepRow.modelData.param === "close"
                                        tokens: root.tokens
                                        kind: noteKind
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        elide: Text.ElideMiddle
                                        color: String(stepRow.modelData.closeMode || "").length > 0
                                            ? root.tokens.textSecondary
                                            : root.tokens.textTertiary
                                        text: root.closeValue(
                                            stepRow.modelData.closeMode,
                                            stepRow.modelData.target)
                                    }
                                    // Quicker 动作：填引擎接受的 quicker:runaction: 地址。
                                    CompactTextField {
                                        visible: stepRow.modelData.param === "uri"
                                        Layout.fillWidth: true
                                        tokens: root.tokens
                                        maximumLength: 2048
                                        placeholderText: qsTr("quicker:runaction:动作ID或名称")
                                        Component.onCompleted: {
                                            text = String(stepRow.modelData.uri || "")
                                        }
                                        onTextEdited: root.updateField(
                                            stepRow.index, "uri", text)
                                    }
                                    // 快捷键：仍然手填（例如 ctrl+shift+a）。
                                    CompactTextField {
                                        visible: stepRow.modelData.param === "hotkey"
                                        Layout.fillWidth: true
                                        tokens: root.tokens
                                        maximumLength: 64
                                        placeholderText: qsTr("输入快捷键，例如 ctrl+shift+a")
                                        Component.onCompleted: {
                                            text = String(stepRow.modelData.hotkey || "")
                                        }
                                        onTextEdited: root.updateField(
                                            stepRow.index, "hotkey", text)
                                    }
                                }
                                CompactButton {
                                    visible: stepRow.modelData.param === "application"
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 56
                                    text: qsTr("选择")
                                    onClicked: root.requestApplication(stepRow.index)
                                }
                                CompactButton {
                                    objectName: "compositeSwitchApplicationButton"
                                    visible: stepRow.modelData.param === "switch_application"
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 56
                                    text: qsTr("选择")
                                    onClicked: root.requestSwitchApplication(stepRow.index)
                                }
                                CompactButton {
                                    visible: stepRow.modelData.param === "close"
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 56
                                    text: qsTr("选择")
                                    onClicked: root.requestCloseConfig(stepRow.index)
                                }
                                CompactButton {
                                    visible: stepRow.modelData.kind === "focus_input"
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 56
                                    text: qsTr("配置")
                                    onClicked: root.requestFocusConfig(stepRow.index)
                                }
                                CompactButton {
                                    objectName: "compositeMouseMacroButton"
                                    visible: stepRow.modelData.param === "mouse_macro"
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 56
                                    text: String(stepRow.modelData.mouseText || "").length > 0
                                        ? qsTr("编辑") : qsTr("录制")
                                    onClicked: root.requestMouseMacroConfig(stepRow.index)
                                }
                                // 拖动排序把手：按住上下拖动，其它行让位，
                                // 落点露出占位符，松手后落到新位置。
                                Item {
                                    Layout.preferredWidth: 28
                                    Layout.preferredHeight: 28
                                    Layout.alignment: Qt.AlignVCenter
                                    HoverHandler {
                                        id: dragHover
                                        cursorShape: Qt.OpenHandCursor
                                    }
                                    Rectangle {
                                        anchors.fill: parent
                                        radius: root.tokens.cornerRadiusControl
                                        color: dragHover.hovered
                                            ? root.tokens.buttonHover : "transparent"
                                    }
                                    SvgIcon {
                                        anchors.centerIn: parent
                                        name: "dragHandle"
                                        size: 16
                                        strokeWidth: 2
                                        color: stepRow.dragging || dragHover.hovered
                                            ? root.tokens.textPrimary
                                            : root.tokens.textSecondary
                                    }
                                    DragHandler {
                                        id: dragHandler
                                        target: null
                                        xAxis.enabled: false
                                        cursorShape: Qt.OpenHandCursor
                                        onActiveChanged: {
                                            if (active) {
                                                root.dragFrom = stepRow.index
                                                root.dragRowHeight = stepRow.height
                                                root.dragTarget = stepRow.index
                                                stepRow.dragOffset = 0
                                                return
                                            }
                                            root.finishDrag()
                                        }
                                        onTranslationChanged: {
                                            if (!active)
                                                return
                                            stepRow.dragOffset = translation.y
                                            // 落点取中心点最近的兄弟行。
                                            const center = stepRow.y
                                                + stepRow.height / 2 + translation.y
                                            let best = -1
                                            let bestDistance = Infinity
                                            for (let i = 0; i < stepRepeater.count; ++i) {
                                                const item = stepRepeater.itemAt(i)
                                                if (!item)
                                                    continue
                                                const distance = Math.abs(
                                                    center - (item.y + item.height / 2))
                                                if (distance < bestDistance) {
                                                    bestDistance = distance
                                                    best = i
                                                }
                                            }
                                            if (best >= 0)
                                                root.dragTarget = best
                                        }
                                    }
                                }
                                CompactButton {
                                    tokens: root.tokens
                                    flat: true
                                    compactMinimumWidth: 26
                                    text: qsTr("✕")
                                    onClicked: root.removeStep(stepRow.index)
                                }
                            }

                            // 拖动时描一圈深色边框，单独一层避免被内容压住。
                            Rectangle {
                                anchors.fill: parent
                                visible: stepRow.dragging
                                radius: stepRow.radius
                                color: "transparent"
                                border.width: 1
                                border.color: root.tokens.textPrimary
                                z: 100
                            }
                        }
                    }
                }

                // 拖动落点的占位符：其它行让开的位置画一块浅色空位，
                // 松手就落在这一格，拖动过程中能马上看到结果。
                Rectangle {
                    objectName: "compositeStepDropPlaceholder"
                    visible: root.dragFrom >= 0
                    readonly property var fromRow: stepRepeater.itemAt(
                        Math.max(0, root.dragFrom))
                    readonly property var toRow: stepRepeater.itemAt(
                        Math.max(0, root.dragTarget))
                    z: -1
                    x: 0
                    width: stepColumn.width
                    height: fromRow ? fromRow.height : 0
                    radius: root.tokens.cornerRadiusControl
                    color: root.tokens.surfaceMuted
                    border.width: 1
                    border.color: root.tokens.borderStrong
                    opacity: 0.6
                    // 往下拖时落点在目标行的下方，往上拖时在目标行的上方。
                    y: {
                        if (!toRow)
                            return 0
                        if (root.dragFrom < root.dragTarget)
                            return toRow.y + toRow.height - height
                        return toRow.y
                    }
                    Behavior on y {
                        NumberAnimation {
                            duration: 140
                            easing.type: Easing.OutCubic
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: root.tokens.spacingSmall
            SelectionComboBox {
                id: addCombo
                objectName: "compositeStepKindCombo"
                tokens: root.tokens
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                model: root.catalogLabels
                enabled: root.steps.length < root.maxSteps
            }
            CompactButton {
                objectName: "compositeAddStepButton"
                tokens: root.tokens
                compactMinimumWidth: root.tokens.buttonWidth4Chars
                text: qsTr("添加")
                enabled: root.steps.length < root.maxSteps
                onClicked: {
                    if (addCombo.currentIndex < 0 || addCombo.currentIndex >= root.catalog.length)
                        return
                    root.addStep(root.catalog[addCombo.currentIndex].kind)
                }
            }
            UiLabel {
                tokens: root.tokens
                kind: noteKind
                text: root.steps.length + " / " + root.maxSteps
            }
                }
        }
        }

        UiLabel {
            objectName: "compositeActionMessage"
            tokens: root.tokens
            kind: noteKind
            Layout.fillWidth: true
            visible: text.length > 0
            text: root.errorText
            color: root.tokens.errorColor
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }
    }
}
