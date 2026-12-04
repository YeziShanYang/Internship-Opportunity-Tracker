"""Two title signals read from the row itself and nothing around it (2026-12-03).

The discovery flag ranks a row SS ahead of the tier grid, and until this date it matched
bare words anywhere in the row, links and section headings included. The graduate-title
rule rules out a posting whose own title names a graduate degree, which the model kept
whenever the posting text could not be read.
"""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from process import snapshot  # noqa: E402
from screen import rules  # noqa: E402


def _snap(section: str, key: str, value: str) -> snapshot.Snapshot:
    return snapshot.parse_snapshot(
        f"{snapshot.SECTIONS_HEADER}\n{section}\n{snapshot.ROWS_HEADER}\n"
        f"{section}\t{key}\t{value}\n")


class DiscoveryFlagTests(unittest.TestCase):
    def test_programmes_are_flagged(self):
        for text in ("Freshman Insight Program", "First-Year Trading and Technology Program",
                     "Sophomore Summer Analyst", "Spring Insight Week 2027",
                     "Career Insights: Meet the Business - Technology",
                     "Discovery Day for Underclassmen", "Explore Program Intern",
                     "IMC Launchpad", "Trading Invitational", "Winternship 2027"):
            with self.subTest(text=text):
                self.assertTrue(snapshot.is_discovery(text))

    def test_the_rows_that_were_wrongly_flagged_are_not(self):
        # The four rows flagged SS in the digests of 2026-11-28..12-03, all wrongly.
        for text in (
            "Data Operations Intern @ Santa Clara, CA\tURL=https://jobs.ashbyhq.com/maxinsights/ad35",
            "7-Eleven / Customer Insights Intern @ Irving, TX",
            "Netflix / Software Engineer Intern - Summer 2027 @ Los Gatos, CA\t"
            "Application/Link=[Apply](https://explore.jobs.netflix.net/careers/job/790318904468)",
            "iHeartMedia / Sales Research Insights Intern @ NYC",
            "Eli Lilly / AI PhD Discovery Data Science Intern @ Indianapolis",
        ):
            with self.subTest(text=text):
                self.assertFalse(snapshot.is_discovery(text))

    def test_a_section_heading_does_not_flag_a_changed_row(self):
        # Row.identity carries the section, and three watched trackers put
        # "Underclassmen" in every heading.
        old = _snap("Underclassmen Internships", "Acme / Software Intern @ NYC", "Status=OPEN")
        new = _snap("Underclassmen Internships", "Acme / Software Intern @ NYC", "Status=CLOSING")
        changes = snapshot.diff_snapshots("s", old, new)
        self.assertEqual([c.kind for c in changes], ["changed"])
        self.assertFalse(changes[0].is_discovery_candidate)

    def test_a_changed_row_still_reads_its_own_text(self):
        old = _snap("Internships", "Acme / Freshman Software Intern @ NYC", "Status=OPEN")
        new = _snap("Internships", "Acme / Freshman Software Intern @ NYC", "Status=CLOSING")
        self.assertTrue(snapshot.diff_snapshots("s", old, new)[0].is_discovery_candidate)


class GraduateTitleTests(unittest.TestCase):
    def test_graduate_degree_titles_are_ruled_out_with_the_phrase(self):
        for title, phrase in (
            ("PIMCO / 2027 PhD/MFE Summer Intern – Quantitative Portfolio Manager @ CA", "PhD"),
            ("PIMCO / 2027 MBA /MFE Summer Intern – Associate, Portfolio Management", "MBA"),
            ("PIMCO / 2027 Summer Intern - Masters Quant Research Analyst @ NYC", "Masters"),
            ("Netflix / ML Engineer Intern (Master’s or PhD), Summer 2027", "Master’s"),
            ("Ph.D. Research Intern, Robotics @ Boston, MA", "Ph.D"),
            ("LLNL / Computing Graduate Student Intern - Summer 2027", "Graduate Student"),
        ):
            with self.subTest(title=title):
                verdict = rules.screen_title(title)
                self.assertIsNotNone(verdict)
                self.assertEqual(verdict.rule, "graduate-title")
                self.assertIn(f'("{phrase}")', verdict.why)

    def test_titles_open_to_undergraduates_are_left_to_the_model(self):
        for title in (
            "Dimensional / Internship in Investment Engineering (Undergraduate & Master's)",
            "Research Intern BS/MS @ Remote",
            "Acme / Bachelor's or Master's Software Intern @ NYC",
            "Acme / Undergraduate Student Researcher @ Stanford, CA",
            "Acme / Scrum Master Intern @ NYC",
            "Acme / Master Data Management Intern @ Austin, TX",
            "Acme / Masterclass Content Intern @ SF",
        ):
            with self.subTest(title=title):
                verdict = rules.screen_title(title)
                self.assertTrue(verdict is None or verdict.rule != "graduate-title", verdict)

    def test_the_firm_name_is_not_read(self):
        self.assertIsNone(rules.screen_title("MBA Exchange / Software Engineer Intern @ NYC"))

    def test_the_rule_bumped_the_screen_version(self):
        self.assertEqual(rules.VERSION, 5)


if __name__ == "__main__":
    unittest.main()
