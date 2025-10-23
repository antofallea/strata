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

    def test_histories_are_isolated(self):
        with Ledger(":memory:", "test") as log:
            first = log.observe("a", False, source="sensor", expected=0)
            second = log.observe("b", True, source="sensor", expected=first)
            log.fork("what if", first)
            third = log.observe("b", False, source="other", branch="what if", expected=first)
            self.assertEqual(log.branches(), {"main": second, "what if": third})
            self.assertEqual([r.revision for r in log.history(third)], [first, third])
            self.assertTrue(log.history(second)[-1].answer)
            self.assertFalse(log.history(third)[-1].answer)
            self.assertEqual(log.history(0), ())
            with self.assertRaises(ValueError):
                log.fork("main", 0)
            with self.assertRaises(ValueError):
                log.fork("ghost", 999)
