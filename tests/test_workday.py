"""Workday paging: a board that moves under the crawl is re-read, not refused."""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from core import models  # noqa: E402
from gather import ats  # noqa: E402

BASE = "https://example.wd5.myworkdayjobs.com/wday/cxs/example/external"


def board(*passes: int) -> tuple[httpx.Client, list[int]]:
    """A board stating `passes[i]` postings on pass i while serving one fewer, except
    on the last pass, which serves all it states. Returns the client and a log of the
    offsets requested."""
    offsets: list[int] = []
    state = {"pass": -1}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        offset = body["offset"]
        if offset == 0:
            state["pass"] += 1
        offsets.append(offset)
        stated = passes[min(state["pass"], len(passes) - 1)]
        served = stated if state["pass"] >= len(passes) - 1 else stated - 1
        jobs = [{"externalPath": f"/job/{i}", "title": f"Intern {i}"}
                for i in range(offset, min(offset + ats.WORKDAY_PAGE, served))]
        return httpx.Response(200, json={"total": stated if offset == 0 else 0,
                                         "jobPostings": jobs})

    return httpx.Client(transport=httpx.MockTransport(handler)), offsets


class WorkdayPagingTests(unittest.TestCase):
    def test_a_short_pass_is_reread_once_and_then_accepted(self):
        client, offsets = board(46, 45)
        fetched = ats._fetch_workday(client, BASE, lambda job: False)
        self.assertEqual(fetched.listed, 45)
        self.assertEqual(offsets.count(0), 2)
        self.assertEqual(fetched.attempt.requests, len(offsets))

    def test_a_board_short_twice_running_is_refused(self):
        client, _ = board(46, 46, 46)
        with self.assertRaisesRegex(RuntimeError, "could be paged"):
            ats._fetch_workday(client, BASE, lambda job: False)

    def test_a_complete_pass_is_not_reread(self):
        client, offsets = board(45)
        ats._fetch_workday(client, BASE, lambda job: False)
        self.assertEqual(offsets.count(0), 1)


class WorkdayLinkTests(unittest.TestCase):
    """The link a posting prints must open the posting.

    Host plus `externalPath` without the site is Workday's "Requested page not found",
    and that was every Workday link in the digest until 2026-12-01: 40 dead links on
    that morning alone.
    """

    PEAK6 = "https://peak6group.wd1.myworkdayjobs.com/wday/cxs/peak6group/PEAK6"
    PATH = "/job/Chicago-IL/Trading-Bootcamp-Micro-Internship---Summer-2027_JR105057-1"

    def test_the_site_is_the_last_segment_of_the_base(self):
        self.assertEqual(ats.workday_site_url(self.PEAK6),
                         "https://peak6group.wd1.myworkdayjobs.com/PEAK6")
        self.assertEqual(ats.workday_site_url(self.PEAK6 + "/"),
                         "https://peak6group.wd1.myworkdayjobs.com/PEAK6")

    def test_a_posting_link_carries_the_site(self):
        postings = self._parse(self.PEAK6)
        self.assertEqual(
            postings[0].url,
            "https://peak6group.wd1.myworkdayjobs.com/PEAK6" + self.PATH)

    def test_the_printed_link_maps_back_to_the_posting_that_was_read(self):
        # The same round trip `enrich` makes when a posting arrives without its text.
        from enrich import postings as enrich_postings
        link = self._parse(self.PEAK6)[0].url
        self.assertEqual(enrich_postings.workday_api_url(link), self.PEAK6 + self.PATH)

    def test_a_collapsed_board_links_the_careers_site_not_the_post_endpoint(self):
        from process import parse_ats
        jobs = [{"externalPath": f"/job/Boston/Software-Engineer-Intern_R{1000 + i}",
                 "title": f"Software Engineer Intern {i}", "locationsText": "Boston, MA"}
                for i in range(parse_ats.MAX_CHANGES_PER_BOARD + 1)]
        fetched = ats.AtsFetch(
            attempt=models.FetchAttempt(source_id="x-workday", ok=True, status=200),
            pages=[{"total": len(jobs), "jobPostings": jobs}], listed=len(jobs))
        source = {"source_id": "x-workday", "method": "workday", "url": BASE,
                  "program_names": "X"}
        result = parse_ats.assess(source, fetched, "# sections\n(no department)\n# rows\n")
        self.assertEqual(len(result.changes), 1, result.changes)
        self.assertEqual(result.changes[0].url,
                         "https://example.wd5.myworkdayjobs.com/external")

    def _parse(self, base: str):
        from process import parse_ats
        job = {"externalPath": self.PATH, "locationsText": "Chicago, IL",
               "title": "Trading Bootcamp Micro-Internship - Summer 2027"}
        fetched = ats.AtsFetch(
            attempt=models.FetchAttempt(source_id="peak6-workday", ok=True, status=200),
            pages=[{"total": 1, "jobPostings": [job]}],
            details={self.PATH: {"jobPostingInfo": {"jobDescription": "<p>x</p>"}}},
            listed=1)
        return parse_ats.parse_workday(fetched, base)


if __name__ == "__main__":
    unittest.main()
