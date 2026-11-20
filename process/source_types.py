"""What kind of source a row is, and what kind of failure an error is. Pure.

Both are for tabulating reliability (`run.py sources`): which kinds of source fail, how
often, and why. A survey on 2026-11-19 over 31 mornings found the two axes that explain
nearly every failure are how a source is read and who hosts it. Vendor job-board APIs
(Greenhouse, Ashby, Lever, Phenom, Eightfold, the bulk boards, NSF) had no failed mornings
at all; Workday failed on 14% of mornings to a Cloudflare check; GitHub lists failed when
their authors restructured them; watched pages failed to page lifecycles, redesigns,
JavaScript shells and bot protection. That survey had to recover causes from digest text.
`error_kind` is now written to sources.csv every run, so the committed history carries
them.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

# --- source types -------------------------------------------------------------------

ATS_API = {
    "greenhouse": "ATS API: Greenhouse/Ashby/Lever",
    "ashby": "ATS API: Greenhouse/Ashby/Lever",
    "lever": "ATS API: Greenhouse/Ashby/Lever",
    "workday": "ATS API: Workday",
    "phenom": "ATS API: Phenom/Eightfold",
    "eightfold": "ATS API: Phenom/Eightfold",
}
_ATS_HOST = re.compile(
    r"greenhouse|lever\.co|ashbyhq|myworkdayjobs|icims|smartrecruiters|eightfold|tal\.net"
    r"|teamtailor|workable|jobvite|avature|recruitee|bamboohr|breezy|rippling|dover")


def source_type(source: dict[str, str]) -> str:
    """One label per source: how it is read, and for a watched page, what it is."""
    method = (source.get("method") or "").strip()
    if method == "manual":
        return "Manual (never fetched)"
    if method == "github_readme":
        return "Aggregator repo (GitHub README)"
    if method in ATS_API:
        return ATS_API[method]
    if method.endswith("_bulk"):
        return "Bulk ATS boards"
    if method == "nsf_awards":
        return "NSF awards API"
    if method != "page_text":
        return f"Other ({method or 'no method'})"
    host = (urlsplit(source.get("url") or "").hostname or "").lower()
    if "portfolio" in (source.get("source_id") or ""):
        return "Page: VC portfolio job board"
    if (source.get("job_list") or "").strip() == "true":
        return "Page: other job list or feed"
    if host.endswith(".edu"):
        return "Page: university programme page"
    if _ATS_HOST.search(host):
        return "Page: programme page on an ATS host"
    return "Page: firm or programme site"


# --- failure kinds ------------------------------------------------------------------

# In the order they are tested: the first match wins, so the specific ones come first.
BOT_CHECK = "bot-check"            # 429, or a Cloudflare "Security Check" page
WRONG_SHAPE = "wrong-shape"        # HTML where JSON was expected, or an empty board
REFUSED = "refused"                # 403: a firewall or a User-Agent rule said no
GONE = "gone"                      # 404/410, DNS gone, host refusing connections
TLS = "tls"                        # certificate or handshake failure
TIMEOUT = "timeout"
BROWSER_MISSING = "browser-missing"
BROWSER_TIMEOUT = "browser-timeout"
SHELL = "js-shell"                 # too little text: a JavaScript page read without a browser
SHRANK = "shrank"                  # the page lost most of its text since the last good read
RESTRUCTURED = "restructured"      # a README parsed to far fewer rows than before
REDIRECTED = "redirected"
SERVER_ERROR = "server-error"
OTHER = "other"
KINDS = (BOT_CHECK, WRONG_SHAPE, REFUSED, GONE, TLS, TIMEOUT, BROWSER_MISSING,
         BROWSER_TIMEOUT, SHELL, SHRANK, RESTRUCTURED, REDIRECTED, SERVER_ERROR, OTHER)

_RULES = (
    (BROWSER_MISSING, r"executable doesn't exist|playwright is not installed"),
    (BROWSER_TIMEOUT, r"browser:.*timeout"),
    (BOT_CHECK, r"\b429\b|security check|too many requests"),
    (WRONG_SHAPE, r"jsondecodeerror|not json|returned 0 postings|expecting value"),
    (REFUSED, r"\b403\b|forbidden"),
    (GONE, r"\b40[4]\b|\b410\b|name resolution|nodename nor servname|unrecognized name"
           r"|connection refused|network is unreachable|page taken down"),
    (TLS, r"certificate|ssl"),
    (TIMEOUT, r"timed out|timeout"),
    (SHELL, r"characters of text|javascript shell"),
    (SHRANK, r"shrank"),
    (RESTRUCTURED, r"parsed only"),
    (REDIRECTED, r"redirect"),
    (SERVER_ERROR, r"\b5\d\d\b"),
)
_COMPILED = tuple((kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in _RULES)


def error_kind(error: str, gone: bool = False) -> str:
    """The kind of failure an error message describes. `gone` is the page assessor's own
    verdict that a programme page has been taken down, which beats the message text."""
    if gone:
        return GONE
    for kind, pattern in _COMPILED:
        if pattern.search(error or ""):
            return kind
    return OTHER
