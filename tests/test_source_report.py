"""The source taxonomy, the failure kinds, and the `run.py sources` tables."""
from __future__ import annotations

import unittest

from core import models
from jobs import daily, source_report
from process import source_types as st


class SourceTypeTests(unittest.TestCase):
    def test_each_method_and_page_kind(self):
        cases = {
            ("greenhouse", "", ""): "ATS API: Greenhouse/Ashby/Lever",
            ("workday", "", ""): "ATS API: Workday",
            ("github_readme", "", ""): "Aggregator repo (GitHub README)",
            ("greenhouse_bulk", "", ""): "Bulk ATS boards",
            ("manual", "", ""): "Manual (never fetched)",
            ("page_text", "https://curis.stanford.edu/", ""): "Page: university programme page",
            ("page_text", "https://jobs.lever.co/acme", ""): "Page: programme page on an ATS host",
            ("page_text", "https://www.lahacks.com/", ""): "Page: firm or programme site",
            ("page_text", "https://builtin.com/jobs", "true"): "Page: other job list or feed",
        }
        for (method, url, job_list), want in cases.items():
            with self.subTest(method=method, url=url):
                self.assertEqual(st.source_type(
                    {"source_id": "x", "method": method, "url": url, "job_list": job_list}), want)
        self.assertEqual(st.source_type({"source_id": "a16z-portfolio-interns",
                                         "method": "page_text", "url": "https://jobs.a16z.com"}),
                         "Page: VC portfolio job board")


class ErrorKindTests(unittest.TestCase):
    """Real messages from the digests, 2026-10-06 to 11-19."""

    def test_real_messages(self):
        cases = {
            "HTTPStatusError: Client error '429 Too Many Requests' for url 'x'": st.BOT_CHECK,
            "JSONDecodeError: Expecting value: line 1 column 1 (char 0)": st.WRONG_SHAPE,
            "HTTPStatusError: Client error '403 Forbidden' for url 'x'": st.REFUSED,
            "HTTPStatusError: Client error '404 Not Found' for url 'x'": st.GONE,
            "ConnectError: [Errno -3] Temporary failure in name resolution": st.GONE,
            "ConnectError: [SSL: TLSV1_UNRECOGNIZED_NAME] tlsv1 unrecognized name": st.GONE,
            "ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed": st.TLS,
            "ConnectTimeout: timed out": st.TIMEOUT,
            "page returned only 137 characters of text (renders in JavaScript, or was blocked)": st.SHELL,
            "page shrank from 8432 to 2670 characters - likely a redesign": st.SHRANK,
            "parsed only 0 rows, expected at least 40 (from 2914 bytes on branch main).": st.RESTRUCTURED,
            "browser: Error: BrowserType.launch: Executable doesn't exist at /home/runner": st.BROWSER_MISSING,
            "browser: TimeoutError: Page.goto: Timeout 30000ms exceeded.": st.BROWSER_TIMEOUT,
            "HTTPStatusError: Server error '502 Bad Gateway' for url 'x'": st.SERVER_ERROR,
            "something new": st.OTHER,
        }
        for message, want in cases.items():
            with self.subTest(message):
                self.assertEqual(st.error_kind(message), want)

    def test_the_assessors_gone_verdict_wins(self):
        self.assertEqual(st.error_kind("HTTPStatusError: 403", gone=True), st.GONE)


class StateTests(unittest.TestCase):
    def test_recorded_on_failure_cleared_on_success_kept_through_quarantine(self):
        sources = [{"source_id": "s", "consecutive_failures": "0"}]
        daily.update_source_state(sources, [models.SourceResult(
            source_id="s", ok=False, error="HTTPStatusError: Client error '429 Too Many Requests'")])
        self.assertEqual(sources[0]["last_error_kind"], st.BOT_CHECK)
        daily.update_source_state(sources, [models.SourceResult(
            source_id="s", ok=False, quarantined=True, error="quarantined for 6h")])
        self.assertEqual(sources[0]["last_error_kind"], st.BOT_CHECK,
                         "a quarantined run learned nothing")
        daily.update_source_state(sources, [models.SourceResult(source_id="s", ok=True)])
        self.assertEqual(sources[0]["last_error_kind"], "")


class TabulateTests(unittest.TestCase):
    def test_failed_mornings_by_type_and_cause(self):
        wd = {"source_id": "w", "method": "workday", "url": "", "job_list": ""}
        gh = {"source_id": "g", "method": "greenhouse", "url": "", "job_list": ""}
        page = {"source_id": "p", "method": "page_text", "url": "https://x.org/", "job_list": ""}

        def day(**state):
            return [{**src, **state.get(src["source_id"], {})} for src in (wd, gh, page)]

        snapshots = [
            ("2026-11-20", day(w={"consecutive_failures": "1", "last_error_kind": "bot-check"})),
            ("2026-11-21", day(w={"consecutive_failures": "2", "last_error_kind": "bot-check"},
                               p={"consecutive_failures": "3", "gone_since": "2026-11-19"})),
            ("2026-11-22", day(p={"consecutive_failures": "4", "gone_since": "2026-11-19"})),
        ]
        current = day(p={"consecutive_failures": "4", "gone_since": "2026-11-19"})
        table = source_report.tabulate(current, snapshots)
        workday = table["types"]["ATS API: Workday"]
        self.assertEqual((workday["mornings"], workday["failed"], len(workday["ever"])), (3, 2, 1))
        self.assertEqual(workday["causes"]["bot-check"], 2)
        self.assertEqual(table["types"]["ATS API: Greenhouse/Ashby/Lever"]["failed"], 0)
        site = table["types"]["Page: firm or programme site"]
        self.assertEqual((site["failed"], site["gone"], site["gone_now"]), (0, 2, 1),
                         "a taken-down page is counted apart from failures")
        text = source_report.render(table, 3)
        self.assertIn("| ATS API: Workday | 1 | 66.7% | 1 | 0 | 0 | bot-check 2 |", text)
        self.assertIn("| bot-check | 2 | ATS API: Workday 2 |", text)


if __name__ == "__main__":
    unittest.main()
