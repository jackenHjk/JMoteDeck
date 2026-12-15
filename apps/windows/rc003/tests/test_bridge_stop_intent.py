"""Contract tests for the durable user-stop intent (2026-12-15).

A user stop must survive process restarts and outrank every automatic path.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from motedeck import bridge_stop_intent


class BridgeStopIntentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_state_means_not_stopped(self):
        self.assertFalse(bridge_stop_intent.is_stopped(self.root))

    def test_marked_stop_is_durable(self):
        bridge_stop_intent.mark_stopped(self.root)
        self.assertTrue(bridge_stop_intent.is_stopped(self.root))
        self.assertTrue(
            (self.root / bridge_stop_intent.FILENAME).is_file())

    def test_clear_lifts_the_stop(self):
        bridge_stop_intent.mark_stopped(self.root)
        bridge_stop_intent.clear(self.root)
        self.assertFalse(bridge_stop_intent.is_stopped(self.root))

    def test_clear_is_idempotent(self):
        bridge_stop_intent.clear(self.root)
        bridge_stop_intent.clear(self.root)
        self.assertFalse(bridge_stop_intent.is_stopped(self.root))

    def test_corrupt_state_is_ignored(self):
        path = self.root / bridge_stop_intent.FILENAME
        path.write_text("not json", encoding="utf-8")
        self.assertFalse(bridge_stop_intent.is_stopped(self.root))


if __name__ == "__main__":
    unittest.main()
