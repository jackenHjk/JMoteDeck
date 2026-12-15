import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import MoteDeckSettings 1.0

// 一台电脑多只遥控：每只遥控对应一个用户，按键映射与语音设置各自独立保存。
Item {
    id: root

    property var tokens
    property var backTabTarget: null
    property var tabTarget: null
    property string feedbackText: ""
    // 切换用户是异步的：失败原因此前只写在选择设备弹窗里，用户页看不到。
    property bool pendingUserSwitch: false
    property string pendingUserKey: ""
    property string pendingUserLabel: ""
    property string pendingImportPath: ""
    property var pendingSourceUser: ({})

    function shortUserName(info) {
        if (!info)
            return qsTr("未知用户")
        const name = String(info.name || "").trim()
        if (name.length > 0)
            return name
        return String(info.key || "").slice(0, 8) || qsTr("未知用户")
    }

    readonly property var firstFocusItem: autoSwitch
    readonly property var lastFocusItem: autoSwitchRow.switchControl

    SettingsDialog {
        id: recaptureConfirmDialog
        objectName: "recaptureUserConfirmDialog"
        tokens: root.tokens
        preferredWidth: 420
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        title: qsTr("保存当前配置到该用户？")
        property string pendingKey: ""
        property string pendingLabel: ""
        onAccepted: {
            const label = pendingLabel
            const saved = SettingsController.recaptureRemoteUserSettings(
                pendingKey)
            if (!saved) {
                root.feedbackText = qsTr("保存失败，请重试。")
                return
            }
            // 这里的“保存配置”和遥控器设备列表的“待重新读取”是两件事：
            // 保存成功后顺手刷新一次已配对设备，状态提示才会跟着消失。
            SettingsController.refreshRemoteDevices()
            root.feedbackText = qsTr("已把当前按键和语音配置保存到「%1」，正在重新读取设备列表。").arg(label)
        }
        contentItem: UiLabel {
            tokens: root.tokens
            kind: bodyKind
            wrapMode: Text.WordWrap
            text: qsTr("会用当前软件里的按键映射和语音设置覆盖「%1」已保存的方案；其它用户不受影响。继续吗？").arg(
                recaptureConfirmDialog.pendingLabel)
        }
    }

    SettingsDialog {
        id: userImportConfirmDialog
        objectName: "userImportConfirmDialog"
        tokens: root.tokens
        preferredWidth: 440
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        title: qsTr("导入其他用户的配置？")
        onAccepted: {
            const result = SettingsController.importUserConfiguration(
                root.pendingUserKey, root.pendingImportPath, true)
            root.feedbackText = result.message
        }
        contentItem: UiLabel {
            tokens: root.tokens
            kind: bodyKind
            wrapMode: Text.WordWrap
            text: qsTr("这份配置来自「%1」，要作为「%2」的默认按键和语音方案吗？原方案会被覆盖。").arg(
                root.shortUserName(root.pendingSourceUser)).arg(root.pendingUserLabel)
        }
    }

    FileDialog {
        id: exportUserFileDialog
        objectName: "exportUserConfigurationDialog"
        title: qsTr("导出用户配置")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: [qsTr("JSON 配置文件 (*.json)")]
        onAccepted: {
            const result = SettingsController.exportUserConfiguration(
                root.pendingUserKey, String(selectedFile))
            root.feedbackText = result.message
        }
    }

    FileDialog {
        id: importUserFileDialog
        objectName: "importUserConfigurationDialog"
        title: qsTr("导入用户配置")
        fileMode: FileDialog.OpenFile
        nameFilters: [qsTr("JSON 配置文件 (*.json)")]
        onAccepted: {
            root.pendingImportPath = String(selectedFile)
            const probe = SettingsController.probeUserConfiguration(
                root.pendingUserKey, root.pendingImportPath)
            if (!probe.ok) {
                root.feedbackText = probe.message
                return
            }
            if (!probe.needsConfirmation) {
                const result = SettingsController.importUserConfiguration(
                    root.pendingUserKey, root.pendingImportPath, true)
                root.feedbackText = result.message
                return
            }
            root.pendingSourceUser = probe.source
            userImportConfirmDialog.open()
        }
    }

    Connections {
        target: SettingsController
        enabled: root.pendingUserSwitch
        function onRemoteSelectionChanged() {
            const message = SettingsController.remoteSelectionMessage
            if (!message.length)
                return
            root.feedbackText = message
            root.pendingUserSwitch = false
        }
    }

    ScrollView {
        id: usersScroll
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        contentHeight: usersContent.implicitHeight + 24
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: ScrollBar.AsNeeded

        ColumnLayout {
            id: usersContent
            width: usersScroll.availableWidth
            spacing: 16

            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 60
                RowLayout {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: 40
                    spacing: 12
                    Label {
                        objectName: "usersPageTitle"
                        text: qsTr("用户")
                        font.family: tokens.fontFamilyDisplay
                        font.pixelSize: tokens.fontSizePageTitle
                        font.weight: Font.DemiBold
                        color: tokens.textPrimary
                        Layout.alignment: Qt.AlignBaseline
                    }
                    Label {
                        objectName: "usersPageSubtitle"
                        text: qsTr("多只遥控，各自独立的按键与语音方案")
                        font.family: tokens.fontFamily
                        font.pixelSize: tokens.fontSizeBody
                        color: tokens.textTertiary
                        Layout.alignment: Qt.AlignBaseline
                        Layout.fillWidth: true
                    }
                }
            }

            SectionFrame {
                objectName: "userAutoSwitchSection"
                tokens: root.tokens
                Layout.fillWidth: true
                titleText: qsTr("自动切换")

                InlineSettingsRow {
                    id: autoSwitchRow
                    objectName: "autoSwitchUserRow"
                    tokens: root.tokens
                    titleText: qsTr("按当前连接的遥控切换用户")
                    descriptionText: qsTr("当前遥控断开后，自动使用最近重新连接的遥控配置；两只都连着时保持不变")
                    showDivider: false

                    CompactSwitch {
                        id: autoSwitch
                        objectName: "autoSwitchUserSwitch"
                        tokens: root.tokens
                        checked: SettingsController.autoSwitchRemoteUser
                        Accessible.name: qsTr("按连接的遥控自动切换用户配置")
                        onToggled: {
                            if (checked !== SettingsController.autoSwitchRemoteUser)
                                SettingsController.autoSwitchRemoteUser = checked
                        }
                    }
                }
            }

            SectionFrame {
                objectName: "userListSection"
                tokens: root.tokens
                Layout.fillWidth: true
                titleText: qsTr("用户列表")
                descriptionText: qsTr("给每只遥控起一个名字；「按键」和「语音」页的修改会保存到当前选中的遥控。")

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Repeater {
                        id: userRepeater
                        model: SettingsController.remoteUserProfiles

                        InlineSettingsRow {
                            objectName: "remoteUserRow" + index
                            property var rowModel: modelData
                            tokens: root.tokens
                            // 未连接（本次扫描没找到）的遥控仍保留卡片，排在列表末尾并置灰。
                            dimmed: !modelData.connected
                            titleText: modelData.name.length > 0
                                ? modelData.name : qsTr("用户 %1").arg(index + 1)
                            descriptionText: modelData.label
                                + (modelData.isActive ? qsTr(" · 当前使用") : "")
                                + (modelData.connected ? "" : qsTr(" · 未连接"))
                            showDivider: index < userRepeater.count - 1

                            CompactTextField {
                                id: nameField
                                objectName: "remoteUserNameField" + index
                                tokens: root.tokens
                                Layout.preferredWidth: 140
                                text: modelData.name
                                placeholderText: qsTr("用户名称")
                                Accessible.name: qsTr("%1 的用户名称").arg(modelData.label)
                                onEditingFinished: SettingsController.setRemoteUserName(
                                    modelData.key, text)
                            }

                            CompactButton {
                                id: recaptureButton
                                objectName: "recaptureRemoteUserButton" + index
                                tokens: root.tokens
                                text: qsTr("保存当前配置")
                                enabled: !SettingsController.remoteSelectionBusy
                                    && !SettingsController.configurationReadOnly
                                Accessible.name: qsTr("把当前按键和语音配置保存到 %1").arg(
                                    rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1))
                                onClicked: {
                                    recaptureConfirmDialog.pendingKey = modelData.key
                                    recaptureConfirmDialog.pendingLabel = rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1)
                                    recaptureConfirmDialog.open()
                                }
                            }

                            CompactButton {
                                id: exportUserButton
                                objectName: "exportRemoteUserButton" + index
                                tokens: root.tokens
                                text: qsTr("导出配置")
                                enabled: !SettingsController.remoteSelectionBusy
                                Accessible.name: qsTr("导出 %1 的配置").arg(
                                    rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1))
                                onClicked: {
                                    root.pendingUserKey = modelData.key
                                    root.pendingUserLabel = rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1)
                                    exportUserFileDialog.open()
                                }
                            }

                            CompactButton {
                                id: importUserButton
                                objectName: "importRemoteUserButton" + index
                                tokens: root.tokens
                                text: qsTr("导入配置")
                                enabled: !SettingsController.remoteSelectionBusy
                                    && !SettingsController.configurationReadOnly
                                Accessible.name: qsTr("导入配置到 %1").arg(
                                    rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1))
                                onClicked: {
                                    root.pendingUserKey = modelData.key
                                    root.pendingUserLabel = rowModel.name.length > 0
                                        ? rowModel.name : qsTr("用户 %1").arg(index + 1)
                                    importUserFileDialog.open()
                                }
                            }

                            CompactButton {
                                id: useButton
                                objectName: "useRemoteUserButton" + index
                                tokens: root.tokens
                                text: modelData.isActive ? qsTr("使用中") : qsTr("使用此用户")
                            enabled: !modelData.isActive && modelData.canUse
                                && !SettingsController.remoteSelectionBusy
                            onClicked: {
                                root.pendingUserSwitch = true
                                SettingsController.useRemoteDevice(modelData.key)
                            }
                            }
                        }
                    }

                    UiLabel {
                        objectName: "userEmptyHint"
                        Layout.fillWidth: true
                        visible: userRepeater.count === 0
                        tokens: root.tokens
                        kind: noteKind
                        text: qsTr("还没有受支持的已配对遥控器，请先在设备页添加。")
                    }

                    UiLabel {
                        objectName: "userFeedbackText"
                        Layout.fillWidth: true
                        visible: text.length > 0
                        tokens: root.tokens
                        kind: noteKind
                        text: root.feedbackText
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }
    }
}
