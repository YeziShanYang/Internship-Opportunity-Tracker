"""Bulk board sources: many small employers on one vendor, read as one source."""
from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from core import models  # noqa: E402
from deliver import digest, health  # noqa: E402
from gather import ats  # noqa: E402
from process import parse_ats, reuse  # noqa: E402

SOURCE = {"source_id": "smallco-greenhouse", "method": "greenhouse_bulk", "url": "greenhouse.txt",
          "program_names": "Small-company boards (Greenhouse)"}


def board(slug: str, *titles: str, company: str = "") -> dict:
    jobs = [{"id": 8000000 + i, "title": t, "location": {"name": "New York, NY"},
             "absolute_url": f"https://job-boards.greenhouse.io/{slug}/jobs/{8000000 + i}",
             "company_name": company or slug.title()}
            for i, t in enumerate(titles)]
    return {"slug": slug, "payload": {"jobs": jobs}}


def fetched(*pages: dict) -> ats.AtsFetch:
    return ats.AtsFetch(attempt=models.FetchAttempt(source_id="smallco-greenhouse", ok=True),
                        pages=list(pages), listed=len(pages))


def run(previous: str | None, *pages: dict) -> models.SourceResult:
    return parse_ats.assess_bulk(SOURCE, fetched(*pages), previous)


class BulkTests(unittest.TestCase):
    def setUp(self):
        self.base = run(None, board("acme", "Software Engineer Intern"),
                        board("zeta", "Quant Research Intern"))

    def test_first_run_is_a_baseline_with_one_section_per_board(self):
        self.assertTrue(self.base.baseline)
        self.assertIn("acme\t", self.base.snapshot_text)
        self.assertIn("zeta\t", self.base.snapshot_text)

    def test_an_unreadable_board_keeps_its_rows_and_reports_nothing_removed(self):
        result = run(self.base.snapshot_text, board("acme", "Software Engineer Intern"),
                     {"slug": "zeta", "error": "ReadTimeout"})
        self.assertTrue(result.ok)
        self.assertEqual(result.changes, [])
        self.assertIn("Quant Research Intern", result.snapshot_text)
        report = {f.filter_id: f for f in result.filters}[parse_ats.BULK_UNREADABLE]
        self.assertEqual((report.considered, report.removed), (2, 1))
        (line,) = [l for l in health.filter_lines(result.filters) if "unreadable" in l]
        self.assertIn("1 of 2 boards unreadable", line)
        self.assertIn("zeta: ReadTimeout", line)

    def test_most_boards_unreadable_fails_the_source(self):
        result = run(self.base.snapshot_text, {"slug": "acme", "error": "x"},
                     {"slug": "zeta", "error": "y"})
        self.assertFalse(result.ok)

    def test_a_new_posting_names_its_employer_not_the_bulk_source(self):
        result = run(self.base.snapshot_text,
                     board("acme", "Software Engineer Intern", "Data Science Intern",
                           company="Acme Robotics"),
                     board("zeta", "Quant Research Intern"))
        (change,) = result.changes
        self.assertEqual(change.kind, "added")
        self.assertEqual(change.program_name, "Acme Robotics")

    def test_one_board_restructuring_collapses_without_hiding_the_others(self):
        many = [f"Software Engineer Intern {i}" for i in range(parse_ats.MAX_CHANGES_PER_BOARD + 1)]
        result = run(self.base.snapshot_text,
                     board("acme", "Software Engineer Intern", *many),
                     board("zeta", "Quant Research Intern", "Quant Trading Intern"))
        structural = [c for c in result.changes if c.structural]
        ordinary = [c for c in result.changes if not c.structural]
        self.assertEqual(len(structural), 1)
        self.assertIn("rows changed at once", structural[0].key)
        self.assertEqual([c.key.split(" @ ")[0] for c in ordinary], ["Quant Trading Intern"])

    def test_a_new_board_reports_its_postings_and_not_its_heading(self):
        result = run(self.base.snapshot_text, board("acme", "Software Engineer Intern"),
                     board("zeta", "Quant Research Intern"),
                     board("trlm", "Trading Internship"))
        self.assertEqual([c.key for c in result.changes], ["Trading Internship @ New York, NY"])

    def test_two_firms_linking_their_own_domains_never_share_a_verdict(self):
        keys = {reuse.posting_key(models.Change(
            source_id="smallco-greenhouse", kind="added", program_name=firm, detail="",
            key="Software Engineer Intern @ NYC", url=f"https://www.{firm}.com/apply/1"), SOURCE)
            for firm in ("stripe", "ixl")}
        self.assertEqual(keys, {"stripe|software engineer", "ixl|software engineer"})

    def test_the_company_column_names_the_employer_whatever_the_model_calls_it(self):
        def split(programme: str, employer: str, key: str) -> tuple[str, str]:
            change = models.Change(source_id="smallco-lever", kind="added", key=key,
                                   detail="", program_name="until")
            return digest.company_and_position(models.Judgment.from_model(
                change, program_name=programme, employer_name=employer))

        key = "Robotics & Software Intern @ Bay Area"
        self.assertEqual(split(key, "Until", key), ("Until", key))
        self.assertEqual(split("Open Roles", "", key), ("until", key))
        explorers = "Until Visionary Explorers @ San Francisco"
        self.assertEqual(split("Until Visionary Explorers", "", explorers)[1],
                         "Visionary Explorers @ San Francisco")


class EmptyBoardTests(unittest.TestCase):
    """One Greenhouse board that emptied: broken at first, believed once it holds."""

    PREVIOUS = "# sections\nQuant\n# rows\nQuant\tQuant Intern @ NYC\tURL=https://x/1\n"

    def _assess(self, payload, failures="2", kind="wrong-shape"):
        source = {"source_id": "w", "method": "greenhouse", "url": "w",
                  "consecutive_failures": failures, "last_error_kind": kind}
        return parse_ats.assess(source, fetched(payload), self.PREVIOUS)

    def test_a_stated_zero_is_accepted_on_the_third_morning_and_said_aloud(self):
        empty = {"jobs": [], "meta": {"total": 0}}
        self.assertFalse(self._assess(empty, "1").ok)
        self.assertFalse(self._assess(empty, "5", "timeout").ok)
        accepted = self._assess(empty)
        self.assertTrue(accepted.ok, accepted.error)
        self.assertEqual([c.kind for c in accepted.changes], ["removed"])
        self.assertIn("now its baseline", accepted.extra["accepted_shrink"])

    def test_an_empty_answer_that_states_no_total_stays_a_failure(self):
        self.assertFalse(self._assess({"jobs": []}).ok)


if __name__ == "__main__":
    unittest.main()
