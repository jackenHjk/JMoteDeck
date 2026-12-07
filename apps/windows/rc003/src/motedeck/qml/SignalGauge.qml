import QtQuick

// 侧栏底部的遥控器蓝牙信号强度：三格信号条 + 百分比文字。
// level 来自 AEP SignalStrength（WinRT boxed 的 dBm 值，已映射为 0..100），
// 随距离真实变化。-1 表示系统确实没有上报信号，组件由调用方隐藏，
// 不再用电池电量冒充信号强度。
Item {
    id: root

    property var tokens
    property int level: -1
    readonly property bool available: level >= 0 && level <= 100
    readonly property bool weak: available && level < 35
    readonly property color progressColor: weak
        ? tokens.errorColor : tokens.successColor

    implicitWidth: 36
    implicitHeight: 30
    activeFocusOnTab: false
    Accessible.role: Accessible.StaticText
    Accessible.name: available
        ? qsTr("遥控器信号强度 %1%").arg(level)
        : qsTr("遥控器信号强度不可用")

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 2
        spacing: 2

        Repeater {
            model: 3
            Rectangle {
                width: 7
                height: 5 + index * 4
                anchors.bottom: parent.bottom
                color: root.available && root.level >= (index + 1) * 34
                    ? root.progressColor : root.tokens.borderStrong
                radius: 1
            }
        }
    }

    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        text: root.available ? String(root.level) + "%" : "—"
        font.family: root.tokens.fontFamily
        font.pixelSize: 8
        font.weight: Font.Medium
        color: root.available ? root.tokens.textTertiary : root.tokens.textTertiary
    }
}
