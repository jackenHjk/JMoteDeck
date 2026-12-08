import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from motedeck import chromecast_hid_tap_windows as tap_module
from motedeck import frida_temp


class _TempEnv(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self._saved = {
            "root": frida_temp._ROOT,
            "temp": os.environ.get("TEMP"),
            "tmp": os.environ.get("TMP"),
            "local": os.environ.get("LOCALAPPDATA"),
            "py_temp": tempfile.tempdir,
        }
        frida_temp._ROOT = None
        os.environ["LOCALAPPDATA"] = str(self.base)
        self._system_temp = self.base / "system-temp"
        self._system_temp.mkdir()
        os.environ["TEMP"] = str(self._system_temp)
        os.environ["TMP"] = str(self._system_temp)

    def tearDown(self):
        frida_temp._ROOT = self._saved["root"]
        for key, name in (("temp", "TEMP"), ("tmp", "TMP"), ("local", "LOCALAPPDATA")):
            value = self._saved[key]
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        tempfile.tempdir = self._saved["py_temp"]
        self._tmp.cleanup()


class FridaTempTests(_TempEnv):
    def test_prepare_redirects_temp_and_purges_only_stale(self):
        root = self.base / "MoteDeck" / "cache" / "frida-temp"
        root.mkdir(parents=True)
        stale = root / ("frida-" + "a" * 32)
        fresh = root / ("frida-" + "b" * 32)
        stale.mkdir()
        fresh.mkdir()
        old = time.time() - frida_temp.STALE_SECONDS - 10
        os.utime(stale, (old, old))

        frida_temp.prepare()

        self.assertEqual(os.environ["TEMP"], str(root))
        self.assertEqual(os.environ["TMP"], str(root))
        self.assertEqual(tempfile.tempdir, str(root))
        self.assertFalse(stale.exists())
        self.assertTrue(fresh.exists())

    def test_prepare_removes_legacy_motedeck_artifacts_only(self):
        icons = self._system_temp / "rc003-app-icons"
        icons.mkdir()
        (icons / "old.png").write_bytes(b"png")
        comtypes = self._system_temp / "comtypes_cache" / "MoteDeck-312"
        comtypes.mkdir(parents=True)
        (comtypes / "UIAutomationClient.py").write_text("generated")
        other_comtypes = self._system_temp / "comtypes_cache" / "OtherApp-312"
        other_comtypes.mkdir(parents=True)
        (other_comtypes / "keep.py").write_text("keep")
        old_log = self._system_temp / "motedeck-tests-old.log"
        old_log.write_text("log")
        old_test = self._system_temp / "remote-mic-native-tests-old"
        old_test.mkdir()
        old = time.time() - 1200
        for entry in (old_log, old_test):
            os.utime(entry, (old, old))

        frida_temp.prepare()

        self.assertFalse(icons.exists())
        self.assertFalse(comtypes.exists())
        self.assertTrue((other_comtypes / "keep.py").exists())
        self.assertFalse(old_log.exists())
        self.assertFalse(old_test.exists())

    def test_collect_removes_only_directories_created_since_snapshot(self):
        frida_temp.prepare()
        root = frida_temp.root()
        old = root / ("frida-" + "c" * 32)
        old.mkdir()
        before = frida_temp.snapshot()
        new = root / ("frida-" + "d" * 32)
        new.mkdir()

        frida_temp.collect(before)

        self.assertTrue(old.exists())
        self.assertFalse(new.exists())

    def test_remove_is_idempotent(self):
        frida_temp.prepare()
        missing = frida_temp.root() / ("frida-" + "e" * 32)
        frida_temp.remove({missing})


class HidTapFridaTempTests(_TempEnv):
    def test_close_removes_only_the_directory_created_by_its_attach(self):
        frida_temp.prepare()
        root = frida_temp.root()
        existing = root / ("frida-" + "f" * 32)
        existing.mkdir()

        session = mock.Mock()
        script = mock.Mock()
        session.create_script.return_value = script
        fake_frida = mock.Mock()

        def attach(*_args, **_kwargs):
            (root / ("frida-" + "0" * 32)).mkdir()
            return session

        fake_frida.attach.side_effect = attach
        with mock.patch.dict(sys.modules, {"frida": fake_frida}), \
             mock.patch.object(tap_module, "selected_host_and_address",
                               return_value=(4242, "001122334455")), \
             mock.patch.object(tap_module, "callback_rva", return_value=0x1000):
            tap = tap_module.HidTap("entity")
            tap.start()
            created = root / ("frida-" + "0" * 32)
            self.assertTrue(created.exists())
            tap.close()

        self.assertFalse(created.exists())
        self.assertTrue(existing.exists())
        session.detach.assert_called_once_with()
