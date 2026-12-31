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


class WorkdayDescriptionTests(unittest.TestCase):
    """A description that does not arrive is reported, and does not move the row.

    On 2026-12-02, 135 of 165 description requests failed on the runner. Each of those
    rows lost the `Type=` its description had supplied, was reported as changed, and
    went back to the classifier with only a title. Nothing in HEALTH said why.
    """

    PATHS = ["/job/Chicago/Quant-Intern_R1", "/job/Chicago/Quant-Intern_R2",
             "/job/Chicago/Quant-Intern_R3", "/job/Chicago/Quant-Intern_R4"]

    def _board(self, detail, snapshot=""):
        jobs = [{"externalPath": p, "title": f"Quant Trading Intern {i}",
                 "locationsText": "Chicago, IL"} for i, p in enumerate(self.PATHS)]

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                return httpx.Response(200, json={"total": len(jobs), "jobPostings": jobs})
            return detail(request.url.path)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        return ats._fetch_workday(client, BASE, lambda job: True, snapshot)

    def test_each_failed_description_records_its_cause(self):
        def detail(path):
            if path.endswith("R1"):
                return httpx.Response(429, text="Security Check")
            if path.endswith("R2"):
                return httpx.Response(200, text="<html>shell</html>")
            if path.endswith("R3"):
                raise httpx.ReadTimeout("slow")
            return httpx.Response(200, json={"jobPostingInfo": {
                "jobDescription": "<p>Quant</p>", "timeType": "Full time"}})

        fetched = self._board(detail)
        self.assertEqual(fetched.detail_errors, ["HTTP 429", "not JSON", "ReadTimeout"])
        self.assertEqual(len(fetched.details), 1)

    def test_a_refused_description_does_not_change_the_row(self):
        from process import parse_ats

        def fetched_with(details):
            jobs = [{"externalPath": p, "title": "Quant Trading Intern",
                     "locationsText": "Chicago, IL"} for p in self.PATHS[:1]]
            return ats.AtsFetch(
                attempt=models.FetchAttempt(source_id="x-workday", ok=True, status=200),
                pages=[{"total": 1, "jobPostings": jobs}], details=details, listed=1)

        read = fetched_with({self.PATHS[0]: {"jobPostingInfo": {
            "jobDescription": "<p>Quant</p>", "timeType": "Full time"}}})
        refused = fetched_with({})
        rows = [parse_ats.to_snapshot(parse_ats.parse_workday(f, BASE))[0].rows
                for f in (read, refused)]
        self.assertEqual([r.value for r in rows[0]], [r.value for r in rows[1]])

    def test_health_names_the_count_and_the_causes(self):
        from deliver import health
        from process import parse_ats
        fetched = ats.AtsFetch(
            attempt=models.FetchAttempt(source_id="x-workday", ok=True, status=200),
            pages=[{"total": 1, "jobPostings": [{
                "externalPath": self.PATHS[0], "title": "Quant Trading Intern",
                "locationsText": "Chicago, IL"}]}],
            listed=1, planned=3, detail_errors=["HTTP 429", "HTTP 429", "ReadTimeout"])
        source = {"source_id": "x-workday", "method": "workday", "url": BASE}
        result = parse_ats.assess(source, fetched, None)
        lines = [line for line in health.filter_lines(result.filters)
                 if "description" in line]
        self.assertEqual(len(lines), 1, health.filter_lines(result.filters))
        self.assertIn("3 of 3 descriptions not fetched (x-workday)", lines[0])
        self.assertIn("Causes: HTTP 429 ×2, ReadTimeout ×1.", lines[0])

    def test_the_causes_survive_the_raw_artifact(self):
        from gather import collect
        from process import build
        fetched = ats.AtsFetch(
            attempt=models.FetchAttempt(source_id="x-workday", ok=True, status=200),
            pages=[{"total": 0, "jobPostings": []}], detail_errors=["HTTP 429"])
        body = collect._encode_body("workday", fetched)
        rebuilt = build._rebuild("workday", fetched.attempt, body)
        self.assertEqual(rebuilt.detail_errors, ["HTTP 429"])

    def test_a_body_with_no_failures_is_unchanged(self):
        from gather import collect
        fetched = ats.AtsFetch(
            attempt=models.FetchAttempt(source_id="x-workday", ok=True, status=200),
            pages=[{"total": 0, "jobPostings": []}])
        self.assertEqual(json.loads(collect._encode_body("workday", fetched)),
                         {"pages": [{"total": 0, "jobPostings": []}], "details": {}})


    def test_a_posting_already_in_the_snapshot_costs_no_request(self):
        asked = []

        def detail(path):
            asked.append(path)
            return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "x"}})

        site = ats.workday_site_url(BASE)
        # R1 is known. R2 is not, though a longer link that starts with it is.
        snapshot = (f"(none)\tA\tURL={site}{self.PATHS[0]}\n"
                    f"(none)\tB\tURL={site}{self.PATHS[1]}-1\n")
        fetched = self._board(detail, snapshot)
        self.assertEqual(len(asked), 3)
        self.assertEqual(sorted(fetched.details), self.PATHS[1:])
        self.assertEqual(fetched.planned, 3)


if __name__ == "__main__":
    unittest.main()
