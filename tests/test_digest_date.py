"""The digest is labelled by the tick it belongs to, not by when GitHub ran it."""
from __future__ import annotations

import datetime
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import clock  # noqa: E402


def utc(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text).replace(tzinfo=datetime.timezone.utc)


class DigestDateTests(unittest.TestCase):
    def test_a_tick_run_late_past_midnight_keeps_its_own_day(self):
        # The run due at 07:00 on 2026-12-01 started at 04:15 UTC on 12-02.
        self.assertEqual(clock.digest_date(utc("2026-12-02T04:15:08")), "2026-12-01")

    def test_the_next_tick_gets_the_next_day_however_late_it_runs(self):
        for started in ("2026-12-02T07:00:00", "2026-12-02T20:07:09",
                        "2026-12-03T06:59:59"):
            with self.subTest(started=started):
                self.assertEqual(clock.digest_date(utc(started)), "2026-12-02")

    def test_a_tick_on_time_is_labelled_with_its_own_utc_date(self):
        self.assertEqual(clock.digest_date(utc("2026-11-21T07:00:00")), "2026-11-21")
        self.assertEqual(clock.digest_date(utc("2026-11-21T15:11:00")), "2026-11-21")

    def test_the_offset_is_the_first_cron_hour(self):
        # Retry ticks later the same morning (07:00, 08:20, 09:40 until 2026-09-15) all
        # fall on the first tick's day, so only the first one has to match.
        workflow = (ROOT / ".github" / "workflows" / "daily.yml").read_text()
        hours = [int(h) for h in re.findall(r'cron:\s*"\d+ (\d+) \* \* \*"', workflow)]
        self.assertTrue(hours, "no daily cron line found in daily.yml")
        self.assertEqual(min(hours), clock.SCHEDULE_HOUR_UTC)


if __name__ == "__main__":
    unittest.main()
