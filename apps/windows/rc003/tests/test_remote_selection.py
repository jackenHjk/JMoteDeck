import asyncio
import json
from pathlib import Path
import tempfile
import subprocess
import os
import sys
import contextlib
import time
import unittest
import uuid
import types
from types import SimpleNamespace
from unittest import mock

from motedeck import (
    audio_output,
    ble_advertisement_watcher,
    ble_connection_monitor,
    ble_transport_winrt,
    bluetooth_repair,
    config,
    device_catalog,
    hid_identity,
    identity,
    pairing_autofix,
    qt_settings_controller as settings_controller,
    remote_selection as selection,
    remote_settings,
)

A = selection.container_key("11111111-1111-4111-8111-111111111111")
B = selection.container_key("22222222-2222-4222-8222-222222222222")


def saved_selection(active=A):
    return {"schema": 1, "active": active,
            "devices": [{"key": key, "profile": "xiaomi-rc003"} for key in (A, B)]}


class SelectionContractTests(unittest.TestCase):
    def test_scan_names_survive_result_transfer_without_enabling_unsupported_devices(self):
        # "mi rc" 是两款小米遥控器共用的广播名，型号串读不到时按遥控器2兜底。
        devices = [SimpleNamespace(name=name, properties={"System.Devices.Aep.ContainerId": value})
                   for name, value in (
                       ("mi rc", "11111111-1111-4111-8111-111111111111"),
                       ("Generic TV Remote", "22222222-2222-4222-8222-222222222222"),
                       (" \x00\n ", "33333333-3333-4333-8333-333333333333"))]
        winrt = SimpleNamespace(
            bluetooth_le_device=SimpleNamespace(get_device_selector_from_pairing_state=mock.Mock(return_value="paired")),
            device_information=SimpleNamespace(find_all_async_aqs_filter_and_additional_properties=mock.AsyncMock(return_value=devices)))
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(ble_transport_winrt, "_import_winrt", return_value=winrt):
            path = Path(directory) / "scan.json"
            self.assertEqual(selection.scan_main([str(path)]), 0)
            rows = {row["key"]: row for row in selection._read_scan_result(str(path), 0)}
            self.assertEqual(rows[A]["label"], selection.label(A, selection.RC001_PROFILE))
            self.assertEqual(rows[B]["label"], "Generic TV Remote（暂不支持）")
            unnamed = selection.container_key(devices[2].properties["System.Devices.Aep.ContainerId"])
            self.assertEqual(rows[unnamed]["label"], f"未命名蓝牙设备 · {unnamed[:6].upper()}（暂不支持）")
            with self.assertRaises(selection.SelectionError):
                selection.add_device(selection.empty_selection(), rows[B])
            saved = selection.add_device(selection.empty_selection(), rows[A])
            self.assertEqual(saved["devices"], [{"key": A, "profile": "xiaomi-rc001"}])

    def test_adapter_change_keeps_saved_identity_when_pnp_container_matches(self):
        # 新适配器让已配对 BLE 记录换了 AEP ContainerId；旧绑定仍是 PnP
        # ContainerId。列表必须把同一台设备按旧 key 显示，绝不能当成新设备。
        new_aep = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        old_pnp = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        saved = selection.container_key(old_pnp)
        device = SimpleNamespace(
            name="Chromecast Remote", id="device-adapter-change",
            properties={"System.Devices.Aep.ContainerId": new_aep,
                        "System.Devices.ContainerId": old_pnp})
        winrt = SimpleNamespace(
            bluetooth_le_device=SimpleNamespace(
                get_device_selector_from_pairing_state=mock.Mock(return_value="paired")),
            device_information=SimpleNamespace(
                find_all_async_aqs_filter_and_additional_properties=mock.AsyncMock(
                    return_value=[device])))
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
                ble_transport_winrt, "_import_winrt", return_value=winrt):
            path = Path(directory) / "scan.json"
            self.assertEqual(selection.scan_main([str(path), saved]), 0)
            rows = selection._read_scan_result(str(path), 0)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], saved)
        self.assertEqual(rows[0]["profile"], selection.CHROMECAST_PROFILE)
        self.assertNotIn(new_aep, json.dumps(rows))
        self.assertNotIn(old_pnp, json.dumps(rows))

    def test_google_tv_remote_broadcast_name_is_chromecast(self):
        # 第三方 G9N9N 广播 "Google TV Remote"，硬件身份与官方款一致。
        device = SimpleNamespace(name="Google TV Remote",
                                 properties={"System.Devices.Aep.ContainerId": "22222222-2222-4222-8222-222222222222"})
        winrt = SimpleNamespace(
            bluetooth_le_device=SimpleNamespace(get_device_selector_from_pairing_state=mock.Mock(return_value="paired")),
            device_information=SimpleNamespace(find_all_async_aqs_filter_and_additional_properties=mock.AsyncMock(return_value=[device])))
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(ble_transport_winrt, "_import_winrt", return_value=winrt):
            path = Path(directory) / "scan.json"
            self.assertEqual(selection.scan_main([str(path)]), 0)
            rows = {row["key"]: row for row in selection._read_scan_result(str(path), 0)}
            self.assertEqual(rows[B]["profile"], selection.CHROMECAST_PROFILE)
            self.assertEqual(rows[B]["label"], selection.label(B, selection.CHROMECAST_PROFILE))
            saved = selection.add_device(selection.empty_selection(), rows[B])
            self.assertEqual(saved["devices"], [{"key": B, "profile": "chromecast-remote"}])

    def test_old_config_requires_explicit_choice_without_touching_mappings(self):
        self.assertEqual(selection.active_key(config.default_config()), "")
        with self.assertRaises(selection.SelectionError):
            selection.require_active(config.default_config())

    def test_normalized_digest_and_saved_record_contain_no_raw_identity(self):
        value = "11111111-1111-4111-8111-111111111111"
        self.assertEqual(A, selection.container_key("{" + value.upper() + "}"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            settings = config.default_config()
            settings[selection.KEY] = saved_selection()
            settings["gain_db"] = 6
            config.save_config(path, settings)
            self.assertNotIn(value, path.read_text(encoding="utf-8"))
            loaded = config.load_config(path)
            self.assertEqual(selection.active_key(loaded), A)
            self.assertEqual(loaded["gain_db"], 6)

    def test_corrupt_or_unregistered_choice_does_not_silently_select_another(self):
        for value in (dict(saved_selection(), active="f" * 64),
                      dict(saved_selection(), schema=True)):
            with self.subTest(value=value), self.assertRaises(selection.SelectionError):
                selection.normalize(value)
        # A saved record for a device type this build no longer supports is
        # dropped instead of silently selecting another remote.
        dropped = selection.normalize(dict(
            saved_selection(), devices=[{"key": A, "profile": "unsupported"}]))
        self.assertEqual(dropped, {"schema": 1, "devices": [], "active": ""})

    def test_voice_key_configs_follow_remote_user_switch(self):
        devices = [{"key": key, "profile": selection.CHROMECAST_PROFILE}
                   for key in (A, B)]
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            bindings_path = Path(directory) / "key_bindings.json"
            settings = config.default_config()
            settings[selection.KEY] = {"schema": 1, "active": A, "devices": devices}
            settings = config.remember_voice_key_configs(
                config.update_voice_key_config(
                    settings, 1, name="甲遥控的语音键"))
            config.save_config(config_path, settings)
            config.save_key_bindings(
                bindings_path, config.default_key_bindings(selection.CHROMECAST_PROFILE))
            settings = config.set_voice_key_configs_for(
                settings, B, [{"id": 1, "name": "乙遥控的语音键"}])
            config.save_config(config_path, settings)

            switched, _ = config.switch_remote_settings(
                config_path, bindings_path,
                {"schema": 1, "active": B, "devices": devices})
            self.assertEqual(
                config.voice_key_configs(switched)[0]["name"], "乙遥控的语音键")
            switched, _ = config.switch_remote_settings(
                config_path, bindings_path,
                {"schema": 1, "active": A, "devices": devices})
            self.assertEqual(
                config.voice_key_configs(switched)[0]["name"], "甲遥控的语音键")

    def test_scan_reads_model_number_so_shared_bluetooth_name_is_not_shown_as_pro(self):
        # 两台小米遥控器广播名相同，列表必须靠设备信息里的型号串分辨，
        # 不能等连过一次再靠配置记住。
        containers = ("11111111-1111-4111-8111-111111111111",
                      "22222222-2222-4222-8222-222222222222")
        devices = [SimpleNamespace(name="MI RC", id=f"device-{index}",
                                   properties={"System.Devices.Aep.ContainerId": value})
                   for index, value in enumerate(containers)]

        def gatt(model):
            characteristic = SimpleNamespace(
                uuid=uuid.UUID("00002a24-0000-1000-8000-00805f9b34fb"),
                read_value_with_cache_mode_async=mock.AsyncMock(
                    return_value=SimpleNamespace(status=0, value=bytearray(model.encode()))))
            service = SimpleNamespace(
                get_characteristics_with_cache_mode_async=mock.AsyncMock(
                    return_value=SimpleNamespace(status=0, characteristics=[characteristic])))
            return SimpleNamespace(
                get_gatt_services_for_uuid_with_cache_mode_async=mock.AsyncMock(
                    return_value=SimpleNamespace(status=0, services=[service])),
                close=mock.Mock())

        opened = {"device-0": gatt("RC001"), "device-1": gatt("RC003")}
        winrt = SimpleNamespace(
            bluetooth_le_device=SimpleNamespace(
                get_device_selector_from_pairing_state=mock.Mock(return_value="paired"),
                from_id_async=mock.AsyncMock(side_effect=lambda device_id: opened[device_id])),
            bluetooth_cache_mode=SimpleNamespace(CACHED="cached"),
            gatt_communication_status=SimpleNamespace(SUCCESS=0),
            device_information=SimpleNamespace(
                find_all_async_aqs_filter_and_additional_properties=mock.AsyncMock(
                    return_value=devices)))
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(ble_transport_winrt, "_import_winrt", return_value=winrt):
            path = Path(directory) / "scan.json"
            self.assertEqual(selection.scan_main([str(path)]), 0)
            rows = {row["key"]: row for row in selection._read_scan_result(str(path), 0)}
        self.assertEqual(rows[A]["profile"], selection.RC001_PROFILE)
        self.assertEqual(rows[B]["profile"], selection.RC003_PROFILE)
        self.assertTrue(rows[A]["label"].startswith(
            device_catalog.profile_for(selection.RC001_PROFILE).display_name + " ·"))
        self.assertTrue(rows[B]["label"].startswith(
            device_catalog.profile_for(selection.RC003_PROFILE).display_name + " ·"))
        self.assertTrue(all(item.close.called for item in opened.values()))

    def test_unconfirmed_model_falls_back_to_remote_2_not_pro(self):
        # “MI RC”两款共用：型号串读不到时按遥控器2兜底显示，不得冒认 2 Pro；
        # 广播名写明“remote 2 pro”的仍直接判 Pro。
        devices = [
            SimpleNamespace(name="MI RC", id="device-0",
                            properties={"System.Devices.Aep.ContainerId": "11111111-1111-4111-8111-111111111111"}),
            SimpleNamespace(name="Xiaomi Bluetooth Remote 2 Pro", id="device-1",
                            properties={"System.Devices.Aep.ContainerId": "22222222-2222-4222-8222-222222222222"})]
        winrt = SimpleNamespace(
            bluetooth_le_device=SimpleNamespace(
                get_device_selector_from_pairing_state=mock.Mock(return_value="paired"),
                from_id_async=mock.AsyncMock(return_value=None)),
            bluetooth_cache_mode=SimpleNamespace(CACHED="cached"),
            gatt_communication_status=SimpleNamespace(SUCCESS=0),
            device_information=SimpleNamespace(
                find_all_async_aqs_filter_and_additional_properties=mock.AsyncMock(
                    return_value=devices)))
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(ble_transport_winrt, "_import_winrt", return_value=winrt):
            path = Path(directory) / "scan.json"
            self.assertEqual(selection.scan_main([str(path)]), 0)
            rows = {row["key"]: row for row in selection._read_scan_result(str(path), 0)}
        self.assertEqual(rows[A]["profile"], selection.RC001_PROFILE)
        self.assertFalse(rows[A]["model_confirmed"])
        self.assertEqual(rows[B]["profile"], selection.RC003_PROFILE)
        self.assertTrue(rows[B]["model_confirmed"])

    def test_unconfirmed_scan_keeps_saved_model_but_confirmed_scan_updates_it(self):
        saved = {"schema": 1, "active": A,
                 "devices": [{"key": A, "profile": selection.RC003_PROFILE}]}
        # 型号串没读到（通用名兜底）：保留已保存的型号记录，不反向改错。
        result, _ = selection.select_paired_device(
            saved, A, [{"key": A, "profile": selection.RC001_PROFILE, "model_confirmed": False}])
        self.assertEqual(result["devices"], [{"key": A, "profile": selection.RC003_PROFILE}])
        # 读到真实型号串：以扫描为准纠正旧记录。
        result, _ = selection.select_paired_device(
            saved, A, [{"key": A, "profile": selection.RC001_PROFILE, "model_confirmed": True}])
        self.assertEqual(result["devices"], [{"key": A, "profile": selection.RC001_PROFILE}])

    def test_saved_profile_guessed_from_bluetooth_name_is_corrected_by_scan(self):
        saved = {"schema": 1, "active": A,
                 "devices": [{"key": A, "profile": selection.RC003_PROFILE}]}
        result, _ = selection.select_paired_device(
            saved, A, [{"key": A, "profile": selection.RC001_PROFILE, "model_confirmed": True}])
        self.assertEqual(result["devices"], [{"key": A, "profile": selection.RC001_PROFILE}])
        self.assertEqual(result["active"], A)
        self.assertFalse(selection.profiles_compatible(
            selection.CHROMECAST_PROFILE, selection.RC003_PROFILE))
        with self.assertRaises(selection.SelectionError):
            selection.select_paired_device(
                saved, A, [{"key": A, "profile": selection.CHROMECAST_PROFILE}])

    def test_add_does_not_activate_and_remove_current_clears_selection(self):
        result = selection.add_device(selection.empty_selection(), {"key": A, "profile": "xiaomi-rc003"})
        self.assertEqual(result["active"], "")
        result = selection.select_device(result, A)
        result = selection.remove_device(result, A)
        self.assertEqual(result, selection.empty_selection())

    def test_raw_input_uses_only_selected_physical_device(self):
        paths = [r"\\?\hid#vid_2717&pid_32b8#a", r"\\?\hid#vid_2717&pid_32b8#b"]
        resolve = dict(zip(paths, (A, B))).__getitem__
        self.assertEqual(selection.selected_raw_path(paths, B, resolve=resolve), paths[1])
        with self.assertRaises(hid_identity.NoDevicePathFoundError):
            selection.selected_raw_path(paths[:1], B, resolve=resolve)

    def test_unknown_raw_identity_is_never_replaced_with_another_remote(self):
        path = r"\\?\hid#vid_2717&pid_32b8#a"
        with self.assertRaises(hid_identity.NoDevicePathFoundError):
            selection.selected_raw_path([path], A, resolve=mock.Mock(side_effect=selection.SelectionError()))

    def test_ble_selects_the_chosen_remote_without_probing_others(self):
        a = identity.RC003Candidate("", True, object(), A)
        b = identity.RC003Candidate("", True, object(), B)
        probe = mock.AsyncMock()
        self.assertIs(asyncio.run(ble_transport_winrt.select_connectable_candidate(
            [a, b], selected_key=B, probe=probe)), b)
        probe.assert_not_called()
        with self.assertRaises(identity.NoCandidateFoundError):
            asyncio.run(ble_transport_winrt.select_connectable_candidate([a], selected_key=B, probe=probe))
        probe.assert_not_called()

    def test_repeated_ble_entries_do_not_allow_arbitrary_selection(self):
        a = identity.RC003Candidate("", True, object(), A)
        probe = mock.AsyncMock(return_value=True)
        with self.assertRaises(identity.AmbiguousCandidateError):
            asyncio.run(ble_transport_winrt.select_connectable_candidate(
                [a, a], selected_key=A, probe=probe))

    def test_ble_duplicate_records_resolve_only_within_the_selected_identity(self):
        stale = identity.RC003Candidate("MI RC", False, SimpleNamespace(id="stale"), A)
        live = identity.RC003Candidate("MI RC", False, SimpleNamespace(id="live"), A)
        other = identity.RC003Candidate("MI RC", False, SimpleNamespace(id="other"), B)
        unknown = identity.RC003Candidate("MI RC", False, SimpleNamespace(id="unknown"))
        unsupported = identity.RC003Candidate("unsupported", False, object(), A)
        for records in ([stale, live], [live, stale]):
            with self.subTest(first=records[0].handle.id):
                probe = mock.AsyncMock(side_effect=lambda candidate: candidate is live)
                chosen = asyncio.run(ble_transport_winrt.select_connectable_candidate(
                    [other, unknown, *records, unsupported], selected_key=A, probe=probe))
                self.assertIs(chosen, live)
                self.assertEqual(probe.await_args_list, [mock.call(row) for row in records])

    def test_unreachable_selected_records_never_fall_back_to_another_remote(self):
        records = [identity.RC003Candidate("MI RC", False, object(), A) for _ in range(2)]
        other = identity.RC003Candidate("MI RC", False, object(), B)
        probe = mock.AsyncMock(side_effect=lambda candidate: candidate is other)
        with self.assertRaises(ble_transport_winrt.NoReachableCandidateError) as caught:
            asyncio.run(ble_transport_winrt.select_connectable_candidate(
                [other, *records], selected_key=A, probe=probe))
        self.assertEqual(caught.exception.count, 2)
        self.assertEqual(probe.await_args_list, [mock.call(row) for row in records])

    def test_invalid_or_absent_selection_never_probes_other_devices(self):
        records = [identity.RC003Candidate("MI RC", False, object(), A) for _ in range(2)]
        for key in ("", "invalid", B):
            with self.subTest(key=key):
                probe = mock.AsyncMock(return_value=True)
                with self.assertRaises(identity.NoCandidateFoundError):
                    asyncio.run(ble_transport_winrt.select_connectable_candidate(
                        records, selected_key=key, probe=probe))
                probe.assert_not_called()

    def test_selected_duplicate_records_use_bounded_probe_and_skip_stalled_record(self):
        records = [identity.RC003Candidate("MI RC", False, object(), A) for _ in range(2)]
        with mock.patch.object(ble_transport_winrt,
                               "_candidate_has_voice_service_with_hard_timeout",
                               side_effect=[None, True]) as probe:
            chosen = asyncio.run(ble_transport_winrt.select_connectable_candidate(
                records, selected_key=A, probe_timeout=0.02))
        self.assertIs(chosen, records[1])
        self.assertEqual(probe.await_args_list, [
            mock.call(row, winrt=None, timeout=0.02) for row in records])

    def test_cancelling_selected_record_probe_does_not_try_next_record(self):
        records = [identity.RC003Candidate("MI RC", False, object(), A) for _ in range(2)]
        probe = mock.AsyncMock(side_effect=asyncio.CancelledError)
        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(ble_transport_winrt.select_connectable_candidate(
                records, selected_key=A, probe=probe))
        probe.assert_awaited_once_with(records[0])

    def test_scan_rejects_malformed_output(self):
        def child(_command, *, result_path, result_reader, **_kwargs):
            Path(result_path).write_text(json.dumps([{"key": A, "profile": "xiaomi-rc003", "label": "x", "address": "secret"}]))
            return result_reader(result_path, 0)
        with mock.patch("motedeck.windows_diagnostics._run_ble_diagnostics_subprocess", side_effect=child):
            with self.assertRaises(selection.SelectionError):
                selection.scan_paired()

    def test_failed_scan_process_cannot_reuse_a_valid_result_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(selection.SelectionError):
                selection._read_scan_result(str(path), 1)

    def test_helper_reads_only_selection_without_desktop_dependencies(self):
        import ast
        spec = Path(__file__).resolve().parents[1] / "build" / "MoteDeck.spec"
        tree = ast.parse(spec.read_text(encoding="utf-8"))
        helper = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "helper_a"
                              for target in node.targets))
        exclude_argument = next(item.value for item in helper.keywords if item.arg == "excludes")
        self.assertIsInstance(exclude_argument, ast.Call)
        self.assertIsInstance(exclude_argument.func, ast.Name)
        self.assertEqual(exclude_argument.func.id, "list")
        self.assertEqual(len(exclude_argument.args), 1)
        self.assertIsInstance(exclude_argument.args[0], ast.Name)
        self.assertEqual(exclude_argument.args[0].id, "HELPER_EXCLUDES")
        inventory = (
            Path(__file__).resolve().parents[1] / "build" / "native_inventory.py"
        )
        excluded = ast.literal_eval(next(
            node.value for node in ast.parse(inventory.read_text(encoding="utf-8")).body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "HELPER_EXCLUDES"
                    for target in node.targets)
        ))
        script = """
import json, sys
for name in json.loads(sys.argv[1]):
    sys.modules[name] = None
from motedeck import remote_selection
assert remote_selection.saved_active_key() == sys.argv[2]
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "RemoteMic" / "RC003" / "config.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({selection.KEY: saved_selection(), "voice_hotkey": {}}), encoding="utf-8")
            env = dict(os.environ, LOCALAPPDATA=directory)
            result = subprocess.run([sys.executable, "-c", script, json.dumps(excluded), A],
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_host_resolution_selects_the_matching_container_not_first_pid(self):
        from motedeck import frida_hid_tap_runtime as runtime
        service = runtime.HID_SERVICE_PREFIX + "_" + runtime.RC003_HARDWARE_TOKEN
        prefix = runtime.BTHLE_ENUM_KEY + "\\" + service
        leaves = {
            prefix + r"\a": {"ContainerID": "11111111-1111-4111-8111-111111111111"},
            prefix + r"\b": {"ContainerID": "22222222-2222-4222-8222-222222222222"},
            prefix + "\\a\\" + runtime.WUDF_DIAGNOSTIC_SUFFIX: {"HostPid": 100},
            prefix + "\\b\\" + runtime.WUDF_DIAGNOSTIC_SUFFIX: {"HostPid": 200},
        }
        nodes = dict(leaves)
        for path in list(nodes):
            while "\\" in path:
                path = path.rsplit("\\", 1)[0]
                nodes.setdefault(path, {})
        class Registry:
            HKEY_LOCAL_MACHINE = ""
            @staticmethod
            def OpenKey(parent, name):
                path = (parent + "\\" if parent else "") + name
                if path not in nodes:
                    raise FileNotFoundError()
                return contextlib.nullcontext(path)
            @staticmethod
            def children(path):
                return sorted({key[len(path) + 1:].split("\\")[0] for key in nodes
                               if key.startswith(path + "\\")})
            @staticmethod
            def QueryInfoKey(path):
                return (len(Registry.children(path)), 0, 0)
            @staticmethod
            def EnumKey(path, index):
                children = Registry.children(path)
                if index >= len(children):
                    error = OSError()
                    error.winerror = 259
                    raise error
                return children[index]
            @staticmethod
            def QueryValueEx(path, name):
                if name not in nodes[path]:
                    raise FileNotFoundError()
                return nodes[path][name], 1
        with mock.patch.object(runtime, "winreg", Registry):
            self.assertEqual(runtime.find_rc003_hidogatt_host_pid(selected_key=B), 200)
            self.assertIsNone(runtime.find_rc003_hidogatt_host_pid(selected_key="f" * 64))
            self.assertIsNone(runtime.find_rc003_hidogatt_host_pid(selected_key=""))
            nodes[prefix + "\\b\\" + runtime.WUDF_DIAGNOSTIC_SUFFIX]["HostPid"] = 100
            evidence = {}
            self.assertFalse(runtime.rc003_hidogatt_host_is_exclusive(100, selected_key=B, diagnostic=evidence))
            self.assertEqual(evidence["reason"], "shared_host")

    def _run_shared_tap(self, messages):
        from motedeck import frida_compat, frida_hid_tap_runtime as runtime
        injector, client, server = mock.Mock(), mock.Mock(), mock.Mock()
        reports, states = [], []
        tap = frida_compat.RC003HidReportTap(
            lambda *args: reports.append(args), selected_key=A, injector=injector,
            client_pid_resolver=lambda _client: 100,
            status_handler=lambda *args: states.append(args),
        )
        client.recv.return_value = ("\n".join(json.dumps(message) for message in messages) + "\n").encode()
        server.accept.return_value = (client, ("127.0.0.1", 1))
        def shared(_pid, *, diagnostic, selected_key):
            diagnostic.update(reason="shared_host", scan_complete=True, host_members=2, rc003_members=1)
            return False
        def wait(_delay):
            tap.stop_event.set()
        with mock.patch.object(runtime, "find_rc003_hidogatt_host_pid", return_value=100), \
             mock.patch.object(runtime, "rc003_hidogatt_host_is_exclusive", side_effect=shared), \
             mock.patch.object(frida_compat.socket, "socket", return_value=server), \
             mock.patch.object(tap.stop_event, "wait", side_effect=wait), \
             mock.patch.object(tap, "_run_lease_renewal"), \
             mock.patch.object(tap, "_record_diagnostic"):
            # Deliver one batch, then stop without manufacturing a connection loss.
            def receive(_size):
                tap.stop_event.set()
                return client.recv.return_value
            client.recv.side_effect = receive
            tap._run()
        return tap, injector, client, reports, states

    @staticmethod
    def _source_messages():
        return [
            {"kind": "ready", "hook_installed": True, "protocol": 4, "source_binding_revision": 1},
            {"kind": "control_ack", "action": "enable", "accepted": True, "state": "enabled", "protocol": 4},
        ]

    def test_shared_host_accepts_first_mic_report_before_bind_ack(self):
        messages = self._source_messages() + [
            {"kind": "copy_candidate", "protocol": 4, "source_binding_revision": 1,
             "source_key": A, "source_kind": "device", "handle": "0x123", "epoch": 1},
            {"kind": "gatt_read", "protocol": 4, "source_binding_revision": 1,
             "source_key": A, "intercepted": True, "raw": "0100003e0000000000"},
            {"kind": "gatt_read", "protocol": 4, "source_binding_revision": 1,
             "source_key": A, "intercepted": True, "raw": "010000000000000000"},
        ]
        tap, injector, client, reports, states = self._run_shared_tap(messages)
        injector.assert_called_once_with(100)
        self.assertEqual(tap.status, "ready")
        self.assertEqual(
            reports,
            [(1, bytes.fromhex("3e0000000000")), (1, b"\x00" * 6)],
        )
        controls = [json.loads(call.args[0]) for call in client.sendall.call_args_list]
        self.assertEqual([item["action"] for item in controls], ["enable", "bind_copy_handle"])
        self.assertEqual(controls[0]["selected_key"], A)
        self.assertIs(controls[0]["exclusive_source_verified"], False)
        self.assertNotIn("restart_required", [state for state, _detail in states])

    def test_unknown_source_does_not_reconnect_or_get_reset_by_renewal(self):
        messages = self._source_messages() + [
            {"kind": "source_status", "source_binding_revision": 1, "verified": False},
            {"kind": "control_ack", "action": "renew", "accepted": True, "state": "enabled", "protocol": 4},
        ]
        tap, injector, _client, reports, _states = self._run_shared_tap(messages)
        injector.assert_called_once_with(100)
        self.assertEqual(tap.status, "selected_device_shared_host")
        self.assertEqual(reports, [])

    def test_old_source_component_is_not_armed(self):
        messages = self._source_messages()[:1]
        messages[0].pop("source_binding_revision")
        tap, injector, client, reports, _states = self._run_shared_tap(messages)
        injector.assert_called_once_with(100)
        client.sendall.assert_not_called()
        self.assertEqual(tap.status_detail, "gadget_runtime_reload_pending")
        self.assertFalse(reports)

    def test_old_handshake_during_reload_waits_for_new_script_in_same_host(self):
        self._check_reload_race(expire=False)

    def test_reload_wait_has_deadline_and_never_reinjects_same_host(self):
        self._check_reload_race(expire=True)

    def _check_reload_race(self, *, expire):
        from motedeck import frida_compat, frida_hid_tap_runtime as runtime
        now, states, reports = [0.0], [], []
        injector, client_old, client_new, server = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        def state_changed(state, detail):
            states.append((state, detail))
            if state in {"ready", "restart_required"}:
                tap.stop_event.set()
        tap = frida_compat.RC003HidReportTap(lambda *args: reports.append(args), selected_key=A,
            injector=injector, client_pid_resolver=lambda _client: 100, status_handler=state_changed)
        client_old.recv.return_value = b'{"kind":"ready","hook_installed":true,"protocol":4}\n'
        messages = self._source_messages() + [
            {"kind": "gatt_read", "protocol": 4, "source_binding_revision": 1,
             "source_key": A, "intercepted": True, "raw": "010000520000000000"},
        ]
        client_new.recv.return_value = ("\n".join(json.dumps(item) for item in messages) + "\n").encode()
        accepted = []
        def accept():
            accepted.append(True)
            if len(accepted) == 1:
                return client_old, ("127.0.0.1", 1)
            if expire:
                now[0] = 20.0
                raise frida_compat.socket.timeout()
            return client_new, ("127.0.0.1", 1)
        server.accept.side_effect = accept
        with mock.patch.object(runtime, "find_rc003_hidogatt_host_pid", return_value=100), \
             mock.patch.object(runtime, "rc003_hidogatt_host_is_exclusive", return_value=False), \
             mock.patch.object(frida_compat.socket, "socket", return_value=server), \
             mock.patch.object(frida_compat.time, "monotonic", side_effect=lambda: now[0]), \
             mock.patch.object(tap.stop_event, "wait", return_value=False), \
             mock.patch.object(tap, "_run_lease_renewal"), \
             mock.patch.object(tap, "_record_diagnostic"):
            tap._run()
        injector.assert_called_once_with(100)
        client_old.sendall.assert_not_called()
        self.assertIn((frida_compat.HidTapState.WAITING_CONNECTION.value, "gadget_runtime_reload_pending"), states)
        if expire:
            self.assertEqual(states[-1], ("restart_required", "gadget_source_binding_revision_mismatch"))
            self.assertFalse(reports)
        else:
            self.assertEqual(tap.status, "ready")
            self.assertTrue(reports)
            self.assertNotIn("restart_required", [state for state, _detail in states])

    def test_report_from_another_selected_key_never_reaches_mapping(self):
        messages = self._source_messages() + [
            {"kind": "gatt_read", "protocol": 4, "source_binding_revision": 1,
             "source_key": B, "intercepted": True, "raw": "010000520000000000"},
        ]
        tap, _injector, _client, reports, _states = self._run_shared_tap(messages)
        self.assertEqual(tap.status_detail, "gadget_report_not_intercepted")
        self.assertFalse(reports)

    def test_lost_bound_source_cancels_hold_without_restart(self):
        messages = self._source_messages() + [
            {"kind": "gatt_read", "protocol": 4, "source_binding_revision": 1,
             "source_key": A, "intercepted": True, "raw": "010000520000000000"},
            {"kind": "source_status", "source_binding_revision": 1, "verified": False},
            {"kind": "control_ack", "action": "renew", "accepted": True, "state": "enabled", "protocol": 4},
        ]
        tap, injector, _client, reports, _states = self._run_shared_tap(messages)
        injector.assert_called_once_with(100)
        self.assertEqual(tap.status, "selected_device_shared_host")
        self.assertEqual(reports, [(1, bytes.fromhex("520000000000")), (1, b"\x00" * 6)])

    def test_shared_host_rejects_other_device_proof_and_stale_exclusive_fallback(self):
        from motedeck import frida_compat, frida_hid_tap_runtime as runtime
        for key, kind, expected in ((B, "device", None), (A, "exclusive", "reject_copy_handle")):
            with self.subTest(key=key, kind=kind):
                tap = frida_compat.RC003HidReportTap(lambda *_: None, selected_key=A)
                client = mock.Mock()
                with mock.patch.object(runtime, "find_rc003_hidogatt_host_pid", return_value=100), \
                     mock.patch.object(runtime, "rc003_hidogatt_host_is_exclusive", return_value=False), \
                     mock.patch.object(tap, "_record_diagnostic"):
                    accepted = tap._bind_copy_candidate(client, {"protocol": 4, "handle": "0x123", "epoch": 1,
                        "source_binding_revision": 1, "source_key": key, "source_kind": kind}, 100)
                self.assertEqual(accepted, expected is not None)
                if expected:
                    self.assertEqual(json.loads(client.sendall.call_args.args[0])["action"], expected)
                else:
                    client.sendall.assert_not_called()


class PairedChoiceTests(unittest.TestCase):
    def test_confirmation_registers_only_chosen_entity_and_counts_all_xiaomi(self):
        rows = saved_selection()["devices"]
        updated, legacy = selection.select_paired_device(selection.empty_selection(), A, rows)
        self.assertEqual(updated["active"], A)
        self.assertEqual(updated["devices"], [rows[0]])
        self.assertFalse(legacy)  # The second Xiaomi was never manually added.
        _, legacy = selection.select_paired_device(selection.empty_selection(), A, rows[:1])
        self.assertTrue(legacy)

    def test_rejects_missing_and_unsupported_profile(self):
        for rows in ([], [{"key": A, "profile": ""}]):
            with self.subTest(rows=rows), self.assertRaises(selection.SelectionError):
                selection.select_paired_device(saved_selection(), A, rows)

    def test_old_known_xiaomi_is_not_forgotten_when_scan_only_sees_one(self):
        old = saved_selection("")
        updated, legacy = selection.select_paired_device(old, A, old["devices"][:1])
        self.assertFalse(legacy)
        self.assertEqual(len(updated["devices"]), 2)

    def test_user_override_confirms_the_model_even_when_scan_could_not(self):
        saved = {"schema": 1, "active": A,
                 "devices": [{"key": A, "profile": selection.RC001_PROFILE}]}
        rows = [{"key": A, "profile": selection.RC001_PROFILE, "model_confirmed": False}]
        # 用户在弹窗里指定 2 Pro：以用户选择为准并视为已确证。
        updated, _ = selection.select_paired_device(
            saved, A, rows, override_profile=selection.RC003_PROFILE)
        self.assertEqual(updated["devices"], [{"key": A, "profile": selection.RC003_PROFILE}])
        self.assertEqual(updated["active"], A)
        # 手动指定只对小米两款有效。
        with self.assertRaises(selection.SelectionError):
            selection.select_paired_device(
                saved, A, rows, override_profile=selection.CHROMECAST_PROFILE)


class SelectionControllerTests(unittest.TestCase):
    from tests.test_qt_settings_app import SettingsControllerTests as _Fixture
    setUp = _Fixture.setUp
    tearDown = _Fixture.tearDown
    _make_controller = _Fixture._make_controller
    _wait_for_qt = _Fixture._wait_for_qt

    def seed(self):
        settings = config.default_config()
        settings[selection.KEY] = saved_selection()
        config.save_config(config.config_path(config.config_root()), settings)
        controller = self._make_controller()[0]
        controller._on_remote_devices_ready(([
            dict(row, label=selection.label(row["key"], row["profile"]))
            for row in settings[selection.KEY]["devices"]], ""))
        return controller

    def test_initial_start_requests_selection_without_launching(self):
        controller, _model = self._make_controller()
        with mock.patch.object(controller, "_start_bridge_process") as start:
            controller.startBridge()
        start.assert_not_called()
        self.assertIn("选择设备", controller.errorMessage)

    def test_first_confirm_adds_and_activates_without_separate_save(self):
        controller, _ = self._make_controller()
        controller._on_remote_devices_ready(([{"key": A, "profile": selection.RC003_PROFILE}], ""))
        self.assertFalse(controller.activeRemoteKey)
        self.assertFalse(controller._remote_selection()["devices"])
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", wraps=config.switch_remote_settings) as save:
            controller.useRemoteDevice(A)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertEqual(save.call_count, 1)
        self.assertTrue(save.call_args.kwargs["allow_legacy_binding"])

    def test_unconfirmed_scan_opens_model_dialog_instead_of_switching(self):
        controller = self.seed()
        key = "d" * 64
        controller._on_remote_devices_ready((
            [{"key": key, "profile": selection.RC001_PROFILE, "model_confirmed": False}], ""))
        requested = []
        controller.remoteModelConfirmRequested.connect(lambda: requested.append(True))
        with mock.patch.object(controller, "_change_active_remote") as change:
            controller.useRemoteDevice(key)
            change.assert_not_called()
        self.assertTrue(requested)
        self.assertEqual(controller.remoteModelConfirmKey, key)
        self.assertEqual(controller.activeRemoteKey, A)

    def test_user_confirmed_model_overrides_unconfirmed_scan(self):
        controller = self.seed()
        key = "d" * 64
        controller._on_remote_devices_ready((
            [{"key": key, "profile": selection.RC001_PROFILE, "model_confirmed": False}], ""))
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", wraps=config.switch_remote_settings):
            controller.confirmRemoteModel(key, selection.RC003_PROFILE)
        self.assertEqual(controller.activeRemoteKey, key)
        self.assertEqual(selection.active_profile(controller._config), selection.RC003_PROFILE)
        self.assertEqual(controller.remoteModelConfirmKey, "")

    def test_question_button_rewrites_active_model_and_reloads_settings(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", wraps=config.switch_remote_settings) as save:
            controller.confirmRemoteModel(A, selection.RC001_PROFILE)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertEqual(selection.active_profile(controller._config), selection.RC001_PROFILE)
        self.assertEqual(save.call_count, 1)

    def test_confirming_unchanged_model_only_closes_the_dialog(self):
        controller = self.seed()
        with mock.patch.object(controller, "_change_active_remote") as change, \
             mock.patch.object(config, "save_config") as save:
            controller.confirmRemoteModel(A, selection.RC003_PROFILE)
        change.assert_not_called()
        save.assert_not_called()

    def test_new_choice_registration_rolls_back_with_failed_save(self):
        controller = self.seed()
        key = "d" * 64
        controller._on_remote_devices_ready(([{"key": key, "profile": selection.RC003_PROFILE}], ""))
        before = config.config_path(config.config_root()).read_bytes()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", side_effect=OSError("disk full")):
            controller.useRemoteDevice(key)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertNotIn(key, [r["key"] for r in controller._remote_selection()["devices"]])
        self.assertEqual(config.config_path(config.config_root()).read_bytes(), before)

    def test_failed_refresh_keeps_cached_choices_but_disallows_confirmation(self):
        controller = self.seed()
        original_keys = [r["key"] for r in controller.remoteDeviceChoices]
        controller._on_remote_devices_ready((None, "读取失败"))
        self.assertEqual([r["key"] for r in controller.remoteDeviceChoices], original_keys)
        self.assertTrue(all(not r["canUse"] for r in controller.remoteDeviceChoices))
        with mock.patch.object(controller, "_change_active_remote") as change:
            controller.useRemoteDevice(B)
            change.assert_not_called()
        self.assertEqual(controller.activeRemoteKey, A)

    def test_refresh_is_single_flight_read_only_and_does_not_lock_dismissal(self):
        controller = self.seed()
        path = config.config_path(config.config_root())
        before = path.read_bytes()
        with mock.patch.object(controller, "_start_background_task") as start:
            controller.refreshRemoteDevices()
            controller.refreshRemoteDevices()
        self.assertEqual(start.call_count, 1)
        self.assertTrue(controller.remoteDevicesRefreshing)
        self.assertFalse(controller.remoteSelectionBusy)
        self.assertEqual(path.read_bytes(), before)
        controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, A)
        controller._on_remote_devices_ready(([], ""))
        self.assertFalse(controller.remoteDevicesRefreshing)

    def test_scan_start_failure_can_retry_without_replacing_selection(self):
        controller = self.seed()
        with mock.patch.object(controller, "_start_background_task", side_effect=RuntimeError):
            controller.refreshRemoteDevices()
        self.assertFalse(controller.remoteDevicesRefreshing)
        self.assertFalse(controller._remote_scan_valid)
        self.assertEqual(controller.activeRemoteKey, A)

    def test_choices_filter_unsupported_and_preserve_distinct_short_labels(self):
        controller = self.seed()
        key = A[:6] + ("b" if A[6] != "b" else "c") * 58
        controller._on_remote_devices_ready(([
            {"key": A, "profile": selection.RC003_PROFILE},
            {"key": key, "profile": selection.RC003_PROFILE},
            {"key": B, "profile": ""}], ""))
        rows = controller.remoteDeviceChoices
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["label"], rows[1]["label"])
        self.assertEqual([r["key"] for r in rows if r["isActive"]], [A])

    def test_scan_result_labels_both_xiaomi_remotes_correctly_on_first_use(self):
        controller = self.seed()
        controller._on_remote_devices_ready((
            [{"key": A, "profile": selection.RC003_PROFILE},
             {"key": B, "profile": selection.RC001_PROFILE}], ""))
        labels = {row["key"]: row["label"] for row in controller.remoteDeviceChoices}
        self.assertTrue(labels[A].startswith(
            device_catalog.profile_for(selection.RC003_PROFILE).display_name + " ·"))
        self.assertTrue(labels[B].startswith(
            device_catalog.profile_for(selection.RC001_PROFILE).display_name + " ·"))

    def test_connected_model_does_not_write_anything_to_config(self):
        controller = self.seed()
        with mock.patch.object(config, "save_config") as save:
            controller._set_bridge_input_states(SimpleNamespace(
                raw_input_state="ok", hid_tap_state="ok", voice_key_physicalizer_state="ok",
                battery_level=None, remote_model="RC001"))
        self.assertEqual(controller._selected_device_id(), selection.RC001_PROFILE)
        save.assert_not_called()

    def test_multiple_paired_xiaomi_pass_no_legacy_binding_to_transaction(self):
        controller, _ = self._make_controller()
        controller._on_remote_devices_ready((saved_selection()["devices"], ""))
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", wraps=config.switch_remote_settings) as save:
            controller.useRemoteDevice(A)
        self.assertFalse(save.call_args.kwargs["allow_legacy_binding"])
        self.assertEqual(controller.activeRemoteKey, A)

    def test_switch_while_stopped_saves_without_starting_service(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(controller, "_start_bridge_process") as start:
            controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, B)
        self.assertFalse(controller.remoteSelectionBusy)
        start.assert_not_called()
        self.assertEqual(selection.saved_active_key(), B)

    def test_failed_stop_keeps_selection_and_never_starts_another_device(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=True), \
             mock.patch("motedeck.bridge_control_windows.request_bridge_exit", return_value=mock.Mock(stopped=False)):
            controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertEqual(selection.saved_active_key(), A)
        self.assertFalse(controller.remoteSelectionBusy)

    def test_save_failure_preserves_previous_selection(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(config, "switch_remote_settings", side_effect=OSError("disk full")):
            controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertEqual(selection.saved_active_key(), A)

    def test_refresh_missing_current_preserves_selection_and_settings(self):
        controller = self.seed()
        path = config.config_path(config.config_root())
        before = path.read_bytes()
        controller._on_remote_devices_ready(([], ""))
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(controller.remoteDeviceChoices), 1)
        self.assertIn("本次未找到", controller.remoteDeviceChoices[0]["label"])
        self.assertFalse(controller.remoteDeviceChoices[0]["canUse"])

    def test_running_switch_saves_only_after_old_service_has_stopped(self):
        controller = self.seed()
        jobs = []
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=True), \
             mock.patch.object(controller, "_start_background_task", side_effect=lambda target, name: jobs.append(target)), \
             mock.patch("PySide6.QtCore.QTimer.singleShot") as restart:
            controller.useRemoteDevice(B)
            self.assertEqual(selection.saved_active_key(), A)
            self.assertTrue(controller.remoteSelectionBusy)
            self.assertEqual(len(jobs), 1)
            controller._on_remote_switch_ready((True, ""))
            self.assertEqual(selection.saved_active_key(), B)
            restart.assert_called_once_with(0, controller._start_bridge_process)

    def test_running_switch_to_xiaomi2_still_restarts_the_service(self):
        # 小米遥控器2 没有应用方案库：读不到库只能清空列表，不能让切换中断，
        # 否则界面会停在“正在结束旧设备”，新服务也永远不会启动。
        settings = config.default_config()
        settings[selection.KEY] = {
            "schema": 1, "active": A,
            "devices": [{"key": A, "profile": selection.RC003_PROFILE},
                        {"key": B, "profile": selection.RC001_PROFILE}]}
        config.save_config(config.config_path(config.config_root()), settings)
        controller = self._make_controller()[0]
        controller._on_remote_devices_ready((
            [{"key": A, "profile": selection.RC003_PROFILE},
             {"key": B, "profile": selection.RC001_PROFILE}], ""))
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=True), \
             mock.patch.object(controller, "_start_background_task"), \
             mock.patch("PySide6.QtCore.QTimer.singleShot") as restart:
            controller.useRemoteDevice(B)
            controller._on_remote_switch_ready((True, ""))
        self.assertEqual(selection.saved_active_key(), B)
        self.assertFalse(controller.remoteSelectionBusy)
        restart.assert_called_once_with(0, controller._start_bridge_process)
        self.assertTrue(controller.mappingPresets)

    def test_failed_save_rollback_does_not_restart_from_uncertain_settings(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=True), \
             mock.patch("motedeck.bridge_control_windows.request_bridge_exit", return_value=mock.Mock(stopped=True)), \
             mock.patch.object(config, "switch_remote_settings", side_effect=config.ConfigTransactionError("rollback failed")), \
             mock.patch("PySide6.QtCore.QTimer.singleShot") as restart:
            controller.useRemoteDevice(B)
            restart.assert_not_called()
            self.assertTrue(controller._remote_save_uncertain)
            self.assertIn("未能恢复", controller.remoteSelectionMessage)

    def test_exit_during_switch_does_not_save_or_restart_a_device(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=True), \
             mock.patch.object(controller, "_start_background_task"), \
             mock.patch("PySide6.QtCore.QTimer.singleShot") as restart:
            controller.useRemoteDevice(B)
            controller._application_exit_intent.set()
            controller._on_remote_switch_ready((True, ""))
            self.assertEqual(selection.saved_active_key(), A)
            restart.assert_not_called()

    def test_new_choice_never_registers_or_saves_unsaved_mapping_drafts(self):
        controller = self.seed()
        controller._on_remote_devices_ready(([{"key": "c" * 64, "profile": "xiaomi-rc003", "label": "device"}], ""))
        path = config.config_path(config.config_root())
        before = path.read_bytes()
        controller._set_mapping_dirty(True)
        controller.useRemoteDevice("c" * 64)
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertNotIn("c" * 64, [row["key"] for row in controller._remote_selection()["devices"]])


    def test_unsaved_mapping_stays_on_old_entity(self):
        controller = self.seed()
        controller._set_mapping_dirty(True)
        controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertIn("先保存", controller.remoteSelectionMessage)

    def test_switching_to_device_without_endpoint_adopts_recommended_endpoint(self):
        controller = self.seed()
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False), \
             mock.patch.object(controller, "_request_endpoint_options_refresh"), \
             mock.patch.object(controller, "_start_bridge_process"):
            controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, B)
        self.assertTrue(controller._pending_recommended_endpoint_apply)
        speakers = audio_output.AudioEndpoint("Speakers", "Windows WASAPI")
        cable = audio_output.AudioEndpoint("CABLE Input (VB-Audio Virtual Cable)", "Windows WASAPI")
        with mock.patch.object(controller, "_select_and_persist_output_endpoint") as persist:
            controller._apply_endpoint_options_payload({
                "options": ["Speakers | Windows WASAPI", "CABLE Input | Windows WASAPI"],
                "values": [speakers, cable],
                "recommended_index": 1,
                "selected_index": -1,
                "migration_message": "",
            })
        persist.assert_called_once_with(cable.name, cable.host_api)
        self.assertFalse(controller._pending_recommended_endpoint_apply)

    def test_old_endpoint_enumeration_cannot_replace_current_device_selection(self):
        controller = self.seed()
        controller._endpoint_options_refresh_running = True
        old_snapshot = dict(controller._config)
        with mock.patch.object(controller, "_refresh_bridge_status", return_value=False):
            controller.useRemoteDevice(B)
        with mock.patch.object(controller, "_apply_endpoint_options_payload") as apply, \
             mock.patch("PySide6.QtCore.QTimer.singleShot") as refresh:
            controller._on_endpoint_options_refresh_ready((old_snapshot, {"old": True}))
        apply.assert_not_called()
        refresh.assert_called_once_with(0, controller._request_endpoint_options_refresh)


_QML_PROBE = r'''
import json, os, sys, time
from pathlib import Path
from unittest import mock
from motedeck import qt_settings_app as m, remote_selection as selection
if os.environ.get('TEST_ISOLATED_ROOT'):
    from motedeck import dev_session
    dev_session.isolated_root = lambda: Path(os.environ['TEST_ISOLATED_ROOT'])
    dev_session.consume_marker([dev_session.ISOLATED_FLAG])
    initial = m.config.default_config()
    initial['launch_bridge_on_app_start'] = True
    m.config.save_config(m.config.config_path(), initial)
from tests.test_remote_selection import A, B
from PySide6.QtCore import QObject, QMetaObject, QUrl, QPointF
classes = m._load_qt_classes()
classes['QQuickStyle'].setStyle(os.environ.get('REMOTE_SELECTION_STYLE', 'Basic'))
app = classes['QGuiApplication']([])
from PySide6.QtGui import QFontDatabase
font_path = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'msyh.ttc'
if font_path.is_file():
    QFontDatabase.addApplicationFont(str(font_path))
for icon_name in ('SegoeIcons.ttf', 'segmdl2.ttf'):
    icon_path = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / icon_name
    if icon_path.is_file():
        QFontDatabase.addApplicationFont(str(icon_path))
m.single_instance.bridge_instance_running = lambda: False
m.startup_windows.rebind_owned_frozen_startup = lambda: m.startup_windows.StartupState(False)
m.startup_windows.read_startup_state = lambda: m.startup_windows.StartupState(False)
m.hid_elevation_windows.bundled_helper_offer_id = lambda: 'test'
paired_rows = [{'key': key, 'profile': 'xiaomi-rc003', 'label': selection.label(key)} for key in (A, B)]
label_b = paired_rows[1]['label']
paired_rows.append({'key': 'c' * 64, 'profile': '', 'label': selection._unsupported_label('智能遥控 <b>客厅</b>', 'c' * 64)})
selection.scan_paired = lambda **kw: paired_rows
model = classes['ButtonMappingModel']()
controller = classes['SettingsController'](model, background_task_runner=lambda target, name: target())
controller._refresh_bridge_status = lambda: False
diagnostics = classes['DiagnosticsController'](controller, m.config.config_root(), auto_refresh=False)
diagnostics.refreshDiagnostics = lambda: None
for name, instance in [('SettingsController', controller), ('ButtonMappingModel', model), ('DiagnosticsController', diagnostics)]:
    classes['qmlRegisterSingletonInstance'](classes[name], 'MoteDeckSettings', 1, 0, name, instance)
engine = classes['QQmlApplicationEngine']()
warnings = []
engine.warnings.connect(lambda messages: warnings.extend(str(message) for message in messages))
engine.load(QUrl.fromLocalFile(str(m._qml_directory() / 'main.qml')))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
if os.environ.get('TEST_ISOLATED_ROOT'):
    assert '隔离测试' in window.title()
    assert not controller._launch_bridge_on_app_start
    controller.setLaunchBridgeOnAppStart(True)
    assert not controller._launch_bridge_on_app_start
    assert controller._config_root == Path(os.environ['TEST_ISOLATED_ROOT'])
window.setWidth(int(os.environ.get('REMOTE_SELECTION_WIDTH', '720')))
window.setHeight(int(os.environ.get('REMOTE_SELECTION_HEIGHT', '560')))
window.show()
app.processEvents()
def item(name):
    result = window.findChild(QObject, name)
    if result is None:
        pending, visited = [window], set()
        while pending:
            node = pending.pop()
            if node in visited:
                continue
            visited.add(node)
            if node.objectName() == name:
                result = node
                break
            pending.extend(node.children())
            if hasattr(node, 'childItems'):
                pending.extend(node.childItems())
    assert result is not None, name
    return result
def find_all(name, root=None):
    # window.findChild() only walks QObject parents, so item names owned by
    # Repeater delegates need an explicit childItems() traversal.
    import shiboken6
    found, seen, pending = [], set(), [window if root is None else root]
    while pending:
        node = pending.pop()
        children = list(node.children())
        child_items = getattr(node, 'childItems', None)
        if callable(child_items):
            children.extend(child_items())
        for child in children:
            try:
                key = shiboken6.Shiboken.getCppPointer(child)[0]
            except Exception:
                key = id(child)
            if key in seen:
                continue
            seen.add(key)
            if child.objectName() == name:
                found.append(child)
            pending.append(child)
    return found
def click(name):
    button = item(name)
    assert button.property('enabled'), name
    assert QMetaObject.invokeMethod(button, 'clicked'), name
    app.processEvents()

def popup_labels(name):
    combo = item(name)
    engine.globalObject().setProperty('probeCombo', engine.newQObject(combo))
    assert not engine.evaluate('probeCombo.popup.open()').isError()
    for _ in range(12):
        app.processEvents()
        window.grabWindow()
    result = engine.evaluate("""(function() {
        const labels = [];
        for (let i = 0; i < probeCombo.count; i++) {
            const row = probeCombo.popup.contentItem.itemAtIndex(i);
            if (row && row.contentItem.textFormat !== 0) throw new Error('device label must be plain text');
            labels.push(row ? row.contentItem.text : null);
        }
        return labels;
    })()""")
    assert not result.isError(), result.toString()
    labels = result.toVariant()
    screenshot_dir = os.environ.get('REMOTE_SELECTION_SCREENSHOT_DIR')
    if screenshot_dir and name == 'remoteDeviceCombo':
        assert window.grabWindow().save(str(Path(screenshot_dir) / 'paired-device-options.png'))
    assert not engine.evaluate('probeCombo.popup.close()').isError()
    app.processEvents()
    return labels

click('selectRemoteButton')
from PySide6.QtTest import QTest
for _ in range(50):
    app.processEvents()
    if item('remoteDeviceCombo').property('count') == 2 and not controller.remoteDevicesRefreshing:
        break
    QTest.qWait(10)
assert item('remoteDeviceDialog').property('visible')
assert controller.remoteSelectionMessage == ''
assert not item('remoteSelectionMessage').property('visible')
assert item('remoteDeviceHelpNote').property('lineCount') == 1
assert item('remoteDeviceHelpNote').property('text') == '切换会结束录音，各设备设置分别保留。'
assert not controller.activeRemoteKey
assert not item('useRemoteButton').property('enabled')
assert '请选择' in item('remoteDeviceCombo').property('displayText')
available_labels = popup_labels('remoteDeviceCombo')
assert available_labels == [selection.label(A), label_b], available_labels
assert window.findChild(QObject, 'addRemoteButton') is None
assert window.findChild(QObject, 'removeRemoteButton') is None
assert engine.evaluate('probeCombo.contentItem.textFormat').toInt() == 0

def choose(key):
    combo = item('remoteDeviceCombo')
    index = next(i for i, row in enumerate(controller.remoteDeviceChoices) if row['key'] == key)
    engine.globalObject().setProperty('probeChoice', engine.newQObject(combo))
    result = engine.evaluate('probeChoice.currentIndex = %d; probeChoice.activated(%d)' % (index, index))
    assert not result.isError(), result.toString()
    app.processEvents()

choose(A)
assert not controller.activeRemoteKey and not controller._remote_selection()['devices']
click('useRemoteButton')
assert controller.activeRemoteKey == A
choose(B)
assert controller.activeRemoteKey == A
assert popup_labels('remoteDeviceCombo') == [selection.label(A), label_b]
weights = engine.evaluate('[0, 1].map(i => probeCombo.popup.contentItem.itemAtIndex(i).contentItem.font.weight)').toVariant()
assert weights[0] > weights[1], weights
assert item('remoteDeviceCombo_effectiveMark_0').property('glyph') == '\uE73E'
# Browsing B does not move A's effective (bold/check) marker. Refresh preserves
# the draft by identity even if the operating system changes enumeration order.
assert item('remoteDeviceCombo').property('effectiveIndex') == 0
controller._on_remote_devices_ready(([paired_rows[1], paired_rows[0], paired_rows[2]], ''))
app.processEvents()
assert item('remoteDeviceCombo').property('currentIndex') == 0
assert item('remoteDeviceCombo').property('effectiveIndex') == 1
assert item('remoteDeviceDialog').property('pendingRemoteKey') == B
controller._on_remote_devices_ready((None, '读取失败'))
app.processEvents()
assert controller.activeRemoteKey == A
assert item('remoteDeviceDialog').property('pendingRemoteKey') == B
assert not item('useRemoteButton').property('enabled')
controller._on_remote_devices_ready(([paired_rows[0]], ''))
app.processEvents()
assert item('remoteDeviceCombo').property('currentIndex') == -1
assert not item('useRemoteButton').property('enabled')
controller._on_remote_devices_ready((paired_rows, ''))
app.processEvents()
assert item('remoteDeviceDialog').property('pendingRemoteKey') == B
click('closeRemoteDialogButton')
assert controller.activeRemoteKey == A
click('selectRemoteButton')
for _ in range(20):
    app.processEvents()
    QTest.qWait(5)
assert item('remoteDeviceDialog').property('pendingRemoteKey') == A
choose(B)
click('useRemoteButton')
assert controller.activeRemoteKey == B
assert controller.activeRemoteProfile == 'xiaomi-rc003'
click('closeRemoteDialogButton')
assert QMetaObject.invokeMethod(item('mappingTabButton'), 'pressed')
for _ in range(12):
    app.processEvents()
    window.grabWindow()
assert model.rowCount() == 13
assert 'RC003-remote-photo.png' in controller.photoSource
assert item('mappingChip_global') is not None
assert controller.mappingEditTarget == ''
assert item('addMappingAppButton').property('enabled')
assert item('editMapping_menu').property('enabled')
assert item('editMapping_tv').property('enabled')
assert item('photoSidebar').property('width') == 140
assert item('photoImage').property('height') == 400
assert item('mappingLines').property('z') == 2
if os.environ.get('REMOTE_SELECTION_SCREENSHOT_DIR'):
    assert window.grabWindow().save(str(Path(os.environ['REMOTE_SELECTION_SCREENSHOT_DIR']) / 'xiaomi-buttons.png'))
assert QMetaObject.invokeMethod(item('deviceTabButton'), 'pressed')
app.processEvents()
click('selectRemoteButton')
if os.environ.get('REMOTE_SELECTION_SCREENSHOT'):
    assert window.grabWindow().save(os.environ['REMOTE_SELECTION_SCREENSHOT'])
choose(A)
assert controller.activeRemoteKey == B
with mock.patch.object(controller, '_start_background_task'):
    click('refreshRemotesButton')
assert controller.remoteDevicesRefreshing
assert item('remoteDeviceDialog').property('dismissalEnabled')
click('closeRemoteDialogButton')
# A scan finishing after cancellation may refresh the cache, never the choice.
controller._on_remote_devices_ready((paired_rows, ''))
app.processEvents()
assert controller.activeRemoteKey == B
for _ in range(50):
    app.processEvents()
    if not item('remoteDeviceDialog').property('visible'):
        break
    QTest.qWait(10)
assert not item('remoteDeviceDialog').property('visible')
assert item('currentDeviceRow').property('height') == 132
controller.shutdownBackgroundTasks()
m._shutdown_diagnostics_workers()
assert not warnings, warnings
print(json.dumps({'journey': 'choose-confirm-refresh-switch-cancel', 'warnings': warnings}))
'''


class SelectionQmlTests(unittest.TestCase):
    def test_isolated_source_data_and_visible_title(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", TEST_ISOLATED_ROOT=directory,
                       MOTEDECK_DISABLE_LIVE_INPUT="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            result = subprocess.run([sys.executable, "-c", _QML_PROBE], env=env,
                                    capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((Path(directory) / 'config.json').is_file())

    def test_real_dialog_add_use_switch_remove(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, LOCALAPPDATA=directory, QT_QPA_PLATFORM="offscreen",
                       MOTEDECK_DISABLE_LIVE_INPUT="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            result = subprocess.run([sys.executable, "-c", _QML_PROBE], env=env,
                                    capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('"warnings": []', result.stdout)


_CLOSE_WHILE_BUSY_PROBE = _QML_PROBE.split("click('selectRemoteButton')")[0] + r'''
from PySide6.QtCore import QMetaObject
# 后台切换迟迟不返回时，X 与 Esc 仍必须能关掉弹窗。
controller._remote_feedback('正在结束旧设备的按键和录音…', busy=True)
click('selectRemoteButton')
for _ in range(8): app.processEvents()
dlg = item('remoteDeviceDialog')
assert dlg.property('dismissalEnabled')
assert item('closeRemoteDialogButton').property('enabled')
click('closeRemoteDialogButton')
for _ in range(8): app.processEvents()
assert not dlg.property('visible')
controller.shutdownBackgroundTasks()
m._shutdown_diagnostics_workers()
assert not warnings, warnings
print(json.dumps({'case': 'close-while-busy'}))
'''

_IMPORT_USER_PROBE = _QML_PROBE.split("click('selectRemoteButton')")[0] + r'''
from PySide6.QtCore import QMetaObject, QUrl
import tempfile, json
from motedeck import config as cfg, remote_selection as sel, remote_settings as rs
item('tabBar').setProperty('currentIndex', 3)
for _ in range(12): app.processEvents()
devices = [{'key': A, 'profile': sel.CHROMECAST_PROFILE},
           {'key': B, 'profile': sel.CHROMECAST_PROFILE}]
settings = cfg.load_config(cfg.config_path(cfg.config_root()))
settings[sel.KEY] = dict(settings.get(sel.KEY) or {}, schema=1, active=A, devices=devices)
cfg.save_config(cfg.config_path(cfg.config_root()), settings)
controller._config = settings
controller._on_remote_devices_ready((devices, ''))
controller.remoteSelectionChanged.emit()
for _ in range(8): app.processEvents()
controller._config['gain_db'] = 9
assert controller.recaptureRemoteUserSettings(A)
with tempfile.TemporaryDirectory() as td:
    source = os.path.join(td, 'source.json')
    export = os.path.join(td, 'export.json')
    result = controller.exportUserConfiguration(A, QUrl.fromLocalFile(source).toString())
    assert result['ok'], result
    assert os.path.isfile(source)
    # 用户页的导出/导入 FileDialog 必须读 Qt 6 的 selectedFile。
    click('exportRemoteUserButton1')
    for _ in range(8): app.processEvents()
    export_dialog = item('exportUserConfigurationDialog')
    assert export_dialog.property('visible')
    export_dialog.setProperty('selectedFile', QUrl.fromLocalFile(export))
    QMetaObject.invokeMethod(export_dialog, 'accepted')
    for _ in range(8): app.processEvents()
    assert os.path.isfile(export), item('userFeedbackText').property('text')

    click('importRemoteUserButton1')
    for _ in range(8): app.processEvents()
    import_dialog = item('importUserConfigurationDialog')
    assert import_dialog.property('visible')
    import_dialog.setProperty('selectedFile', QUrl.fromLocalFile(source))
    QMetaObject.invokeMethod(import_dialog, 'accepted')
    for _ in range(12): app.processEvents()
    confirm = item('userImportConfirmDialog')
    assert confirm.property('visible'), item('userFeedbackText').property('text')
    QMetaObject.invokeMethod(confirm, 'accept')
    for _ in range(8): app.processEvents()
stored = json.loads(cfg.config_path(cfg.config_root()).read_text(encoding='utf-8'))
assert stored[rs.STORE]['records'][B].get('gain_db') == 9, stored[rs.STORE]['records'].get(B)
controller.shutdownBackgroundTasks()
m._shutdown_diagnostics_workers()
assert not warnings, warnings
print(json.dumps({'case': 'user-config-file-dialogs'}))
'''

_OFFLINE_USER_CARD_PROBE = _QML_PROBE.split("click('selectRemoteButton')")[0] + r'''
from motedeck import config as cfg, remote_selection as sel
item('tabBar').setProperty('currentIndex', 3)
for _ in range(12): app.processEvents()
settings = cfg.load_config(cfg.config_path(cfg.config_root()))
settings[sel.KEY] = dict(settings.get(sel.KEY) or {}, schema=1, active=A,
                          devices=[{'key': B, 'profile': sel.CHROMECAST_PROFILE},
                                   {'key': A, 'profile': sel.CHROMECAST_PROFILE}])
cfg.save_config(cfg.config_path(cfg.config_root()), settings)
controller._config = settings
controller._on_remote_devices_ready(([{'key': A, 'profile': sel.CHROMECAST_PROFILE}], ''))
controller.remoteSelectionChanged.emit()
for _ in range(10): app.processEvents()
assert find_all('remoteUserRow0')
assert find_all('remoteUserRow1')
assert not find_all('remoteUserRow0')[0].property('dimmed')
assert find_all('remoteUserRow1')[0].property('dimmed')
desc = find_all('remoteUserRow1_descriptionLabel')[0]
assert '未连接' in desc.property('text'), desc.property('text')
controller.shutdownBackgroundTasks()
m._shutdown_diagnostics_workers()
assert not warnings, warnings
print(json.dumps({'case': 'offline-user-card'}))
'''


_SWITCH_FEEDBACK_PROBE = _QML_PROBE.split("click('selectRemoteButton')")[0] + r'''
from motedeck import config as cfg, remote_selection as sel
item('tabBar').setProperty('currentIndex', 3)
for _ in range(12): app.processEvents()
devices = [{'key': A, 'profile': sel.CHROMECAST_PROFILE},
           {'key': B, 'profile': sel.CHROMECAST_PROFILE}]
settings = cfg.load_config(cfg.config_path(cfg.config_root()))
settings[sel.KEY] = dict(settings.get(sel.KEY) or {}, schema=1, active=A, devices=devices)
cfg.save_config(cfg.config_path(cfg.config_root()), settings)
controller._config = settings
controller._on_remote_devices_ready((devices, ''))
controller.remoteSelectionChanged.emit()
for _ in range(8): app.processEvents()
controller.useRemoteDevice = lambda key: controller._remote_feedback(
    '旧设备未能正常停止，原选择保留。')
click('useRemoteUserButton1')
for _ in range(8): app.processEvents()
assert '旧设备未能正常停止' in item('userFeedbackText').property('text')
controller.shutdownBackgroundTasks()
m._shutdown_diagnostics_workers()
assert not warnings, warnings
print(json.dumps({'case': 'user-switch-feedback'}))
'''


class UserPageFileDialogTests(unittest.TestCase):
    def _run_probe(self, source: str) -> str:
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, LOCALAPPDATA=directory, QT_QPA_PLATFORM="offscreen",
                       TEST_ISOLATED_ROOT=directory, MOTEDECK_DISABLE_LIVE_INPUT="1",
                       PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            result = subprocess.run([sys.executable, "-c", source], env=env,
                                    capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_device_dialog_closes_while_backend_is_busy(self):
        self.assertIn('close-while-busy', self._run_probe(_CLOSE_WHILE_BUSY_PROBE))

    def test_user_config_import_and_export_use_selected_file(self):
        self.assertIn('user-config-file-dialogs', self._run_probe(_IMPORT_USER_PROBE))

    def test_offline_user_card_is_greyed_and_last(self):
        self.assertIn('offline-user-card', self._run_probe(_OFFLINE_USER_CARD_PROBE))

    def test_user_page_shows_switch_failure(self):
        self.assertIn('user-switch-feedback', self._run_probe(_SWITCH_FEEDBACK_PROBE))


class AutomaticMaintenanceTests(unittest.TestCase):
    """The no-click loop: only link flapping unpairs; restarts are separate."""

    from tests.test_qt_settings_app import SettingsControllerTests as _Fixture
    setUp = _Fixture.setUp
    tearDown = _Fixture.tearDown
    _make_controller = _Fixture._make_controller
    _wait_for_qt = _Fixture._wait_for_qt

    def _controller(self, *, profile=selection.CHROMECAST_PROFILE, connected=True):
        settings = config.default_config()
        settings[selection.KEY] = {
            "schema": 1, "active": A,
            "devices": [{"key": A, "profile": profile}],
        }
        config.save_config(config.config_path(config.config_root()), settings)
        controller, _ = self._make_controller()
        controller._on_remote_devices_ready((
            [{"key": A, "profile": profile}], ""))
        controller._refresh_remote_connection_states = lambda: None
        self._link(controller, connected)
        controller._refresh_bridge_status = lambda: True
        controller._set_bridge_running(True)
        controller._get_bridge_launch_busy = lambda: False
        controller._get_input_capture_in_use = lambda: False
        # Isolate the maintenance decision from the wall-clock restart guard.
        controller._automatic_restart_allowed = lambda now: False
        controller.refreshRemoteDevices = lambda: None
        return controller

    @staticmethod
    def _link(controller, connected):
        controller._remote_connection_states = {
            A: {"connected": connected, "present": connected}}

    @staticmethod
    def _repair_probe(controller):
        emitted = []
        controller._emit_background_result = (
            lambda signal, payload: emitted.append(payload))
        patch = mock.patch.object(
            bluetooth_repair, "repair_paired",
            return_value={"ok": True, "stage": "paired",
                          "detail": "已自动重新配对。"})
        return patch, emitted

    def _flap_sequence(self, controller, *, restart_needed=False):
        """connected -> paired -> connected -> paired -> connected in one window."""

        for value in (True, False, True, False, True):
            self._link(controller, value)
            controller.runAutomaticMaintenance(restart_needed)

    def _auto_switch_setup(self, keys):
        controller = self._controller()
        devices = [{"key": key, "profile": selection.CHROMECAST_PROFILE}
                   for key in keys]
        settings = config.load_config(config.config_path(config.config_root()))
        settings[selection.KEY] = {"schema": 1, "active": A, "devices": devices}
        config.save_config(config.config_path(config.config_root()), settings)
        controller._config = config.load_config(config.config_path(config.config_root()))
        controller._on_remote_devices_ready((devices, ""))
        controller._refresh_remote_connection_states = lambda: None
        controller._auto_switch_last_at = 0.0
        return controller

    def test_auto_switch_keeps_the_current_remote_when_both_are_connected(self):
        controller = self._auto_switch_setup((A, B))
        controller._remote_connection_states = {
            A: {"connected": True, "connected_at": 100.0},
            B: {"connected": True, "connected_at": 900.0},
        }
        with mock.patch.object(controller, "useRemoteDevice") as use:
            controller.runAutomaticMaintenance(False)
        use.assert_not_called()

    def test_auto_switch_picks_the_most_recently_connected_after_a_disconnect(self):
        third = selection.container_key("33333333-3333-4333-8333-333333333333")
        controller = self._auto_switch_setup((A, B, third))
        controller._remote_connection_states = {
            A: {"connected": False, "connected_at": 10.0},
            B: {"connected": True, "connected_at": 100.0},
            third: {"connected": True, "connected_at": 200.0},
        }
        with mock.patch.object(controller, "useRemoteDevice") as use:
            controller.runAutomaticMaintenance(False)
        use.assert_called_once_with(third)

    def test_auto_switch_cooldown_blocks_an_immediate_second_switch(self):
        controller = self._auto_switch_setup((A, B))
        controller._remote_connection_states = {
            A: {"connected": False, "connected_at": 10.0},
            B: {"connected": True, "connected_at": 200.0},
        }
        controller._auto_switch_last_at = time.time()
        with mock.patch.object(controller, "useRemoteDevice") as use:
            controller.runAutomaticMaintenance(False)
        use.assert_not_called()

    def test_auto_switch_is_blocked_during_application_exit(self):
        controller = self._auto_switch_setup((A, B))
        controller._remote_connection_states = {
            A: {"connected": False, "connected_at": 10.0},
            B: {"connected": True, "connected_at": 200.0},
        }
        controller._application_exit_requested = True
        with mock.patch.object(controller, "useRemoteDevice") as use:
            controller.runAutomaticMaintenance(False)
        use.assert_not_called()

    def test_remote_return_auto_starts_a_stopped_service(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        controller._idle_remote_monitor = SimpleNamespace(
            _selected_key=A,
            snapshot=lambda: {A: {"connected": True}},
            stop=lambda: None,
        )
        with mock.patch.object(controller, "_start_bridge_internal") as start:
            controller.runAutomaticMaintenance(False)
        # Auto start goes through the internal helper, not the manual slot
        # (which clears the user-stop latch).
        start.assert_called_once_with()

    def test_manual_stop_is_not_overridden_while_remote_stays_linked(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        controller._bridge_stopped_by_user = True
        controller._idle_remote_monitor = SimpleNamespace(
            _selected_key=A,
            snapshot=lambda: {A: {"connected": True}},
            stop=lambda: None,
        )
        with mock.patch.object(controller, "_start_bridge_internal") as start:
            controller.runAutomaticMaintenance(False)
        start.assert_not_called()

    def test_idle_monitor_rearms_after_remote_leaves(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        controller._idle_remote_monitor = SimpleNamespace(
            _selected_key=A,
            snapshot=lambda: {A: {"connected": False}},
            stop=lambda: None,
        )
        controller._bridge_stopped_by_user = True
        with mock.patch.object(controller, "_start_bridge_internal"):
            controller.runAutomaticMaintenance(False)
        # 2026-12-15: a manual stop is durable until an explicit Start click.
        self.assertTrue(controller._bridge_stopped_by_user)

    def test_idle_monitor_is_owned_by_settings_while_service_is_stopped(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        fake_monitor = mock.MagicMock()
        fake_monitor.start.return_value = True
        fake_monitor._selected_key = A
        with mock.patch.object(
            ble_connection_monitor, "RemoteConnectionMonitor",
            return_value=fake_monitor,
        ) as factory:
            controller.runAutomaticMaintenance(False)
        factory.assert_called_once()
        self.assertIs(controller._idle_remote_monitor, fake_monitor)
        fake_monitor.start.assert_called_once_with()
        controller._set_bridge_running(True)
        fake_monitor.stop.assert_called_once_with()
        self.assertIsNone(controller._idle_remote_monitor)

    def test_background_shutdown_stops_idle_remote_monitor(self):
        controller = self._controller(connected=False)
        fake_monitor = mock.MagicMock()
        controller._idle_remote_monitor = fake_monitor
        controller.shutdownBackgroundTasks()
        fake_monitor.stop.assert_called_once_with()
        self.assertIsNone(controller._idle_remote_monitor)

    def test_long_offline_auto_restores_stopped_service_without_remote_event(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        controller._bridge_desired_running = True
        controller._set_bridge_launch_phase("failed")
        controller._idle_remote_monitor = SimpleNamespace(
            _selected_key=A,
            running=True,
            snapshot=lambda: {A: {"connected": False}},
            stop=lambda: None,
        )
        with mock.patch.object(controller, "_start_bridge_internal") as start:
            controller.runAutomaticMaintenance(False)
        start.assert_called_once_with()
        self.assertGreater(controller._auto_restore_last_at, 0.0)

    def test_explicit_stop_keeps_service_down_without_remote_event(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        controller._refresh_bridge_status = lambda: False
        controller._bridge_desired_running = False
        controller._bridge_stopped_by_user = True
        controller._idle_remote_monitor = SimpleNamespace(
            _selected_key=A,
            running=True,
            snapshot=lambda: {A: {"connected": False}},
            stop=lambda: None,
        )
        with mock.patch.object(controller, "_start_bridge_internal") as start:
            controller.runAutomaticMaintenance(False)
        start.assert_not_called()

    def test_dead_advertisement_watcher_is_revived(self):
        controller = self._controller(connected=False)
        controller._advertisement_watcher_enabled = True
        old = mock.MagicMock()
        old.running = False
        new = mock.MagicMock()
        new.running = True
        new.start.return_value = True
        controller._advertisement_watcher = old
        with mock.patch.object(
            ble_advertisement_watcher, "AdvertisementWatcher",
            return_value=new,
        ) as factory:
            controller._sync_advertisement_watcher()
        factory.assert_called_once()
        old.stop.assert_called_once_with()
        new.start.assert_called_once_with()
        self.assertIs(controller._advertisement_watcher, new)

    def test_dead_idle_remote_monitor_is_revived(self):
        controller = self._controller(connected=False)
        controller._set_bridge_running(False)
        old = mock.MagicMock()
        old._selected_key = A
        old.running = False
        old.snapshot.return_value = {A: {"connected": False}}
        new = mock.MagicMock()
        new._selected_key = A
        new.running = True
        new.snapshot.return_value = {A: {"connected": False}}
        new.start.return_value = True
        controller._idle_remote_monitor = old
        with mock.patch.object(
            ble_connection_monitor, "RemoteConnectionMonitor",
            return_value=new,
        ) as factory:
            controller._sync_idle_remote_monitor()
        factory.assert_called_once()
        old.stop.assert_called_once_with()
        new.start.assert_called_once_with()
        self.assertIs(controller._idle_remote_monitor, new)

    def test_healthy_service_never_touches_pairing_or_restarts(self):
        controller = self._controller()
        with mock.patch.object(controller, "_begin_bridge_restart") as restart, \
                mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            controller.runAutomaticMaintenance(False)
        restart.assert_not_called()
        repair.assert_not_called()
        self.assertEqual(controller._auto_restart_attempts, 0)

    def test_restart_action_restarts_the_bridge_without_a_click(self):
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        with mock.patch.object(controller, "_begin_bridge_restart") as restart, \
                mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            controller.runAutomaticMaintenance(True)
        restart.assert_called_once_with(automatic=True)
        repair.assert_not_called()
        self.assertEqual(controller._auto_restart_attempts, 1)

    def test_single_reconnect_never_triggers_repair(self):
        controller = self._controller()
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for value in (False, True):
                self._link(controller, value)
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_disconnected_remote_never_triggers_repair(self):
        controller = self._controller(connected=False)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for _ in range(6):
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_unknown_connection_state_never_triggers_repair(self):
        controller = self._controller()
        self._link(controller, None)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for _ in range(6):
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_restart_failure_alone_does_not_repair(self):
        controller = self._controller()
        controller._set_bridge_launch_phase("failed")
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_exhausted_restart_budget_alone_does_not_repair(self):
        controller = self._controller()
        controller._auto_restart_attempts = (
            pairing_autofix.MAX_AUTO_RESTART_ATTEMPTS)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_flapping_triggers_automatic_repair(self):
        controller = self._controller()
        patch, emitted = self._repair_probe(controller)
        with patch as repair:
            self._flap_sequence(controller, restart_needed=True)
            repair.assert_called_once()
        self.assertEqual(emitted[0][0], A)
        self.assertTrue(emitted[0][3], "repair must be marked automatic")

    def test_flapping_on_a_healthy_service_also_repairs(self):
        controller = self._controller()
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            self._flap_sequence(controller, restart_needed=False)
            repair.assert_called_once()

    def test_bluetooth_button_stays_hidden_without_flapping(self):
        controller = self._controller()
        with mock.patch.object(bluetooth_repair, "repair_paired"):
            # A remote going out of range / being powered off is one ordinary
            # disconnect, not a flap, and must never expose the button.
            for value in (True, False, False, False, False, False):
                self._link(controller, value)
                controller.runAutomaticMaintenance(True)
        self.assertFalse(controller.bluetoothRepairNeeded)
        self.assertFalse(controller.bluetoothRepairBusy)
        self.assertEqual(controller.bluetoothStateText, "连接正常")

    def test_flapping_shows_the_button_and_starts_the_repair(self):
        controller = self._controller()
        patch, emitted = self._repair_probe(controller)
        with patch:
            self._flap_sequence(controller)
        self.assertTrue(controller.bluetoothRepairNeeded)
        self.assertTrue(controller.bluetoothRepairBusy)
        self.assertEqual(controller.bluetoothStateText, "正在修复配对…")
        self.assertEqual(emitted[0][0], A)
        self.assertTrue(emitted[0][3])

    def test_successful_repair_hides_the_button_again(self):
        controller = self._controller()
        patch, emitted = self._repair_probe(controller)
        with patch:
            self._flap_sequence(controller)
        controller._on_remote_repair_ready(emitted[0])
        self.assertFalse(controller.bluetoothRepairNeeded)
        self.assertFalse(controller.bluetoothRepairBusy)
        self.assertEqual(controller.bluetoothStateText, "连接正常")

    def test_failed_repair_keeps_the_button_for_manual_retry(self):
        controller = self._controller()
        emitted = []
        controller._emit_background_result = (
            lambda signal, payload: emitted.append(payload))
        patch = mock.patch.object(
            bluetooth_repair, "repair_paired",
            return_value={"ok": False, "stage": "error", "detail": "修复失败"})
        with patch:
            self._flap_sequence(controller)
        controller._on_remote_repair_ready(emitted[0])
        self.assertTrue(controller.bluetoothRepairNeeded)
        self.assertFalse(controller.bluetoothRepairBusy)
        self.assertEqual(controller.bluetoothStateText, "修复未成功，可重试")

    def test_non_chromecast_remote_is_never_repaired(self):
        controller = self._controller(profile=selection.RC003_PROFILE)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            self._flap_sequence(controller, restart_needed=True)
        repair.assert_not_called()

    def test_cooldown_stops_a_second_automatic_repair(self):
        controller = self._controller()
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            self._flap_sequence(controller)
            self.assertEqual(repair.call_count, 1)
            controller._on_remote_repair_ready((
                A, True,
                {"ok": True, "stage": "paired", "detail": "已自动重新配对。"},
                True,
            ))
            self._flap_sequence(controller)
            self.assertEqual(repair.call_count, 1)

    def test_in_flight_repair_is_not_started_twice(self):
        controller = self._controller()
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            self._flap_sequence(controller)
            controller.runAutomaticMaintenance(True)
            repair.assert_called_once()

    def test_successful_automatic_repair_resets_budget_and_restarts_now(self):
        controller = self._controller()
        controller._auto_restart_attempts = 2
        controller._auto_restart_last_at = 999.0
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": True, "stage": "paired", "detail": "已自动重新配对。"},
                True,
            ))
        self.assertEqual(controller._auto_restart_attempts, 0)
        self.assertEqual(controller._auto_restart_last_at, 0.0)
        self.assertFalse(controller._remote_repair_restart_pending)
        # No longer waits for a device scan that a broken pairing prevents.
        single_shot.assert_called_once()

    def test_failure_ceiling_allows_many_automatic_retries(self):
        self.assertGreaterEqual(
            pairing_autofix.MAX_CONSECUTIVE_REPAIR_FAILURES, 8)
        controller = self._controller()
        failure = {"ok": False, "stage": "scan_timeout",
                   "detail": "没有发现遥控器广播。"}
        for _ in range(pairing_autofix.MAX_CONSECUTIVE_REPAIR_FAILURES - 1):
            controller._on_remote_repair_ready((A, True, failure, True))
        self.assertNotIn("已连续多次自动修复失败",
                         controller.remoteSelectionMessage)
        self.assertFalse(
            pairing_autofix.repairs_exhausted(controller._autofix_state, A))
        controller._on_remote_repair_ready((A, True, failure, True))
        self.assertIn("已连续多次自动修复失败", controller.remoteSelectionMessage)
        self.assertTrue(
            pairing_autofix.repairs_exhausted(controller._autofix_state, A))

    def test_manual_repair_also_rebaselines_the_automatic_policy(self):
        controller = self._controller()
        controller._on_remote_repair_ready((
            A, True,
            {"ok": True, "stage": "paired", "detail": "已自动重新配对。"},
            False,
        ))
        self.assertTrue(
            controller._autofix_state["devices"][A]["awaiting_baseline"])
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for value in (False, True, False, True):
                self._link(controller, value)
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_stale_hid_host_shows_the_button_and_starts_a_repair(self):
        # Real Win10 machines often report Aep.IsConnected as null. The
        # bridge's own diagnosis must still bring the tile to life.
        controller = self._controller()
        controller._raw_input_state = "chromecast_source_unconfirmed"
        self._link(controller, None)
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            for _ in range(3):
                controller.runAutomaticMaintenance(True)
        self.assertTrue(controller.bluetoothRepairNeeded)
        repair.assert_called_once()

    def test_stale_hid_host_stops_the_endless_restart_loop(self):
        controller = self._controller()
        controller._raw_input_state = "chromecast_source_unconfirmed"
        controller._automatic_restart_allowed = lambda now: True
        controller._automatic_repair_due = lambda *args, **kwargs: False
        with mock.patch.object(controller, "_begin_bridge_restart") as restart:
            for _ in range(3):
                controller.runAutomaticMaintenance(True)
            restart.reset_mock()
            for _ in range(4):
                controller.runAutomaticMaintenance(True)
        restart.assert_not_called()

    def test_out_of_range_remote_never_shows_the_repair_button(self):
        controller = self._controller()
        controller._raw_input_state = "not_used"
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for value in (True, False, False, False, False):
                self._link(controller, value)
                controller.runAutomaticMaintenance(True)
        self.assertFalse(controller.bluetoothRepairNeeded)
        repair.assert_not_called()

    def test_capture_failed_from_a_sleeping_remote_never_unpairs(self):
        # capture_failed is the client default/catch-all reason: pipe failures,
        # cleanup failures and a remote that is simply asleep all land here.
        # It may stop the restart loop but must never trigger UnpairAsync.
        controller = self._controller()
        controller._raw_input_state = "chromecast_capture_failed"
        patch, emitted = self._repair_probe(controller)
        with patch as repair:
            for _ in range(8):
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()
        self.assertEqual(emitted, [])
        self.assertFalse(controller.bluetoothRepairNeeded)

    def test_source_unconfirmed_still_guards_the_restart_loop(self):
        # source_unconfirmed is the bridge's positive "paired but unconfirmed"
        # diagnosis and remains a repair trigger (gated by seen_connected and
        # the 15-minute cooldown). It must always stop the 20-second restart
        # loop regardless of what the repair gate decides.
        controller = self._controller()
        controller._raw_input_state = "chromecast_source_unconfirmed"
        controller._automatic_repair_due = lambda *args, **kwargs: False
        with mock.patch.object(controller, "_begin_bridge_restart") as restart:
            for _ in range(8):
                controller.runAutomaticMaintenance(True)
        restart.assert_not_called()

    def test_identity_mismatch_triggers_the_repair_path(self):
        controller = self._controller()
        controller._raw_input_state = "chromecast_input_identity_unconfirmed"
        patch, emitted = self._repair_probe(controller)
        with patch as repair:
            for _ in range(4):
                controller.runAutomaticMaintenance(True)
        repair.assert_called_once()
        self.assertTrue(emitted)

    def test_manual_repair_works_without_a_successful_device_scan(self):
        controller = self._controller()
        controller._remote_devices = []
        controller._remote_scan_valid = False
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            controller.repairRemotePairing(A)
        repair.assert_called_once()

    def test_removed_pairing_restarts_the_bridge_even_when_repair_fails(self):
        controller = self._controller()
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "scan_timeout",
                 "detail": "旧配对已移除，但没有发现遥控器广播。"},
                True,
            ))
        single_shot.assert_called_once()
        self.assertTrue(controller.bluetoothRepairNeeded)
        self.assertEqual(
            controller.bluetoothStateText, "旧配对已移除，请重新添加设备")
        self.assertIn("服务已重新启动", controller.remoteSelectionMessage)

    def test_manual_failed_repair_guides_the_user_to_add_the_device(self):
        controller = self._controller()
        with mock.patch.object(
            controller, "openBluetoothSettings"
        ) as opener, mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ):
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "pair_failed",
                 "detail": "旧配对已移除，自动重新配对没有成功。"},
                False,
            ))
        opener.assert_called_once_with()
        self.assertIn("添加蓝牙或其他设备", controller.remoteSelectionMessage)

    def test_repair_failure_before_the_unpair_does_not_restart(self):
        controller = self._controller()
        controller._remote_battery_level = 90
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "unpair_failed",
                 "detail": "移除 Windows 配对失败。"},
                True,
            ))
        single_shot.assert_not_called()

    def test_no_advertisement_does_not_restart_or_count_as_a_failure(self):
        # 扫描优先：未发现广播时配对没动，电量正常就不必重启服务，
        # 也不能计入连续失败去退避到 60 分钟。
        controller = self._controller()
        controller._remote_battery_level = 90
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot, mock.patch.object(
            controller, "openBluetoothSettings"
        ) as opener:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "no_advertisement",
                 "detail": "未发现遥控器广播，Windows 配对保持不变。"},
                True,
            ))
        single_shot.assert_not_called()
        opener.assert_not_called()
        self.assertEqual(
            controller.bluetoothStateText, "未发现遥控器广播，配对未改动")
        self.assertFalse(controller.bluetoothRepairNeeded)
        self.assertNotIn("重新添加", controller.remoteSelectionMessage)
        self.assertNotIn("服务已重新启动", controller.remoteSelectionMessage)
        row = controller._autofix_state["devices"][A]
        self.assertEqual(row["consecutive_failures"], 0)

    def test_no_op_manual_repair_never_starts_the_15_minute_cooldown(self):
        # 2026-11-20 field log: four manual clicks ended in no_advertisement /
        # unpair_failed; every one of them started a 15-minute cooldown and
        # blocked the automatic path. No Windows pairing was changed.
        controller = self._controller()
        controller._remote_battery_level = 90
        for stage in ("no_advertisement", "unpair_failed"):
            with self.subTest(stage=stage):
                controller._autofix_state = pairing_autofix.empty_state()
                pairing_autofix.mark_previously_connected(
                    controller._autofix_state, A)
                controller._on_remote_repair_ready((
                    A, True,
                    {"ok": False, "stage": stage, "detail": "配对未改动"},
                    False,
                ))
                row = controller._autofix_state["devices"][A]
                self.assertEqual(row["last_repair_at"], 0.0)
                self.assertGreater(row["last_attempt_at"], 0.0)
                self.assertEqual(row["consecutive_failures"], 0)
                self.assertEqual(
                    pairing_autofix.repair_gate(
                        controller._autofix_state, A,
                        now=row["last_attempt_at"] + 1),
                    "retry_cooldown",
                )

    def test_persistent_mismatch_triggers_after_a_service_restart(self):
        controller = self._controller()
        pairing_autofix.observe_identity_mismatch(
            controller._autofix_state, A, True,
            now=time.time() - pairing_autofix.BROKEN_PERSIST_SECONDS - 1)
        controller._pairing_broken_polls = 0
        controller._raw_input_state = "chromecast_source_unconfirmed"
        patch, _ = self._repair_probe(controller)
        with patch as repair:
            controller.runAutomaticMaintenance(True)
        repair.assert_called_once()

    def test_reconnect_automatically_restarts_the_bridge(self):
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        controller._remote_connected_at = time.time()
        controller._handled_connected_at = None
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot, mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            controller.runAutomaticMaintenance(True)
        single_shot.assert_called_once()
        log.assert_any_call("reconnect", "restart")
        self.assertGreater(controller._repair_followup_until, time.time())

    def test_same_reconnect_is_not_handled_twice(self):
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        stamp = time.time()
        controller._remote_connected_at = stamp
        controller._handled_connected_at = stamp
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            for _ in range(3):
                # No separate device-page restart action here: this case only
                # checks that the same AEP reconnect stamp is not reprocessed.
                controller.runAutomaticMaintenance(False)
        single_shot.assert_not_called()

    def test_aep_disconnect_clears_stale_connected_and_battery(self):
        controller = self._controller()
        controller._set_bridge_connected(True)
        controller._remote_battery_level = 88
        fake_status = {
            "devices": {
                A: {"connected": False, "present": True, "signal": None,
                    "connected_at": None},
            },
        }
        with mock.patch.object(
            bluetooth_repair, "repair_paired"
        ), mock.patch.object(
            ble_connection_monitor, "read_status", return_value=fake_status
        ):
            type(controller)._refresh_remote_connection_states(controller)
        self.assertFalse(controller.bridgeConnected)
        self.assertIsNone(controller._remote_battery_level)

    def test_fresh_unreadable_link_state_is_not_shown_as_connected(self):
        # 现场日志：系统显示「已配对」，状态文件里 connected=null。新鲜的
        # null 不能冒充「已连接 / 连接中」，必须按断开纠正徽章和电量。
        controller = self._controller()
        controller._set_bridge_connected(True)
        controller._remote_battery_level = 77
        fake_status = {
            "devices": {
                A: {"connected": None, "present": True, "signal": None,
                    "connected_at": None},
            },
        }
        with mock.patch.object(
            ble_connection_monitor, "read_status", return_value=fake_status
        ):
            type(controller)._refresh_remote_connection_states(controller)
        self.assertTrue(controller.remoteOsLinkDisconnected)
        self.assertFalse(controller.bridgeConnected)
        self.assertIsNone(controller._remote_battery_level)

    def test_no_monitor_observation_does_not_claim_disconnect(self):
        # 监视器没在跑（空状态 / 文件过期）时不能把正常连接误判成断开。
        controller = self._controller()
        controller._set_bridge_connected(True)
        with mock.patch.object(
            ble_connection_monitor, "read_status", return_value=None
        ):
            type(controller)._refresh_remote_connection_states(controller)
        self.assertFalse(controller.remoteOsLinkDisconnected)
        self.assertTrue(controller.bridgeConnected)

    def test_stale_bridge_state_cannot_resurrect_connected_chip(self):
        controller = self._controller()
        controller._aep_disconnected = True
        controller._set_bridge_connected(True)
        self.assertFalse(controller.bridgeConnected)
        controller._aep_disconnected = False
        controller._set_bridge_connected(True)
        self.assertTrue(controller.bridgeConnected)

    def test_signal_gauge_uses_real_value_and_hides_without_one(self):
        controller = self._controller()
        controller._remote_signal_strength = 68
        self.assertEqual(controller.remoteSignalStrength, 68)
        # No fabricated link-quality fallback: without a real AEP reading the
        # gauge is hidden so battery telemetry cannot masquerade as signal.
        controller._remote_signal_strength = None
        controller._remote_battery_level = 90
        self.assertEqual(controller.remoteSignalStrength, -1)
        controller._remote_battery_level = None
        self.assertEqual(controller.remoteSignalStrength, -1)

    def test_manual_repair_button_only_when_automation_is_blocked(self):
        controller = self._controller()
        controller._bluetooth_repair_needed = False
        self.assertFalse(controller.bluetoothManualRepairAvailable)
        controller._bluetooth_repair_needed = True
        controller._autofix_state = pairing_autofix.empty_state()
        pairing_autofix.record_repair(controller._autofix_state, A, ok=True)
        # Successful repair starts a cooldown; automation cannot act again.
        self.assertTrue(controller.bluetoothManualRepairAvailable)

    def test_remote_user_profiles_follow_paired_devices(self):
        controller = self._controller()
        self.assertTrue(controller.autoSwitchRemoteUser)
        rows = controller.remoteUserProfiles
        self.assertTrue(any(row["key"] == A for row in rows))
        controller.setRemoteUserName(A, "张三的遥控")
        self.assertEqual(
            controller._config.get("remote_users", {}).get(A), "张三的遥控")
        self.assertTrue(any(
            row["key"] == A and row["name"] == "张三的遥控"
            for row in controller.remoteUserProfiles))

    def test_active_user_name_follows_the_selected_remote(self):
        controller = self._controller()
        self.assertEqual(controller.activeRemoteUserName, "")
        controller.setRemoteUserName(A, "小明的方案")
        self.assertEqual(controller.activeRemoteUserName, "小明的方案")

    def test_voice_keys_switch_with_the_active_user(self):
        controller = self._controller()
        devices = [{"key": key, "profile": selection.CHROMECAST_PROFILE}
                   for key in (A, B)]
        settings = config.load_config(config.config_path(config.config_root()))
        settings[selection.KEY] = {"schema": 1, "active": A, "devices": devices}
        config.save_config(config.config_path(config.config_root()), settings)
        config.save_voice_key_records(
            config.config_path(config.config_root()), A,
            [{"id": 1, "name": "甲遥控的语音键"}])
        config.save_voice_key_records(
            config.config_path(config.config_root()), B,
            [{"id": 1, "name": "乙遥控的语音键"}])
        settings = config.load_config(config.config_path(config.config_root()))
        settings["voice_key_configs"] = config.voice_key_configs_for(settings, A)
        config.save_config(config.config_path(config.config_root()), settings)
        controller._config = config.load_config(config.config_path(config.config_root()))
        controller._on_remote_devices_ready((devices, ""))
        controller._refresh_bridge_status = lambda: False
        self.assertEqual(
            config.voice_key_configs(controller._config)[0]["name"], "甲遥控的语音键")
        controller.useRemoteDevice(B)
        self.assertEqual(controller.activeRemoteKey, B)
        self.assertEqual(
            config.voice_key_configs(controller._config)[0]["name"], "乙遥控的语音键")

    def test_offline_saved_user_stays_visible_and_sorts_last(self):
        controller = self._controller()
        settings = config.load_config(config.config_path(config.config_root()))
        settings[selection.KEY]["devices"] = [
            {"key": B, "profile": selection.CHROMECAST_PROFILE},
            {"key": A, "profile": selection.CHROMECAST_PROFILE},
        ]
        config.save_config(config.config_path(config.config_root()), settings)
        controller._config = settings
        controller._on_remote_devices_ready((
            [{"key": A, "profile": selection.CHROMECAST_PROFILE}], ""))
        rows = controller.remoteUserProfiles
        self.assertEqual([row["key"] for row in rows], [A, B])
        self.assertTrue(rows[0]["connected"])
        self.assertTrue(rows[0]["canUse"])
        self.assertFalse(rows[1]["connected"])
        self.assertFalse(rows[1]["canUse"])
        self.assertIn("本次未找到", rows[1]["label"])

    def test_recapture_saves_current_settings_to_the_target_user(self):
        controller = self._controller()
        controller._config["gain_db"] = 3
        self.assertTrue(controller.recaptureRemoteUserSettings(B))
        root = Path(config.config_root())
        stored = json.loads(
            config.config_path(root).read_text(encoding="utf-8"))
        record = stored[remote_settings.STORE]["records"][B]
        self.assertEqual(record.get("gain_db"), 3)
        # 当前选中遥控不能被悄悄改掉，它的记录也不受影响。
        self.assertEqual(controller.activeRemoteKey, A)
        self.assertNotIn("gain_db", stored[remote_settings.STORE]["records"].get(A, {}))

    def test_recapture_rejects_invalid_key(self):
        controller = self._controller()
        self.assertFalse(controller.recaptureRemoteUserSettings("not-a-key"))

    def test_cross_user_import_requires_confirmation(self):
        controller = self._controller()
        profile = selection.CHROMECAST_PROFILE
        devices = [{"key": A, "profile": profile}, {"key": B, "profile": profile}]
        settings = config.load_config(config.config_path(config.config_root()))
        settings[selection.KEY]["devices"] = devices
        config.save_config(config.config_path(config.config_root()), settings)
        controller._config = settings
        controller._on_remote_devices_ready((devices, ""))
        controller._config["gain_db"] = 9
        self.assertTrue(controller.recaptureRemoteUserSettings(A))
        document = controller._build_user_configuration(A)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "user.json"
            settings_controller.app_profiles.write_user_configuration(path, document)
            result = controller.importUserConfiguration(B, str(path), False)
            self.assertFalse(result["ok"], result)
            self.assertTrue(result["needsConfirmation"], result)
            result = controller.importUserConfiguration(B, str(path), True)
            self.assertTrue(result["ok"], result)
        stored = json.loads(
            config.config_path(config.config_root()).read_text(encoding="utf-8"))
        self.assertEqual(
            stored[remote_settings.STORE]["records"][B].get("gain_db"), 9)
        self.assertEqual(controller.activeRemoteKey, A)

    def test_radio_ambiguous_cannot_drive_the_restart_loop(self):
        controller = self._controller()
        controller._raw_input_state = "chromecast_radio_ambiguous"
        self.assertTrue(controller._pairing_host_unconfirmed())
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot, mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            controller.runAutomaticMaintenance(True)
        single_shot.assert_not_called()
        log.assert_not_called()

    def test_connected_bubble_fires_once_with_user_and_battery(self):
        controller = self._controller()
        controller.setRemoteUserName(A, "Jacken")
        emitted = []
        controller.remoteConnectedNotificationRequested.connect(
            lambda text: emitted.append(text))
        controller._set_bridge_connected(True)
        self.assertEqual(emitted, [])  # 电量未到位不算可用
        controller._set_bridge_input_states(types.SimpleNamespace(
            raw_input_state="configured", hid_tap_state="ready",
            voice_key_physicalizer_state="not_required",
            battery_level=76, remote_model=""))
        self.assertEqual(len(emitted), 1)
        self.assertIn("Jacken", emitted[0])
        self.assertIn("已连接", emitted[0])
        self.assertIn("76%", emitted[0])
        # 同一连接重复刷新不再弹。
        controller._set_bridge_input_states(types.SimpleNamespace(
            raw_input_state="configured", hid_tap_state="ready",
            voice_key_physicalizer_state="not_required",
            battery_level=75, remote_model=""))
        self.assertEqual(len(emitted), 1)
        # 断开后重新武装，下次连接再弹一次。
        controller._set_bridge_connected(False)
        controller.setRemoteUserName(A, "")
        controller._set_bridge_connected(True)
        self.assertEqual(len(emitted), 2)
        self.assertIn(A[:6].upper(), emitted[1])

    def test_current_device_name_includes_unique_key_prefix(self):
        controller = self._controller()
        label = controller.currentRemoteModelName
        self.assertIn(A[:6].upper(), label)

    def test_fake_connection_triggers_repair_within_seconds(self):
        # Windows 显示「已连接」但电量组件没显示：3 秒内必须自动修复。
        controller = self._controller(connected=True)
        controller._remote_battery_level = None
        controller._battery_missing_since = (
            time.time() - settings_controller.FAKE_CONNECTION_GRACE_SECONDS - 1)
        patch, emitted = self._repair_probe(controller)
        with patch as repair:
            controller.runAutomaticMaintenance(True)
        repair.assert_called_once()
        self.assertTrue(emitted[0][3])

    def test_disconnected_remote_keeps_the_long_battery_grace(self):
        controller = self._controller(connected=False)
        controller._remote_battery_level = None
        controller._battery_missing_since = (
            time.time() - settings_controller.FAKE_CONNECTION_GRACE_SECONDS - 1)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_missing_battery_triggers_automatic_repair_after_grace(self):
        # 用户现场判据：Windows 显示「已连接」但右下角电量组件不显示时，
        # 遥控器实际不可用，必须自动执行修复。
        controller = self._controller()
        controller._remote_battery_level = None
        controller._battery_missing_since = (
            time.time() - settings_controller.BATTERY_MISSING_GRACE_SECONDS - 1)
        patch, emitted = self._repair_probe(controller)
        with patch as repair, mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            controller.runAutomaticMaintenance(True)
        repair.assert_called_once()
        self.assertTrue(emitted[0][3], "battery trigger must run automatically")
        log.assert_any_call("battery_missing", "auto_trigger")

    def test_present_battery_never_triggers_a_repair(self):
        controller = self._controller()
        controller._remote_battery_level = 100
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for _ in range(8):
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_battery_missing_with_bridge_stopped_does_not_repair(self):
        controller = self._controller()
        controller._remote_battery_level = None
        controller._set_bridge_running(False)
        controller._battery_missing_since = (
            time.time() - settings_controller.BATTERY_MISSING_GRACE_SECONDS - 1)
        with mock.patch.object(bluetooth_repair, "repair_paired") as repair:
            for _ in range(4):
                controller.runAutomaticMaintenance(True)
        repair.assert_not_called()

    def test_unverified_after_unpair_still_restarts_the_bridge(self):
        # unverified 属于 STAGES_AFTER_UNPAIR：旧配对已移除，即使枚举超时
        # 也必须先重启服务，不能让用户卡在「已移除但未重加」。
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "unverified",
                 "detail": "配对已完成，等待服务确认。"},
                False,
            ))
        single_shot.assert_called_once()
        self.assertEqual(controller.bluetoothStateText, "配对已完成，等待服务确认")

    def test_online_noop_repair_with_missing_battery_restarts_the_bridge(self):
        # 遥控仍在线、配对未变化但电量缺失时，也要重建 GATT/电量订阅。
        controller = self._controller()
        controller._remote_battery_level = None
        controller._automatic_restart_allowed = lambda now: True
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "unavailable",
                 "detail": "设备暂不可访问。"},
                False,
            ))
        single_shot.assert_called_once()
        self.assertIn("电量未上报，服务已重新启动",
                      controller.remoteSelectionMessage)
        self.assertGreater(controller._auto_restart_attempts, 0)

    def test_no_advertisement_offline_never_restarts_or_follows_up(self):
        # 2026-12-15: no remote at home + no broadcast is the normal idle
        # state. It must not restart the bridge or open a 300s follow-up.
        controller = self._controller(connected=False)
        controller._remote_battery_level = None
        controller._automatic_restart_allowed = lambda now: True
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot:
            controller._on_remote_repair_ready((
                A, True,
                {"ok": False, "stage": "no_advertisement",
                 "detail": "未发现遥控器广播，Windows 配对保持不变。"},
                True,
            ))
        single_shot.assert_not_called()
        self.assertEqual(controller._repair_followup_until, 0.0)
        self.assertEqual(controller._auto_restart_attempts, 0)
        self.assertNotIn("服务已重新启动", controller.remoteSelectionMessage)

    def test_full_automatic_followup_restarts_until_battery_appears(self):
        # 修复完成后不需要再点任何按钮：监控重连、自动重启服务。
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        controller._remote_battery_level = None
        controller._on_remote_repair_ready((
            A, True, {"ok": True, "stage": "paired", "detail": "已自动重新配对。"},
            True,
        ))
        self.assertGreater(controller._repair_followup_until, time.time())
        controller._repair_followup_last_restart = time.time() - 21
        controller._auto_restart_attempts = 0
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot, mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            controller.runAutomaticMaintenance(True)
        single_shot.assert_called_once()
        log.assert_any_call("reconnect_followup", "restart")

    def test_full_automatic_followup_stops_when_remote_is_usable(self):
        controller = self._controller()
        controller._remote_battery_level = 90
        controller._repair_followup_until = time.time() + 300
        controller._bluetooth_repair_needed = True
        with mock.patch(
            "motedeck.qt_settings_controller.QTimer.singleShot"
        ) as single_shot, mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            controller.runAutomaticMaintenance(True)
        single_shot.assert_not_called()
        self.assertEqual(controller._repair_followup_until, 0.0)
        self.assertFalse(controller._bluetooth_repair_needed)
        log.assert_any_call("reconnect_followup", "connected")

    def test_full_automatic_followup_restart_budget_is_bounded(self):
        controller = self._controller()
        controller._automatic_restart_allowed = lambda now: True
        controller._remote_battery_level = None
        controller._repair_followup_until = time.time() + 300
        controller._repair_followup_last_restart = time.time() - 60
        controller._auto_restart_attempts = 3
        controller._battery_missing_since = 0.0
        with mock.patch.object(
            controller, "_log_pairing_repair"
        ) as log:
            for _ in range(4):
                controller.runAutomaticMaintenance(True)
        self.assertNotIn(mock.call("reconnect_followup", "restart"), log.call_args_list)


if __name__ == "__main__":
    unittest.main()
