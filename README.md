# Internship Opportunity Tracker

Daily GitHub Actions job that watches ~300 sources (about 600 job boards, program
pages and internship lists in all) for new internship postings. Each morning it reads
what changed overnight, drops postings the user can't apply to, ranks the rest, and
sends one table as a GitHub Issue and an HTML email through
[Resend](https://resend.com). Running daily since 2026-09-06. Model calls cost a median
$0.19 a day.

```
Opportunity digest — 2026-11-18

## ■ FOR FRESHMEN & UNDERCLASSMEN (6)

| Company           | Position                                   | Notes                                    |
|-------------------|--------------------------------------------|------------------------------------------|
| AISC              | Fast Start Scholarships (2027–2028)        | • Deadline: 2026-12-01                   |
| Molina Healthcare | Customer Experience & Analytics Intern     | freshman or sophomore · pinned 11-13     |

## ■ OPPORTUNITIES (104)

| Priority                            | Company     | Position                                 | Notes                        |
|-------------------------------------|-------------|------------------------------------------|------------------------------|
| **SS** · quant/ML role, small firm  | Avary.ai    | Quality Assurance (QA) Intern            | • Location: San Jose, CA     |
| **S** · near-target firm            | Anduril     | 2027 Machine Learning Engineer Intern    | • Location: Santa Ana, CA    |
| A · small firm                      | Scout Space | Computer Vision Engineer Intern, AI/ML   | • Location: Reston, VA       |
| B · large firm                      | Epic Games  | Tools Programmer Intern (Graphics)       | • Location: Cary, NC         |
| …                                   |             |                                          |                              |

## ■ PAGE CHANGES (1)
- **NIST SURF** — page updated (3 added, 0 removed)

<details><summary>■ RULED OUT (161)</summary>

- Little Caesars / Innovation Intern — non-tech employer
- Sheetz / Business Intelligence Analytics Intern — role outside target fields

</details>

## ■ HEALTH
- classifier: 146 calls · 570,697 in · 54,147 out · ~$0.157 est. (gpt-5-mini, effort=low)
```

Real postings from 2026-11-18 and 11-19, in the current tier format.

## Table of Contents
- [Overview](#overview)
- [How It Works](#how-it-works)
- [Results](#results)
- [Reflection](#reflection)
- [Resources](#resources)
- [Appendix](#appendix)
- [Running locally](#running-locally)

## Overview

First-year opportunities are easy to miss until they've closed. Most are a named
underclassman program (Jane Street FTTP, IMC Launchpad, Akuna Academy) or a Summer 2027
posting on some firm's job board, and neither is announced. Programs open on no fixed
schedule, quant firms fill before their stated deadlines, and the aggregator repos most
students use are wide but late. Checking 150 pages by hand every morning doesn't scale.

The core is a snapshot of every source, diffed against yesterday's. Most later work
fixed the ways that diff went wrong ([Reflection](#reflection)).

What the project involved:

1. A pipeline shape enforced by a test: eight stages, each importing only those below
   it, checked by walking every module's syntax tree.
2. Failures that don't crash, like a source quietly returning zero rows for months.
3. HTTP against real job sites: `httpx`, circuit breakers, `robots.txt`, User-Agent
   policy, a Cloudflare check, six ATS vendor APIs.
4. Messy input: markdown tables, HTML boards and JSON feeds, with emoji, relative dates
   and headings that change for no reason.
5. An LLM as one part of a program: a deterministic screen first, a JSON schema on the
   output, and without an API key everything still reaches the digest unclassified.
6. Git as a database, with byte-identical CSV writes so `git log` stays readable.
7. Cost accounting. 81% of the most expensive run was reasoning tokens, so the digest
   prints each run's spend.

Files worth reading, roughly in order:

1. [`run.py`](run.py): entry point. Each stage runs on its own (`gather | process |
   enrich | screen | classify | render | deliver | all`), which is how a bad morning
   gets debugged.
2. [`jobs/daily.py`](jobs/daily.py): the stages composed into the morning digest, on one
   screen.
3. [`process/parse_readme.py`](process/parse_readme.py): the noise problem. Almost every
   rule traces back to one bad morning.
4. [`classify.py`](classify.py): the model call and the nine rules its prompt enforces.
5. [`deliver/urgency.py`](deliver/urgency.py): what goes at the top. It has been wrong in
   both directions.
6. [`data/`](data/): the database. 369 programs, 279 sources, the board lists behind the
   three bulk sources, and a snapshot per source, committed every run.
7. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): the long version, with every failure
   mode, its cost, and why the fix looks the way it does.

### Sources

- Aggregators (12): someone else's curated list, like the SimplifyJobs internship repo.
  Wide, late and thin on detail, but they catch firms nobody would think to look up. 16
  VC portfolio boards do the same for startups, and a company is on Sequoia's or
  Khosla's board only because the firm invested in it.
- A named employer's whole board, filtered here. 99 through an ATS API (Greenhouse,
  Workday, Ashby, Lever, Phenom, Eightfold), 356 small employers' boards in bulk, and
  firms on no public ATS (Hudson River Trading, Headlands, Renaissance) as page text.
- A specific program's own page: Jane Street FTTP, IMC Launchpad, MIT Pokerbots.

A single posting link is never a source, because posting URLs expire within the year.
Adding one makes the tool climb to the employer's board and watch that instead.

The firm list came from published lists of quant firms, not memory. A version built from
recall missed WH Trading, GTS, Bluefin, Eschaton, Kore, Vector, Freestone Grove, Laurion,
Rokos, Quantbot, Trexquant, Mako and BlackEdge, and the whole category of named first-
and second-year discovery programs.

## How It Works

Eight stages in a fixed order. Each writes a file the next one reads, so any stage can
re-run on its own.

```
gather    →  fetch every source                       most of a ~21 min run
process   →  parse and diff against yesterday         0.7s, no network
enrich    →  fetch the posting behind each row        scales with changes, not postings
             that moved
screen    →  rule out what a quoted phrase settles    deterministic, no model
classify  →  one model call per remaining change      ~$0.10-0.16 a day since 2026-11-15
render    →  build the digest
deliver   →  open the issue (once a day), then email the digest
```

`enrich` is the second network stage. It runs after the diff and fetches bodies only for
rows that moved, not the ~33,000 postings on the boards.

The stage boundary is tested: `run.py all` then `run.py render` gives a byte-identical
digest with no network or model call. HEALTH reads from a stored metrics object for that
reason.

`deliver` opens one GitHub Issue a day (the archive, and what the once-a-day check
reads), then emails the same digest as HTML. On a busy morning the issue is cut to fit
GitHub's 65,536-character limit. The email keeps every row up to 250,000 characters.
Each workflow run keeps the full digest as a 7-day artifact.

### Filters

Most of what is read gets thrown away, in this order:

| Filter | Kind | What it does |
|:---|:---|:---|
| Student and US screens | deterministic | Drop non-student and non-US postings: about 30,000 and 600 rows on a typical day |
| `screen/rules.py` | deterministic | Rule a posting out on a phrase it can quote ("rising junior", "PhD candidates"). Never rules one in. Removed 36% of model calls with no wrong rule-outs |
| `classify.py` | model | Judge what the screen had no opinion on. JSON out: eligibility, class year, location, deadline, and labels for firm field, firm size and role field. A fixed table turns the labels into a tier or a rule-out |

Text that couldn't be fetched is never grounds for a rule-out. Every filter's count is in
HEALTH, and every classifier rule-out is listed with a short reason in a collapsed RULED
OUT section. A filter that removes things silently is how a source goes blind unnoticed,
which has happened twice here.

### Tunable constants

| Name | Value | What it does |
|:-----|:------|:-------------|
| `MAX_CHANGE_RATIO` | 0.25 | An aggregator with more than 25% of its rows changed has been restructured. Collapse it to one line |
| `MIN_CHANGES_TO_COLLAPSE` | 25 | Must trip along with the ratio, so a small repo turning over normally is left alone |
| `MAX_CHANGES_PER_BOARD` | 25 | Same guard for ATS boards, as a flat number |
| `QUARANTINE_AFTER_FAILURES` | 3 | After three failures in a row a source backs off: 6, 12, 24, 48, then 72 hours |
| `FAILURE_ESCALATION_THRESHOLD` | 3 | After three failures in a row a source is marked SOURCE BLIND in HEALTH and counted on the summary line |
| `MIN_TEXT_HTML_RATIO` | 0.0015 | Text-to-HTML floor. Catches a JavaScript shell serving 221 characters out of 402KB |
| `MIN_ABSOLUTE_CHARS` | 500 | Less text than this means the page didn't really load |
| `SHRINK_RATIO` | 0.4 | Below 40% of its last good size, a page was redesigned or blocked. Measured per source |
| `MAX_ISSUE_BODY_CHARS` | 65,536 | GitHub's limit. Over it, the API returns 422 and opens nothing, so the issue drops its least urgent rows. A row is ~577 bytes, so about 126 changes fit |
| `MAX_EMAIL_CHARS` | 250,000 | HTML and text parts together. A 342,689-character email was quarantined by the receiving mail filter on 2026-12-03, and a 204,741 one arrived the day before. Over the ceiling, the email drops rule-outs first, then its least urgent rows |
| `MAX_CLASSIFICATIONS_PER_RUN` | 250 | Spend ceiling, counted after the screen. Hit on 17 of 35 days from 2026-10-10 to 11-13, with rows past it printed unjudged. Since judgments are reused per posting, runs from 2026-11-15 have used 86 to 146 calls |
| `CLASSIFY_REASONING_EFFORT` | `low` | Was `minimal`. See [classifier reasoning effort](#classifier-reasoning-effort) |
| `REQUEST_DELAY_SECONDS` | 1.0 | One request at a time, under an honest User-Agent |

## Results

| Measure | Value |
|:---|:---|
| Sources | 279: 267 fetched, plus 12 that block automation and are checked by hand |
| Breakdown | 99 ATS boards, 152 watched pages (16 of them VC portfolio boards), 12 aggregator repos, 3 bulk sources covering 356 small employers' boards, the NSF REU feed, and the 12 manual ones |
| Read each morning | About 33,000 job-board postings, cut to student roles and diffed against 116 board snapshots and 153 page snapshots |
| Programs in the database | 369 |
| Digests delivered | Every day from 2026-09-06 to 2026-11-18, 74 days |
| Cost | Median $0.19 a day over 64 digests (2026-09-16 to 11-18), range $0.007 to $0.30, $11.18 in total |
| Tests | 470, of which 6 skip without an API key |
| Code | About 13,000 lines across 56 modules, plus 7,500 lines of tests |
| Runtime | Median 21 minutes on the Actions runner (13 to 31 over the last 30 runs), almost all of it `gather` |

### Coverage compared with Simplify

`process/coverage.py` compares the tracker weekly with
[Simplify](https://github.com/SimplifyJobs/Summer2027-Internships), the most used
internship list, and records each week in [`data/coverage.csv`](data/coverage.csv). On
2026-11-13:

| Scope | Tracker | Simplify | Tracker has, Simplify doesn't | Of those, on no public list |
|:---|---:|---:|---:|---:|
| Open US internships in quant, math, CS, data and ML | 2,644 | 1,670 | 1,300 (+78%) | 63 |
| Quant only | 198 | 157 | 73 (+46%) | 16 |

"On no public list" means the posting came from an employer's own board and is on none
of the aggregators the tracker reads, Simplify included.

Why the figure is a floor:

- Simplify is measured from its whole `listings.json`, every active posting under any
  term. An earlier comparison against the tracker's partial snapshot of Simplify gave
  2.3x, which was wrong.
- Both sides are deduplicated the same way, by posting link, or else by company plus
  most of the title words. The second rule merges some different roles, which can only
  lower the tracker's count.
- Graduate-only and non-US postings are excluded on both sides.
- Same method, growing watchlist: +14% on 2026-10-01, +37% on 10-08, and +53% to +93%
  weekly since 10-12.
- "On no public list" shrinks as the tracker reads more lists (125 in October, 63 on
  11-13).

### Selectivity

Over 59 digests (2026-09-16 to 11-13), half the changed postings (6,775 of 13,621) were
ruled out on class year, field or employer, each listed in RULED OUT. A median of 72 rows
a day reached the table and 9 the underclassman block. As the watchlist grew, the table
median rose to 131 over the last 30 of those days. About 92% of job-board postings are
dropped as non-student roles before any diff (30,295 of 33,082 on 2026-11-13).

### Source reliability

Failed mornings over the 31 days to 2026-11-19:

- Vendor job-board APIs (Greenhouse, Ashby, Lever, Phenom, Eightfold, the bulk boards,
  the NSF feed): none
- Workday: 14%, all from a Cloudflare check that started around 2026-11-14, worked around
  on 11-19
- GitHub lists: 9%, when their authors changed the format
- Watched pages: 1-5% by kind, mostly pages taken down between seasons, redesigned, or
  served as JavaScript shells

`run.py sources` prints the same tables from committed history. Each failure's cause
has been recorded in `data/sources.csv` since 2026-11-20.

### Delivery speed

Median hours from an employer publishing a Greenhouse posting to it being listed,
measured 2026-10-01: Simplify 4.1, tracker 17.1. The digest is read once a day, so
faster polling wouldn't change what reaches the user. The advantage is coverage.

Other measurements:

- About 1,300 of 7,059 posting links appear on more than one source (2026-11-13). The
  overlap is deliberate, so one new role at a well-covered firm can arrive as three or
  four changes ([deduplication](#deduplication)).
- Of the 1,181 rows read from the biggest aggregator, none mention a class year, so
  urgency has to read the posting itself.

## Reflection

Most of the better design decisions exist because something broke first.

### The 2026-09-14 outage

The job reported 469 changes across about 480 rows whose text hadn't changed. The digest
passed GitHub's 65,536-character limit, the issue API returned 422, and since the crash
came before the state commit there was no snapshot either. The day lost its digest and
its record.

The cause was one aggregator's section headings, which carry a count:

```markdown
## Summer 2027 (300 employer-stated)
```

Row identities include the section heading on purpose, because two repos list the same
company under more than one heading. So the count was part of every key beneath it. One
new posting changed the count, and all ~300 rows reported as removed and added at once.

Three fixes:

1. `stable_heading` strips a trailing parenthetical that starts with a digit, so
   `Quantitative Finance (Advanced)` is kept.
2. The digest trims to fit instead of failing to send. The table is built in priority
   order, so dropping rows from the end removes the least urgent, and the digest says how
   many it dropped.
3. A repo that changes too much of itself at once collapses into one line. The ATS
   parsers had this guard from the start and the README parsers didn't.

The third matters most because it covers sources not added yet. Before it, each repo's
decorations (emoji, relative-age columns, "recently posted" flames) were listed by hand,
and one repo with three markers configured still churned 39 postings on a fourth. The
collapse guard doesn't need to know what changed.

### Urgency ranking

The top tier is only useful if it's short. It took five versions:

1. Every relevant, confidently classified row: 22 generic rows, and an empty tier below.
2. Two regexes on the row text. On 2026-09-13 the block held 27 rows, 18 of them real,
   none of the 18 urgent. Both versions read only the snapshot row (title, location,
   links), while the deadline sat in the posting body.
3. Rolling review, or a close date within 21 days. By 2026-10-08 "rolling" had put 10 of
   the 18 High rows there, because most postings say it.
4. No deadlines. Applications go out the morning a posting appears, so a close date
   doesn't change the order of work, and 80 to 90% of rows had read "Medium · no deadline
   stated". High became a discovery program, a posting naming first-years, or a small
   firm. The deadline is still printed in Notes.
5. No value judgment from the model (2026-11-20). Asked whether an employer was worth a
   first-year's time, it had ruled out D. E. Shaw as a "large finance employer" and kept
   Little Caesars. Now it only labels firm field, role field and firm size, and a fixed
   table in [`process/tiers.py`](process/tiers.py) assigns the tier:

| Firm | Quant or ML/AI role | SWE, data science or cybersecurity role | Other role |
|:---|:---|:---|:---|
| Quant or ML/AI firm | SS if small, S if large | S | QA or ops counts as in-field, otherwise ruled out |
| Big tech or AI-heavy (near-target) | S | S | ruled out |
| Other tech or finance | A if small, B if large | A if small, B if large | ruled out |
| Non-tech | B (ML/AI or data roles only) | ruled out | ruled out |

Startups, growth-stage companies and firms the model doesn't recognize count as small.
Postings built for first- and second-years are SS, in their own block above the table,
once they pass the field check. A firm's first labels are stored in `data/employers.csv`
and reused, so one employer's postings can't land in different tiers, and two columns
there override the model by hand. Changed program pages are listed under the table.
Cybersecurity sits with software engineering until the rules are rewritten for a
second-year applicant (`profile.RULES_CYCLE`).

### Deduplication

Posting text can't be trusted to match across sources. One PIMCO role read "Software
Engineering Intern - Technology Analyst" on one aggregator and "2027 Summer Intern -
Technology Analyst, Software Engineering" on another, and "Aquatic / QR" and
"Quantitative Researcher, Intern (Summer 2027)" were the same job with no words in
common.

Identity comes from the link instead: a Greenhouse job number, a Workday requisition, a
Lever or Ashby UUID. Only a posting link counts, never the company page next to it,
which would have merged every PIMCO row into one. A row with no posting link is never
merged.

### Classifier reasoning effort

At `effort=minimal`, on the first morning of a rule filtering generic software
internships at large non-tech firms, the classifier ruled out Figma twice, Robinhood
three times and Datadog once, each time answering "is this firm quant?" instead of the
question asked. Raising effort to `low` and naming real companies in the prompt fixed it.

Since 2026-11-20 the model only labels, and the tier table does the ruling out. A
ruled-out row is still printed with its reason in RULED OUT. Every eligibility question
leans toward keeping, because a false negative costs a real opportunity and a false
positive costs a glance.

The labels are checked against 109 hand-labeled real postings in
[`tests/eval/`](tests/eval/), with posting text frozen. On a set the prompt was never
tuned on, 23 of 27 got all three labels right and 25 of 27 landed in the expected tier.
Nearly every miss was the field of a company the model didn't know. The script makes live
model calls, so it's run by hand before a prompt change.

Judgments are stored per posting (employer plus title) and reused under the same prompt
version, and a non-tech employer's verdict is reused for its generic titles. Replayed
over 30 days, that avoided 36% of model calls.

### Limitations

1. Citadel returns 403 to the tracker's User-Agent and 200 to a browser's. Spoofing would
   take one line, and the tracker doesn't lie about its client. Sources like this are
   `manual` and show up as monthly calendar reminders. Citadel's internships arrive
   through the speedyapply Quant lists, but Discover Citadel, a first-year program, is
   still a blind spot.
2. Workday's Cloudflare check (from about 2026-11-14) answered `httpx` with a "Security
   Check" page and `urllib` and `curl` normally, all under the same User-Agent. From the
   Actions runner, `httpx` got through on 8 of 27 boards and `urllib` on 27 of 27, so
   Workday requests now use `urllib`. If that's refused too, those boards go to `manual`.
3. Pages that render entirely in JavaScript. Workday postings are read through the JSON
   endpoint behind the page, and other pages through headless Chromium under the same
   User-Agent. About one changed posting in ten still can't be read, mostly Workday
   employers whose endpoint refuses the tracker. Those are judged on the row alone and
   never ruled out on class year.
4. GitHub drops scheduled runs with no log, and starts the rest late (3.5 to 5 hours in
   September, 7 to 10 in November). The job is scheduled at midnight Pacific as headroom,
   and the code doesn't assume runs arrive on time or in order.
5. The user's interests are one paragraph passed to the model on every judgment. If it
   goes stale nothing fails, and digests are sorted against old interests while still
   looking fine. A review date puts a reminder in the digest.
6. It's built for one person. Generalizing the profile, eligibility rules and watchlist
   would be a rewrite.

### Lessons

The collapse guard should have come before the parsers, not after the incident. Any diff
over a list someone else controls needs a limit on how much of it can change at once.

Read the error page before naming the cause. When the Workday boards started failing
with 429, a retry-after-a-pause was built for rate limiting. The response body said
"Security Check" the whole time, and the retry was refused on every board.

## Resources

- [GitHub Actions docs](https://docs.github.com/en/actions) for scheduling, permissions
  and the state-commit pattern. Measured here, `schedule:` was less reliable than the
  docs suggest.
- [httpx](https://www.python-httpx.org/), and the API docs for Greenhouse, Lever, Ashby,
  Workday, Phenom and Eightfold. Each of those boards has a JSON endpoint behind the
  rendered page, and a JavaScript shell usually does too.
- [Anthropic's](https://docs.anthropic.com/) and
  [OpenAI's](https://platform.openai.com/docs) API docs for structured output. The
  classifier runs against either. Day to day it uses `gpt-5-mini` on Azure, paid for with
  student credit.
- [Resend](https://resend.com) for the email, sent from a domain verified by DNS records.
- Published lists of quant firms, for building the watchlist.
- **AI Disclaimer:** I used Claude heavily on this project, considerably more than on the
  backtester, and it would be dishonest to present it otherwise. The design decisions are
  mine and I can defend every rule in here. Most of them exist because I read a bad digest
  and said "that's wrong, here's why." But a lot of the implementation was written with an
  agent, and the long-form documentation in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
  was drafted that way too. Where that showed up as a risk, it showed up the way it does
  for everyone: code that looked right, passed tests, and encoded an assumption nobody had
  checked. The 469-change morning was one of those. I kept the incident write-ups in the
  repo partly so that's on the record.

## Appendix

### Git as the database

State lives in the repo as CSVs, committed back every run, so `git log` shows which page
changed on which morning. Two commit messages tell the cases apart:

```
state: heartbeat 2026-09-06 (no upstream changes)   <- ran, nothing moved
state: 2026-09-07 upstream changes detected         <- something actually moved
```

`git log --oneline --grep="upstream changes"` lists the real change days. Working out
why one run cost 34 cents meant pulling the before and after snapshots out of two state
commits, re-running the diff to recover the exact 77 changes, and re-tokenizing the
prompts, all from git.

CSV writes have to be byte-stable, or every run becomes a whole-file diff. The Excel
exports are rebuilt only when a CSV changes, since `openpyxl` output differs on every
save.

### Failure reporting

A failure must never look like a quiet day. "The fetch failed" and "the fetch worked and
nothing changed" are different results, reported differently. Zero rows parsed is an
alert, and an HTTP 200 with the wrong shape (`{"error": "rate limited", "jobs": []}`) is
a failure, not an empty board.

A digest goes out every day, and a quiet day is just the title plus the calendar and
health blocks. Mailing only on changes made a missing email ambiguous. Now it always
means the job is broken.

The circuit breaker stops fetching a source that keeps failing, but HEALTH still lists it
as SOURCE BLIND. A source the job stopped checking is the one a user is least likely to
notice.

### Applicant tracking systems

An applicant tracking system (Greenhouse, Workday, Ashby, Lever and others) is the
software behind a company's careers page, usually a thin layer over a JSON feed that is
reachable, often documented, and more stable than the HTML. That's why 99 sources are
ATS rows, giving structured titles, locations, requisition IDs and often full
descriptions instead of prose to diff.

A JavaScript shell doesn't mean a site can't be read. Susquehanna was on the manual list
(221 characters of text from 402KB of HTML) until `careers.sig.com/api/jobs` turned up,
answering the tracker's ordinary User-Agent with 263 postings, descriptions included.

A weekly pass checks every watched page for known ATS vendor domains and proposes what it
finds. A keyword version produced ten false positives out of twenty-four hits, nine on
the word "leverage".

### Source discovery

A weekly job proposes sources not yet watched, into a CSV and the digest. It never edits
the live watchlist. Each candidate gets one model call for high or low priority with a
one-sentence reason, and only an explicit "low" is discarded.

Discarded candidates are still written down, marked as the model's call rather than the
user's, and the discard count goes in the digest. No API key, a failed call, or any
answer other than exactly `low` keeps the candidate. A wrong discard is effectively
permanent, and a wrong keep costs one line.

The strongest test is whether a board was found inside an aggregator already watched,
since its postings arrive anyway. That rule cut a re-judged batch from 18 proposals to 5.
Quantitative finance is the exception, where the tracker reads every posting a firm has.
Without it, Chicago Trading Company's Summer 2027 quant internships would have been
discarded.

### Layering

Eight levels. A module may import only the levels at or below its own.

| Level | Package | Rule |
|:--|:--|:--|
| 0 | `core/` | Shapes and constants. No I/O of any kind |
| 1 | `persist/` | All storage, read and write. The only layer that may open a file for writing |
| 2 | `gather/` | Source network I/O, and whether to fetch at all |
| 3 | `process/` | Pure transformation. No network, no model, no writes |
| 4 | `enrich/` | The second network stage: posting bodies for changed rows only |
| 5 | `screen/` | Deterministic verdicts. May rule out, never in |
| 6 | `classify.py` | One model call per change the screen had no opinion on |
| 7 | `deliver/` | Every string the user sees is composed here, and the issue and email are sent from here |

Only `gather`, `enrich` and `deliver` may import `httpx`, and only `persist` may write a
file. [`tests/test_layering.py`](tests/test_layering.py) checks all three by parsing each
module's source instead of importing it, because an import inside a function is
invisible to an import-time check. It caught one that way during the refactor.

---

## Running locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/python run.py all --dry-run        # fetch everything, print the digest, write nothing
.venv/bin/python run.py all --only nuft-2027 --dry-run
.venv/bin/python -m unittest discover -s tests
```

`--dry-run` still requests every source, so a full run takes a while. It opens no issue,
sends no email and writes no state. The email it would have sent goes to
`.run/digest.html`, and the full digest to `.run/digest_full.html`. Six tests skip
without `ANTHROPIC_API_KEY` or `AZURE_OPENAI_API_KEY`. Neither key is needed to run the
job. Without one, every change reaches the digest unclassified.

Source reliability by kind, from committed history (no network):

```bash
.venv/bin/python run.py sources --days 30
```

Classifier score against the labeled postings (about 110 model calls):

```bash
AZURE_OPENAI_ENDPOINT=... .venv/bin/python tests/eval/classifier_eval.py
```

The email needs three repository secrets: `RESEND_API_KEY`, `DIGEST_EMAIL_FROM` and
`DIGEST_EMAIL_TO`. Without them the issue is the only delivery.

Python 3.14. Dependencies: `httpx`, `openpyxl`, `anthropic`, `openai`, `playwright`,
`markdown`.
