"""Contract tests for SelectedDevice.open() device-bound identity.

2026-11-19 field logs: after a repair reported paired/ok the bridge still
failed device_open with source_unconfirmed. Win10/BARROT stacks can disagree
between the WinRT AEP ContainerId and the PnP ContainerId saved in config.
Selection must bind on a ContainerId belonging to the device itself - never
on a display name - so two same-model remotes cannot be crossed.
"""

import asyncio
import sys
import types
import unittest
import uuid
from unittest import mock

from motedeck import chromecast_device_windows, remote_selection
from motedeck.chromecast_pipe_windows import PipeError

KEY = "a" * 64
OTHER = "b" * 64
PXP = "c" * 64
NAME = "Chromecast Remote"

PNP_GUID = uuid.UUID("11111111-1111-1111-1111-111111111111")
AEP_GUID = uuid.UUID("22222222-2222-2222-2222-222222222222")
WRONG_GUID = uuid.UUID("33333333-3333-3333-3333-333333333333")


def fake_winrt_modules(infos, adapter=None):
    bluetooth = types.ModuleType("winrt.windows.devices.bluetooth")

    class BluetoothAdapter:
        @staticmethod
        async def get_default_async():
            return adapter if adapter is not None else types.SimpleNamespace(
                device_id="radio-1")

    class BluetoothLEDevice:
        @staticmethod
        def get_device_selector_from_pairing_state(paired):
            return "paired"

        @staticmethod
        async def from_id_async(device_id):
            return types.SimpleNamespace(device_id=device_id, close=lambda: None)

    bluetooth.BluetoothAdapter = BluetoothAdapter
    bluetooth.BluetoothLEDevice = BluetoothLEDevice

    enumeration = types.ModuleType("winrt.windows.devices.enumeration")

    class DeviceInformation:
        @staticmethod
        async def find_all_async_aqs_filter_and_additional_properties(selector, props):
            return infos

    enumeration.DeviceInformation = DeviceInformation

    system = types.ModuleType("winrt.system")

    def unbox_guid(value):
        return value

    system.unbox_guid = unbox_guid

    return {
        "winrt.windows.devices.bluetooth": bluetooth,
        "winrt.windows.devices.enumeration": enumeration,
        "winrt.system": system,
    }


def make_info(*, pnp=None, aep=None, name=NAME, device_id="device-1"):
    properties = {}
    if pnp is not None:
        properties["System.Devices.ContainerId"] = pnp
    if aep is not None:
        properties["System.Devices.Aep.ContainerId"] = aep
    return types.SimpleNamespace(name=name, id=device_id, properties=properties)


class DeviceBoundKeyTests(unittest.TestCase):
    def test_both_container_ids_are_digested_from_the_same_device(self):
        info = make_info(pnp=PNP_GUID, aep=AEP_GUID)
        keys = chromecast_device_windows.SelectedDevice._device_bound_keys(info)
        self.assertEqual(keys, {
            remote_selection.container_key(PNP_GUID),
            remote_selection.container_key(AEP_GUID),
        })

    def test_missing_and_unreadable_properties_are_ignored(self):
        info = make_info(pnp=WRONG_GUID, aep="not-a-guid")
        keys = chromecast_device_windows.SelectedDevice._device_bound_keys(info)
        self.assertEqual(keys, {remote_selection.container_key(WRONG_GUID)})


class DeviceOpenTests(unittest.TestCase):
    def _open(self, infos, *, expect_ok, adapter=..., reason="source_unconfirmed"):
        device = chromecast_device_windows.SelectedDevice(KEY)
        modules = fake_winrt_modules(
            infos, adapter=None if adapter is None else types.SimpleNamespace(
                device_id="radio-1"))
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(
                    device, "_resolve_input", mock.AsyncMock(return_value=0x29)):
            if expect_ok:
                asyncio.run(device.open())
            else:
                with self.assertRaises(PipeError) as caught:
                    asyncio.run(device.open())
                self.assertEqual(str(caught.exception), reason)
        return device

    def test_pnp_container_id_matches_even_when_aep_diverges(self):
        # The 2026-11-19 field shape: saved key is the PnP container.
        info = make_info(pnp=PNP_GUID, aep=AEP_GUID)
        with mock.patch.object(
            remote_selection, "container_key",
            side_effect=lambda value: KEY if value is PNP_GUID else OTHER,
        ):
            self._open([info], expect_ok=True)

    def test_aep_container_id_still_matches_on_a_healthy_stack(self):
        info = make_info(aep=AEP_GUID)
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            self._open([info], expect_ok=True)

    def test_device_with_only_a_wrong_container_id_fails_closed(self):
        info = make_info(pnp=WRONG_GUID, aep=AEP_GUID)
        with mock.patch.object(
            remote_selection, "container_key", return_value=OTHER):
            self._open([info], expect_ok=False, reason="device_not_found")

    def test_same_name_different_device_never_falls_back(self):
        # Two same-model remotes; only the *other* one is visible via WinRT.
        info = make_info(pnp=WRONG_GUID, aep=AEP_GUID, device_id="other")
        with mock.patch.object(
            remote_selection, "container_key", return_value=OTHER):
            self._open([info], expect_ok=False, reason="device_not_found")

    def test_two_devices_both_matching_fails_closed_as_ambiguous(self):
        first = make_info(pnp=PNP_GUID, device_id="one")
        second = make_info(pnp=AEP_GUID, device_id="two")
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            self._open([first, second], expect_ok=False, reason="device_ambiguous")

    def test_wrong_name_fails_closed_even_with_matching_id(self):
        info = make_info(aep=AEP_GUID, name="Other Remote")
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            self._open([info], expect_ok=False)

    def test_win10_null_default_adapter_does_not_kill_the_receiver(self):
        # 现场 Win10 19045：get_default_async() 返回 None，但设备已在系统
        # 已连接列表里。此前这里抛 radio_ambiguous，服务被反复重启仍不可用。
        info = make_info(aep=AEP_GUID)
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            device = self._open([info], expect_ok=True, adapter=None)
        self.assertTrue(remote_selection.valid_key(device.radio))

    def test_null_adapter_radio_token_is_stable_and_device_bound(self):
        info = make_info(aep=AEP_GUID)
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            first = self._open([info], expect_ok=True, adapter=None).radio
            second = self._open([info], expect_ok=True, adapter=None).radio
        self.assertEqual(first, second)
        with mock.patch.object(
            remote_selection, "container_key", return_value=KEY):
            other = self._open([info], expect_ok=True, adapter=None).radio
        self.assertEqual(first, other)  # same selected entity -> same token


if __name__ == "__main__":
    unittest.main()
