"""Contract tests for the Chromecast stale-pairing repair helper.

The WinRT calls themselves only run on a real Windows machine and are covered
by the manual repair probe; these tests pin the process boundary: the child
command shape, the strict result-file reader, and the fact that no raw
Bluetooth address/name ever enters the result JSON.
"""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from motedeck import bluetooth_repair
from motedeck import remote_selection
from motedeck import windows_diagnostics


KEY = "a" * 64
NAME = "Chromecast Remote"


class ResultContractTests(unittest.TestCase):
    def _write(self, payload) -> str:
        directory = tempfile.mkdtemp(prefix="repair-result-")
        path = Path(directory) / "result.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return str(path)

    def test_valid_result_is_returned_verbatim(self):
        payload = {
            "schema": 1,
            "ok": True,
            "stage": "paired",
            "detail": "已自动重新配对。",
        }
        self.assertEqual(
            bluetooth_repair._read_result(self._write(payload), 0), payload
        )

    def test_result_accepts_a_valid_new_key(self):
        payload = {
            "schema": 1,
            "ok": False,
            "stage": "key_changed",
            "detail": "身份标识已变化。",
            "new_key": "b" * 64,
        }
        self.assertEqual(
            bluetooth_repair._read_result(self._write(payload), 0), payload
        )

    def test_invalid_new_key_is_rejected(self):
        for new_key in ("not-a-key", "c" * 63, 123):
            with self.subTest(new_key=new_key):
                payload = {
                    "schema": 1, "ok": False, "stage": "key_changed",
                    "detail": "", "new_key": new_key,
                }
                with self.assertRaises(Exception):
                    bluetooth_repair._read_result(self._write(payload), 0)

    def test_result_never_carries_an_address_or_extra_text(self):
        payload = {
            "schema": 1,
            "ok": False,
            "stage": "scan_timeout",
            "detail": "没有发现遥控器广播。",
            "address": "AA:BB:CC:DD:EE:FF",
        }
        path = self._write(payload)
        with self.assertRaises(Exception):
            bluetooth_repair._read_result(path, 0)

    def test_invalid_stage_or_shape_is_rejected(self):
        for payload in (
            {"schema": 1, "ok": True, "stage": "unknown", "detail": ""},
            {"schema": 2, "ok": True, "stage": "paired", "detail": ""},
            {"schema": 1, "ok": "yes", "stage": "paired", "detail": ""},
            {"schema": 1, "ok": True, "stage": "paired"},
            {"schema": 1, "ok": True, "stage": "paired", "detail": "x" * 513},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(Exception):
                    bluetooth_repair._read_result(self._write(payload), 0)

    def test_nonzero_exit_or_missing_file_is_rejected(self):
        with self.assertRaises(Exception):
            bluetooth_repair._read_result(self._write({
                "schema": 1, "ok": True, "stage": "paired", "detail": "",
            }), 1)
        with self.assertRaises(Exception):
            bluetooth_repair._read_result(str(Path(tempfile.gettempdir()) / "missing-repair.json"), 0)


class ProcessBoundaryTests(unittest.TestCase):
    def test_repair_paired_passes_key_name_and_result_path_to_the_child(self):
        expected = {"schema": 1, "ok": True, "stage": "paired", "detail": ""}
        with mock.patch.object(
            windows_diagnostics,
            "_run_ble_diagnostics_subprocess",
            return_value=expected,
        ) as run:
            result = bluetooth_repair.repair_paired(
                KEY, NAME, timeout=42.0
            )
        self.assertEqual(result, expected)
        command = run.call_args.args[0]
        self.assertEqual(command[-4:-1], [bluetooth_repair.REPAIR_FLAG, KEY, NAME])
        self.assertTrue(command[-1].endswith("result.json"))
        self.assertEqual(run.call_args.kwargs["timeout"], 42.0)

    def test_repair_paired_rejects_an_invalid_key_before_spawning(self):
        with mock.patch.object(
            windows_diagnostics, "_run_ble_diagnostics_subprocess"
        ) as run:
            with self.assertRaises(Exception):
                bluetooth_repair.repair_paired("not-a-key", NAME)
        run.assert_not_called()

    def test_repair_main_writes_a_result_and_returns_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            async def fake_repair(key, name, *, scan_timeout):
                self.assertEqual(key, KEY)
                self.assertEqual(name, NAME)
                return {
                    "schema": 1,
                    "ok": True,
                    "stage": "paired",
                    "detail": "已自动重新配对。",
                }
            with mock.patch.object(bluetooth_repair, "_repair", fake_repair):
                code = bluetooth_repair.repair_main([KEY, NAME, str(path)])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["ok"])

    def test_repair_main_rejects_malformed_arguments(self):
        for args in ([], [KEY], [KEY, NAME], ["bad", NAME, "x"], [KEY, "", "x"]):
            with self.subTest(args=args):
                self.assertEqual(bluetooth_repair.repair_main(args), 2)


class RepairFlowTests(unittest.TestCase):
    def test_no_advertisement_keeps_the_stale_pairing_untouched(self):
        # 2026-11-19: scanning was moved BEFORE the unpair. When the remote is
        # asleep/out of range and no advertisement is found, Windows pairing
        # must stay exactly as it was so the remote can reconnect on wake.
        async def no_advertisement(name, timeout):
            return None

        async def must_not_unpair(info):
            raise AssertionError("unpair must not run without an advertisement")

        async def must_not_find(key):
            raise AssertionError("stale pairing must not be touched before scan")

        with mock.patch.object(
            bluetooth_repair, "_scan_for_address", no_advertisement), \
                mock.patch.object(bluetooth_repair, "_unpair", must_not_unpair), \
                mock.patch.object(bluetooth_repair, "_find_paired", must_not_find), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired_by_name", must_not_find), \
                mock.patch.object(bluetooth_repair, "_pair") as pair:
            result = asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "no_advertisement")
        self.assertIn("配对保持不变", result["detail"])
        self.assertNotIn("已移除", result["detail"])
        pair.assert_not_called()
        self.assertIn("no_advertisement", bluetooth_repair._VALID_STAGES)
        self.assertNotIn(
            "no_advertisement", bluetooth_repair.STAGES_AFTER_UNPAIR)
        self.assertIn("no_advertisement", bluetooth_repair.BENIGN_STAGES)

    def test_benign_stages_exclude_post_unpair_failures(self):
        # A real unpair failure must still count as a failure; only the two
        # "nothing was damaged" outcomes are benign.
        self.assertEqual(
            bluetooth_repair.BENIGN_STAGES,
            frozenset({"no_advertisement", "unverified"}),
        )
        for stage in ("scan_timeout", "pair_failed", "verify_failed",
                      "key_changed", "unpair_failed"):
            self.assertNotIn(stage, bluetooth_repair.BENIGN_STAGES)

    def test_outcomes_that_left_pairing_untouched_are_marked(self):
        # 2026-11-20: a manual click ending in either of these stages must not
        # start the 15-minute automatic-repair cooldown.
        self.assertEqual(
            bluetooth_repair.NO_PAIRING_CHANGE_STAGES,
            frozenset({"no_advertisement", "unpair_failed"}),
        )

    def test_null_pairing_object_is_already_unpaired(self):
        info = mock.Mock()
        info.pairing = None
        self.assertEqual(asyncio.run(bluetooth_repair._unpair(info)), 1)

    def test_refused_unpair_reports_the_windows_status(self):
        async def address(name, timeout):
            return 0xAABBCCDDEEFF

        async def refused_unpair(info):
            return 4

        async def must_not_pair(addr):
            raise AssertionError("pair must not run after a refused unpair")

        info = mock.Mock()
        info.name = NAME
        with mock.patch.object(bluetooth_repair, "_scan_for_address", address), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired",
                    mock.AsyncMock(return_value=info)), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired_by_name",
                    mock.AsyncMock(return_value=None)), \
                mock.patch.object(bluetooth_repair, "_unpair", refused_unpair), \
                mock.patch.object(bluetooth_repair, "_pair", must_not_pair):
            result = asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "unpair_failed")
        self.assertIn("status=4", result["detail"])

    def test_unpair_exception_type_is_reported_without_raw_text(self):
        async def address(name, timeout):
            return 0xAABBCCDDEEFF

        async def failed_unpair(info):
            raise TimeoutError()

        async def must_not_pair(addr):
            raise AssertionError("pair must not run after a failed unpair")

        info = mock.Mock()
        info.name = NAME
        with mock.patch.object(bluetooth_repair, "_scan_for_address", address), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired",
                    mock.AsyncMock(return_value=info)), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired_by_name",
                    mock.AsyncMock(return_value=None)), \
                mock.patch.object(bluetooth_repair, "_unpair", failed_unpair), \
                mock.patch.object(bluetooth_repair, "_pair", must_not_pair):
            result = asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))
        self.assertEqual(result["stage"], "unpair_failed")
        self.assertIn("TimeoutError", result["detail"])

    def test_missing_stale_pairing_still_repairs_from_advertisement(self):
        # The real-world failure: Windows hides the damaged pairing from
        # enumeration. The old code returned "not_paired" here and could
        # never repair anything.
        calls = {"find": 0}

        async def find_paired(key):
            calls["find"] += 1
            return object() if calls["find"] > 1 else None

        async def no_named_entry(name):
            return None

        async def address(name, timeout):
            return 0xAABBCCDDEEFF

        async def pair(addr):
            return 0, False

        info = mock.Mock()
        info.name = NAME
        with mock.patch.object(bluetooth_repair, "_find_paired", find_paired), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired_by_name", no_named_entry), \
                mock.patch.object(
                    bluetooth_repair, "_scan_for_address", address), \
                mock.patch.object(bluetooth_repair, "_pair", pair), \
                mock.patch.object(
                    bluetooth_repair, "_paired_devices",
                    mock.AsyncMock(return_value=[info])), \
                mock.patch.object(
                    remote_selection, "candidate_key", return_value=KEY):
            result = asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))
        self.assertTrue(result["ok"])
        self.assertEqual(result["stage"], "paired")


class BoundedRepairTests(unittest.TestCase):
    def test_child_stage_budget_fits_the_parent_timeout(self):
        # Two enumerations before the unpair, one after the pair, plus the
        # unpair/scan/pair calls. Unbounded WinRT enumerations used to make
        # the child outlive its parent on Win10 right after the unpair.
        worst = (
            3 * bluetooth_repair.ENUM_TIMEOUT_SECONDS
            + bluetooth_repair.UNPAIR_TIMEOUT_SECONDS
            + bluetooth_repair.SCAN_TIMEOUT_SECONDS
            + 2 * bluetooth_repair.PAIR_TIMEOUT_SECONDS
        )
        self.assertLess(worst, bluetooth_repair.DEFAULT_TIMEOUT_SECONDS)

    def _run_repair_with(self, paired_devices):
        async def devices():
            return paired_devices

        async def no_stale(key):
            return None

        async def no_named(name):
            return None

        async def address(name, scan_timeout):
            return 0xAABBCCDDEEFF

        async def pair(addr):
            return 0, False

        with mock.patch.object(bluetooth_repair, "_paired_devices", devices), \
                mock.patch.object(bluetooth_repair, "_find_paired", no_stale), \
                mock.patch.object(bluetooth_repair, "_find_paired_by_name", no_named), \
                mock.patch.object(bluetooth_repair, "_scan_for_address", address), \
                mock.patch.object(bluetooth_repair, "_pair", pair):
            return asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))

    def test_post_pair_enumeration_timeout_is_reported_as_unverified(self):
        # A pairing command that returned 0 is not proof the receiver can
        # find the device. Enumeration must be reported honestly instead of
        # the false "paired/ok" that 2026-11-19 showed twice in the field.
        result = self._run_repair_with(None)
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "unverified")
        self.assertIn("unverified", bluetooth_repair.STAGES_AFTER_UNPAIR)

    def test_confirmed_empty_paired_list_still_fails_verification(self):
        result = self._run_repair_with([])
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "verify_failed")

    def test_changed_aep_container_id_is_reported_with_the_new_key(self):
        other = "b" * 64
        info = mock.Mock()
        info.name = NAME

        async def devices():
            return [info]

        async def no_stale(key):
            return None

        async def no_named(name):
            return None

        async def address(name, scan_timeout):
            return 0xAABBCCDDEEFF

        async def pair(addr):
            return 0, False

        with mock.patch.object(bluetooth_repair, "_paired_devices", devices), \
                mock.patch.object(bluetooth_repair, "_find_paired", no_stale), \
                mock.patch.object(
                    bluetooth_repair, "_find_paired_by_name", no_named), \
                mock.patch.object(
                    bluetooth_repair, "_scan_for_address", address), \
                mock.patch.object(bluetooth_repair, "_pair", pair), \
                mock.patch.object(
                    remote_selection, "candidate_key", return_value=other):
            result = asyncio.run(
                bluetooth_repair._repair(KEY, NAME, scan_timeout=1.0))
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "key_changed")
        self.assertEqual(result["new_key"], other)
        self.assertIn("key_changed", bluetooth_repair.STAGES_AFTER_UNPAIR)

    def test_all_post_unpair_failure_stages_are_marked(self):
        self.assertEqual(
            bluetooth_repair.STAGES_AFTER_UNPAIR,
            frozenset({"scan_timeout", "pin_required", "pair_failed",
                       "verify_failed", "unverified", "key_changed"}),
        )


if __name__ == "__main__":
    unittest.main()
