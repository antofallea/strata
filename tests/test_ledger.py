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

    def test_retractions_cannot_escape_a_path(self):
        with Ledger(":memory:", "test") as log:
            one = log.observe("x", True, expected=0, source="sensor")
            log.fork("alt", one)
            two = log.observe("x", False, expected=one, source="operator")
            with self.assertRaises(ValueError):
                log.retract(two, branch="alt", expected=one, source="operator")
            three = log.retract(one, expected=two, source="operator")
            self.assertEqual(len(log.history(three)), 3)
            self.assertEqual([r.revision for r in log.active(three)], [two])
            self.assertEqual(len(log.active(one)), 1)
            for target in [one, three]:
                with self.assertRaises(ValueError):
                    log.retract(target, expected=three, source="operator")

    def test_diff_is_directed(self):
        with Ledger(":memory:", "test") as log:
            a = log.observe("x", True, expected=0, source="sensor")
            b = log.retract(a, expected=a, source="operator")
            c = log.observe("x", False, expected=b, source="sensor")
            self.assertEqual(log.diff(a, c), {"removed": [a], "added": [c]})
            self.assertEqual(log.diff(b, a), {"removed": [], "added": [a]})
