import tempfile
import unittest
from pathlib import Path

from strata import Ledger, StaleRevision


class Storage(unittest.TestCase):
    def test_persistence_and_concurrent_heads(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "log.sqlite"
            with Ledger(file, "echo") as one, Ledger(file, "echo") as two:
                self.assertEqual(one.head(), 0)
                rev = one.observe("ping", True, source="hydrophone", expected=0)
                with self.assertRaises(StaleRevision):
                    two.observe("ping", False, source="pilot", expected=0)
                self.assertEqual(two.head(), rev)
            with Ledger(file, "echo") as reopened:
                self.assertEqual(reopened.head(), rev)
            with self.assertRaises(ValueError):
                Ledger(file, "different")

    def test_no_lossy_input(self):
        with Ledger(":memory:", "test") as log:
            for answer in ["false", 1, None]:
                with self.assertRaises(ValueError):
                    log.observe("ping", answer, source="x", expected=0)
            self.assertEqual(log.branches(), {"main": 0})
