"""`run.py mine owner/repo[/path] ...`: which employer boards does a list link that we do not watch?

A report, not a stage, and it never adds anything. The weekly discovery pass proposes a
*list* as one candidate, but most new lists repeat the postings the watched ones carry.
What is worth having is the employers behind their links: a board is read in full every
morning, keeps working when the list is abandoned (mehek-2027 emptied itself in November
2026), and carries the posting's own text. So this reads the lists once and reports the
boards.

A list whose layout no parser reads is fine here, because only its links are used. Some
lists name a firm and link its own site rather than its board (northwesternfintech does),
so with `--follow` each such site is opened and searched for a board as well.

A board is reported with how many US undergraduate internships in the target fields it
lists today, the same bar every board in data/boards/ met when it was added.
"""
from __future__ import annotations

import collections
import concurrent.futures
import re
import time

import httpx

from core import paths
from core import text as coretext
from gather import ats, clients
from jobs import discovery
from persist import store
from process import coverage, parse_ats

RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"
BRANCHES = ("main", "master", "dev")
_PARSERS = {ats.GREENHOUSE: parse_ats.parse_greenhouse, ats.ASHBY: parse_ats.parse_ashby,
            ats.LEVER: parse_ats.parse_lever}
_LINK = re.compile(r"https?://[^\s)\"'<>|\]]+")
# Hosts that are never an employer's own site.
_NOT_A_FIRM_SITE = re.compile(
    r"github|shields\.io|imgur|simplify\.jobs|linkedin|discord|google|youtube|twitter|x\.com"
    r"|medium\.com|wikipedia|levels\.fyi|greenhouse\.io|lever\.co|ashbyhq|myworkday|icims", re.I)


def read_list(client: httpx.Client, target: str) -> str:
    """The raw text of `owner/repo` (its README) or `owner/repo/path`. "" if unreadable."""
    owner, name, *rest = target.strip("/").split("/")
    path = "/".join(rest) or "README.md"
    for branch in BRANCHES:
        response = client.get(RAW.format(repo=f"{owner}/{name}", branch=branch, path=path))
        if response.status_code == 200:
            return response.text
    return ""


def firm_sites(text: str) -> list[str]:
    """One link per employer site named in the text, first seen first."""
    seen: dict[str, str] = {}
    for url in _LINK.findall(text):
        host = httpx.URL(url).host.removeprefix("www.")
        if host and not _NOT_A_FIRM_SITE.search(host):
            seen.setdefault(host, url)
    return list(seen.values())


def in_field(postings) -> list:
    """The US undergraduate internships in the target fields among a board's postings."""
    return [p for p in postings
            if parse_ats.is_student_posting(p) and parse_ats.is_us(p)
            and coverage.INTERN.search(p.title) and coverage.FIELD.search(p.title)
            and not coverage.GRADUATE_ONLY.search(p.title)]


def check_vendor(client: httpx.Client, vendor: str, slugs: list[str]) -> list[tuple]:
    """(vendor, slug, matching postings, board size, error) per slug, one at a time.
    Vendors run side by side, so no single host sees more than one request at once."""
    out = []
    for slug in slugs:
        try:
            response = client.get(ats.ENDPOINTS[vendor].format(slug=slug))
            response.raise_for_status()
            postings = _PARSERS[vendor](response.json())
            out.append((vendor, slug, in_field(postings), len(postings), ""))
        except Exception as exc:
            out.append((vendor, slug, [], 0, type(exc).__name__))
        time.sleep(ats.BULK_DELAY_SECONDS[vendor])
    return out


def run(targets: list[str], follow: bool = False) -> int:
    known = discovery._known(store.read_sources())
    earlier = {row["key"]: row["status"] for row in store.read_discovered()}
    found: dict[str, tuple[str, str]] = {}
    with clients.build_web_client() as client:
        texts = []
        for target in targets:
            text = read_list(client, target)
            boards = coretext.ats_boards(text)
            fresh = [b for b in boards if f"{b[0]}:{b[1].lower()}" not in known]
            print(f"{target}: " + (f"{len(boards)} boards linked, {len(fresh)} not watched"
                                   if text else "could not be read"))
            texts.append(text)
            for vendor, slug in fresh:
                found.setdefault(f"{vendor}:{slug.lower()}", (vendor, slug))
        if follow:
            sites = firm_sites("\n".join(texts))
            print(f"following {len(sites)} employer sites")

            def boards_behind(site: str) -> list[tuple[str, str]]:
                try:
                    return coretext.ats_boards(client.get(site).text)
                except Exception:
                    return []

            # Each site is a different host, so these can run side by side.
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                for boards in pool.map(boards_behind, sites):
                    for vendor, slug in boards:
                        key = f"{vendor}:{slug.lower()}"
                        if key not in known:
                            found.setdefault(key, (vendor, slug))

        by_vendor = collections.defaultdict(list)
        for vendor, slug in found.values():
            by_vendor[vendor].append(slug)
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(check_vendor, client, v, s) for v, s in by_vendor.items()]
            rows = [row for job in jobs for row in job.result()]

    live = sorted((r for r in rows if r[2]), key=lambda r: (r[3], r[1]))
    dead = [r for r in rows if r[4]]
    print(f"\n{len(rows)} unwatched boards checked: {len(live)} list a US in-field "
          f"internship today, {len(dead)} could not be read.\n")
    for vendor, slug, matches, size, _ in live:
        status = earlier.get(f"{vendor}:{slug.lower()}", "")
        titles = "; ".join(p.title for p in matches[:2])
        print(f"{vendor}\t{slug}\t{len(matches)} of {size}\t{status}\t{titles[:150]}")
    return 0
