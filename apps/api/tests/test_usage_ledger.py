"""Phase 8: the credit ledger of a metered voice service."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.database import init_db
from app.tts.usage import UsageLedger, period_key


def at(year, month, day):
    return datetime(year, month, day, 12, 0, tzinfo=timezone.utc)


class PeriodTests(unittest.TestCase):
    def test_default_reset_is_the_first_of_the_month(self):
        self.assertEqual(period_key(at(2026, 11, 27)), "2026-11-01")

    def test_before_the_reset_day_belongs_to_the_previous_period(self):
        self.assertEqual(period_key(at(2026, 11, 9), 10), "2026-10-10")
        self.assertEqual(period_key(at(2026, 11, 10), 10), "2026-11-10")

    def test_january_before_the_reset_day_goes_back_to_december(self):
        self.assertEqual(period_key(at(2027, 1, 3), 15), "2026-12-15")

    def test_reset_day_is_kept_within_1_to_28(self):
        self.assertEqual(period_key(at(2026, 11, 30), 40), "2026-11-28")
        self.assertEqual(period_key(at(2026, 11, 30), 0), "2026-11-01")


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "db.sqlite3"
        init_db(self.db)
        self.now = at(2026, 11, 5)
        self.ledger = UsageLedger(self.db, "elevenlabs", clock=lambda: self.now)

    def test_starts_at_zero(self):
        self.assertEqual(self.ledger.used(), 0.0)

    def test_charge_adds_up_to_the_limit_and_no_further(self):
        self.assertTrue(self.ledger.try_charge(600, 1000))
        self.assertTrue(self.ledger.try_charge(400, 1000))
        self.assertEqual(self.ledger.used(), 1000)
        self.assertFalse(self.ledger.try_charge(1, 1000))
        self.assertEqual(self.ledger.used(), 1000)

    def test_a_charge_that_does_not_fit_leaves_the_count_alone(self):
        self.ledger.try_charge(900, 1000)
        self.assertFalse(self.ledger.try_charge(200, 1000))
        self.assertEqual(self.ledger.used(), 900)

    def test_adjust_refunds_but_never_goes_below_zero(self):
        self.ledger.try_charge(50, 1000)
        self.ledger.adjust(-20)
        self.assertEqual(self.ledger.used(), 30)
        self.ledger.adjust(-500)
        self.assertEqual(self.ledger.used(), 0)

    def test_set_used_replaces_the_count(self):
        self.ledger.try_charge(50, 1000)
        self.ledger.set_used(700)
        self.assertEqual(self.ledger.used(), 700)
        self.ledger.set_used(-5)
        self.assertEqual(self.ledger.used(), 0)

    def test_a_new_period_starts_from_zero_and_keeps_the_old_one(self):
        self.ledger.try_charge(800, 1000)
        self.now = at(2026, 12, 2)
        self.assertEqual(self.ledger.used(), 0.0)
        self.assertTrue(self.ledger.try_charge(900, 1000))
        self.now = at(2026, 11, 20)
        self.assertEqual(self.ledger.used(), 800)

    def test_providers_are_counted_separately(self):
        other = UsageLedger(self.db, "someone-else", clock=lambda: self.now)
        self.ledger.try_charge(10, 1000)
        self.assertEqual(other.used(), 0.0)

    def test_snapshot(self):
        self.ledger.try_charge(250.5, 1000)
        self.assertEqual(self.ledger.snapshot(1000),
                         {"period_start": "2026-11-01", "used": 250.5, "limit": 1000, "remaining": 749.5})

    def test_remaining_is_never_negative_after_a_correction_above_the_limit(self):
        self.ledger.set_used(1500)
        self.assertEqual(self.ledger.snapshot(1000)["remaining"], 0.0)


if __name__ == "__main__":
    unittest.main()
