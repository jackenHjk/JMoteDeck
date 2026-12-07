import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from motedeck import qt_settings_app, resources


_RC003_ROOT = Path(__file__).resolve().parents[1]
_ICON_DIR = _RC003_ROOT / "src" / "motedeck" / "assets" / "icons"
_GENERATOR = _RC003_ROOT / "build" / "generate-app-icon.py"
_APP_ICON_SHA256 = "baac72cd0340497a518087fab21145416c6dd0d6b43ce05571c03b956ac4e365"
_TRAY_ICON_SHA256 = "8d3242f8e9a2cc26f8d7916306b736a82a8ff60c279abc2aeeea267aec449e95"
# 不同机器的 Qt 平滑缩放/PNG 压缩会有 ±1~2 的取整差异，逐字节相等在 CI
# 上不可靠；图标测试验证结构、尺寸和像素容差，而不是二进制完全相同。
_PIXEL_TOLERANCE = 3


def _max_channel_delta(left, right):
    from PySide6.QtGui import QImage

    if (left.width(), left.height()) != (right.width(), right.height()):
        return 255
    left = left.convertToFormat(QImage.Format_ARGB32)
    right = right.convertToFormat(QImage.Format_ARGB32)
    worst = 0
    for y in range(left.height()):
        for x in range(left.width()):
            first = left.pixel(x, y)
            second = right.pixel(x, y)
            for shift in (0, 8, 16, 24):
                delta = abs(((first >> shift) & 0xFF) - ((second >> shift) & 0xFF))
                if delta > worst:
                    worst = delta
    return worst


class ApplicationIconTests(unittest.TestCase):
    def test_application_icon_is_a_valid_square_png(self):
        from PySide6.QtGui import QImage

        image = QImage(str(_ICON_DIR / "remote-mic.png"))
        self.assertFalse(image.isNull())
        self.assertEqual(image.width(), image.height())

    def test_application_png_matches_the_approved_high_resolution_source(self):
        path = _ICON_DIR / "remote-mic.png"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), _APP_ICON_SHA256)

    def test_tray_png_matches_the_approved_source(self):
        path = _ICON_DIR / "remote-mic-tray.png"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), _TRAY_ICON_SHA256)

    def test_wizard_png_is_scaled_from_the_application_png(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage

        source = QImage(str(_ICON_DIR / "remote-mic.png"))
        expected = source.scaled(55, 55, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        actual = QImage(str(_RC003_ROOT / "installer" / "wizard-small.png"))
        self.assertEqual((actual.width(), actual.height()), (55, 55))
        self.assertLessEqual(
            _max_channel_delta(actual, expected), _PIXEL_TOLERANCE
        )

    def test_tray_ico_is_derived_from_the_independent_png(self):
        import runpy
        from PySide6.QtGui import QImage

        generator = runpy.run_path(str(_GENERATOR))
        content = (_ICON_DIR / "remote-mic-tray.ico").read_bytes()
        source = QImage(str(_ICON_DIR / "remote-mic-tray.png"))
        for index, size in enumerate(generator["ICON_SIZES"]):
            entry = struct.unpack_from("<BBBBHHII", content, 6 + 16 * index)
            image = QImage.fromData(content[entry[7]:entry[7] + entry[6]], "PNG")
            self.assertEqual((image.width(), image.height()), (size, size))
            expected = QImage.fromData(
                generator["_render_png"](source, size), "PNG"
            )
            self.assertLessEqual(
                _max_channel_delta(image, expected), _PIXEL_TOLERANCE
            )

    def test_icon_generator_is_idempotent_and_preserves_png_sources(self):
        # 在临时目录里复制一份生成器和 PNG 源文件再跑：不同机器的 Qt PNG 编码
        # 可能产生不同字节，直接在仓库里跑会把受版本控制的图标改脏，CI 的
        # “构建输入未变化”门槛就会失败。
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            icons = root / "src" / "motedeck" / "assets" / "icons"
            icons.mkdir(parents=True)
            (root / "build").mkdir()
            (root / "installer").mkdir()
            generator = root / "build" / "generate-app-icon.py"
            generator.write_bytes(_GENERATOR.read_bytes())
            for name in ("remote-mic.png", "remote-mic-tray.png"):
                (icons / name).write_bytes((_ICON_DIR / name).read_bytes())
            sources = (
                (icons / "remote-mic.png").read_bytes(),
                (icons / "remote-mic-tray.png").read_bytes(),
            )

            outputs = []
            for _ in range(2):
                result = subprocess.run(
                    [sys.executable, str(generator)],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                outputs.append(
                    (
                        (icons / "remote-mic.ico").read_bytes(),
                        (icons / "remote-mic-tray.ico").read_bytes(),
                        (root / "installer" / "wizard-small.png").read_bytes(),
                    )
                )

            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(
                (
                    (icons / "remote-mic.png").read_bytes(),
                    (icons / "remote-mic-tray.png").read_bytes(),
                ),
                sources,
            )

    def test_find_tray_icon_keeps_stopped_state_and_uses_separate_running_source(self):
        self.assertEqual(resources.find_tray_icon("off").name, "remote-mic-stopped.png")
        self.assertEqual(resources.find_tray_icon("waiting").name, "remote-mic-tray.png")
        self.assertEqual(resources.find_tray_icon("connected").name, "remote-mic-tray.png")
        self.assertEqual(resources.find_app_icon("connected").name, "remote-mic.png")
        self.assertEqual(resources.find_window_icon().name, "remote-mic.ico")

    def test_navigation_svg_dark_mode_only_removes_the_background(self):
        from xml.etree import ElementTree

        qml_dir = _RC003_ROOT / "src" / "motedeck" / "qml"
        main = (qml_dir / "main.qml").read_text(encoding="utf-8")
        logo = main.split('id: appLogo', 1)[1].split('Column {', 1)[0]
        # Milo（默认）沿用原规则：深色模式去背景不反色；MoteDeck 经典整体反色。
        self.assertIn(
            '? "assets/brand-mark-dark.svg" : "assets/brand-mark.svg"',
            logo,
        )
        self.assertIn(
            '? "assets/brand-mark-classic-dark.svg"',
            logo,
        )
        self.assertIn(': "assets/brand-mark-classic.svg"', logo)
        self.assertNotIn("remote-mic.png", logo)
        light = ElementTree.parse(qml_dir / "assets/brand-mark.svg").getroot()
        dark = ElementTree.parse(qml_dir / "assets/brand-mark-dark.svg").getroot()
        light_elements = {item.get("id"): (item.tag, item.attrib) for item in light.iter() if item.get("id")}
        dark_elements = {item.get("id"): (item.tag, item.attrib) for item in dark.iter() if item.get("id")}
        self.assertIn("tile", light_elements)
        self.assertNotIn("tile", dark_elements)
        del light_elements["tile"]
        self.assertEqual(light_elements, dark_elements)
        self.assertIn('MoteDeckWordmark {\n                    objectName: "titleWordmark"', main)

    def test_qt_icon_is_applied_to_the_application_and_native_window(self):
        calls = []

        class FakeIcon:
            def __init__(self, path):
                self.path = path

        class FakeApplication:
            def setWindowIcon(self, icon):
                calls.append(("application", icon.path))

        class FakeWindow:
            def setIcon(self, icon):
                calls.append(("window", icon.path))

        icon_path = _ICON_DIR / "remote-mic.png"
        qt_settings_app._apply_application_icon(
            FakeApplication(), FakeWindow(), FakeIcon, icon_path
        )

        self.assertEqual(
            calls,
            [
                ("application", str(icon_path)),
                ("window", str(icon_path)),
            ],
        )

    def test_windows_ico_is_generated_from_the_shared_png(self):
        from PySide6.QtGui import QImage

        with tempfile.TemporaryDirectory() as tmpdir:
            generated = Path(tmpdir) / "remote-mic.ico"
            result = subprocess.run(
                [
                    sys.executable,
                    str(_GENERATOR),
                    "--source",
                    str(_ICON_DIR / "remote-mic.png"),
                    "--output",
                    str(generated),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            content = generated.read_bytes()
            committed = (_ICON_DIR / "remote-mic.ico").read_bytes()
            _reserved, image_type, image_count = struct.unpack_from("<HHH", content)
            self.assertEqual(image_type, 1)
            self.assertEqual(image_count, 9)
            for index in range(image_count):
                entry = struct.unpack_from("<BBBBHHII", content, 6 + 16 * index)
                other = struct.unpack_from("<BBBBHHII", committed, 6 + 16 * index)
                image = QImage.fromData(content[entry[7]:entry[7] + entry[6]], "PNG")
                reference = QImage.fromData(
                    committed[other[7]:other[7] + other[6]], "PNG"
                )
                self.assertEqual(
                    (image.width(), image.height()),
                    (reference.width(), reference.height()),
                )
                self.assertLessEqual(
                    _max_channel_delta(image, reference), _PIXEL_TOLERANCE
                )

    def test_window_and_taskbar_icon_never_follow_the_tray_state(self):
        """Only the tray icon may reflect service state.

        0.2.1 applied the state icon to ``QGuiApplication.setWindowIcon`` and
        ``window.setIcon`` too, so stopping the service turned the title bar
        and taskbar icon red along with the tray. The window icon has to stay
        on the fixed brand source.
        """

        source = (
            _RC003_ROOT / "src" / "motedeck" / "qt_settings_app.py"
        ).read_text(encoding="utf-8")

        self.assertNotIn("find_app_icon(controller._tray_icon_state())", source)
        self.assertNotIn("trayStateChanged.connect(update_application_icon)", source)
        # The window icon follows the brand icon mode (brandIconModeChanged),
        # never the tray state.
        self.assertIn("resources.find_window_icon(", source)
        self.assertIn("window_chrome_windows.apply_native_window_icon(", source)
        self.assertIn("update_native_window_icon()", source)

    def test_builds_regenerate_the_shared_windows_icon(self):
        local_build = (_RC003_ROOT / "build" / "build-candidate.ps1").read_text(
            encoding="utf-8"
        )
        ci = (
            _RC003_ROOT.parents[2]
            / ".github"
            / "workflows"
            / "windows-motedeck-ci.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("generate-app-icon.py", local_build)
        # CI 只用仓库里已提交的图标：runner 的 Qt PNG 编码可能与提交字节不同，
        # 重新生成会把受版本控制的文件改脏，触发“构建输入未变化”门槛。
        self.assertNotIn("python build/generate-app-icon.py", ci)

    def test_development_shortcut_uses_the_shared_ico_directly(self):
        script = (_RC003_ROOT / "build" / "install-dev-shortcut.ps1").read_text(
            encoding="utf-8"
        )

        self.assertIn("src\\motedeck\\assets\\icons\\remote-mic.ico", script)
        self.assertNotIn("dist\\RemoteMicRC003\\RemoteMicRC003.exe", script)


if __name__ == "__main__":
    unittest.main()
