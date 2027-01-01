"""Render the digest body. Delivery itself is `deliver.issue`.

Issues rather than email: GitHub emails the owner when an issue is opened in their own
repo, so there is no SMTP, no API key that expires silently, and no deliverability
problem.

The body is one table -- urgency, company, position, notes -- and nothing else but the
calendar and health footers. It used to be two prose sections of checkbox list items,
which read as an explanation of the project rather than a list of things to go and do.
The checkboxes went with it: a GitHub task list only renders as a tickable box in a list
item, never inside a table cell, so the table and tick-to-dismiss were mutually
exclusive. `data/applied.tsv` survives as a hand-editable mute list.

Cadence is exactly one digest a day, every day -- no more and no less. A reminder has
to be reliable, and a fixed daily arrival is what makes silence diagnostic: no issue on a given morning means the job is broken, with no "maybe nothing
changed" ambiguity to explain it away. The cost is that quiet days mail too, so a quiet
day says so in the title ("(no changes)") and stays short enough to archive in a glance.

The "no more" half is load-bearing in the other direction. The schedule fires one tick
now, but a manual `workflow_dispatch` can still run alongside it -- that happened on
2026-09-14, when a late tick and a hand-dispatched run overlapped by twenty-one seconds
-- and either would otherwise be free to open its own issue. Two digests for the same
date is the same notification-fatigue failure as a daily "0 changes" email, so delivery
is capped -- see should_send and delivered_issue_exists.
"""
from __future__ import annotations

import datetime
import re

import calendar_reminders
from core import clock, models, paths, profile
from deliver import health, urgency
from enrich import bodies as enrich_bodies
from process import parse_readme, reuse, tiers

def _rollover_line(sources: dict[str, dict]) -> str | None:
    """Warn that the class-standing rules and season-named sources are for last season.

    Nothing else would: a ruled-out sophomore programme still prints in RULED OUT
    looking deliberate, and a 2027 list that has gone quiet passes every health check.
    """
    soon = (datetime.date.fromisoformat(clock.today_iso())
            + datetime.timedelta(days=profile.ROLLOVER_WARN_DAYS)).isoformat()
    if clock.recruiting_cycle(soon) <= profile.RULES_CYCLE:
        return None
    season = str(profile.RULES_CYCLE)
    named = sorted(sid for sid, row in sources.items()
                   if row.get("method") != "manual"
                   and (season in sid or season in row.get("url", "")))
    return (
        f"⚠ The Summer {profile.RULES_CYCLE + 1} season is starting, and this tracker "
        f"is still set up for Summer {profile.RULES_CYCLE}. The class-standing rules "
        "assume a first-year (OWNER_PROFILE, classify.SYSTEM_PROMPT rules 1 and 6, "
        "screen/rules.py sophomore and advanced-standing), so sophomore programmes are "
        f"being ruled out. Season-named sources to replace with next year's lists: "
        f"{', '.join(named) or 'none'}; also paths.SIMPLIFY_LISTINGS_URL. Then bump "
        "RULES_CYCLE in core/profile.py."
    )


def _stale_profile_line() -> str | None:
    """Nag when the owner profile has not been reviewed in a while.

    Every relevance call in the digest is made against `core.profile.OWNER_PROFILE`. When
    it drifts out of date nothing breaks visibly -- the digest still renders, the
    judgments still look confident, they are just answering last year's question. The
    CALENDAR block is the right home because it already carries recurring
    human-action reminders, and this line costs nothing on the days it does not fire.
    """
    try:
        reviewed = datetime.date.fromisoformat(profile.PROFILE_LAST_REVIEWED)
    except ValueError:
        return None
    days = (datetime.date.fromisoformat(clock.today_iso()) - reviewed).days
    if days < profile.PROFILE_REVIEW_AFTER_DAYS:
        return None
    return (
        f"Your interest profile was last reviewed {reviewed.isoformat()} "
        f"({days // 30} months ago) - are quant and maths still the priority? Every "
        "relevance call in this digest assumes so. Edit OWNER_PROFILE in core/profile.py "
        "and bump PROFILE_LAST_REVIEWED."
    )


# Nothing in the table is truncated. It used to be: a 96-character budget on Notes and
# 70 on Position, on the theory that GitHub wraps a long cell rather than scrolling it
# and an unbounded `why` turns four tidy rows into a wall of text.
#
# That traded the wrong thing away. On the 2026-09-13 digest every Notes cell ended in
# an ellipsis two lines in -- and because the model
# writes `why` as one sentence beginning with the posting's requirement, the clause
# that got cut was reliably the decisive one ("...and is a Summer 2027 role, so a
# first-year" — then nothing). A clipped sentence is worse than a tall cell: it ends
# mid-clause and the only way to recover the rest is to open the posting, which is the
# work the digest exists to save. Height is now managed by splitting the cell into
# labelled bullets instead, so a long note is scannable rather than a paragraph.
#
# Bullets inside a table cell are `<br>`-joined: GitHub renders a line break there but
# does not render a markdown list, so "- " per line would print literal hyphens.
BULLET_JOIN = "<br>"
BULLET = "• "

ROLLING_NOTE = "rolling — closes when full"

# Past this many sources, a filter line reports the count instead of the names.
MAX_FILTER_SOURCES = 6

# The first column is the tier and the reason for it: "SS · quant/ML role, small firm",
# "B · large firm". SS/S/A/B since 2026-11-20 (High/Medium before that, ACT NOW and
# WORTH A LOOK before 2026-10-08). The two top tiers are bold.
BOLD_TIERS = (tiers.SS, tiers.S)

# Which copy `render` trims for: the issue, or the email when it is over its own
# ceiling (`_fit`).
ISSUE, EMAIL = "issue", "email"


def _priority(tier: str, reason: str) -> str:
    label = f"**{tier}**" if tier in BOLD_TIERS else tier
    return f"{label} · {reason}" if reason else label


def _cell(text: str) -> str:
    """Flatten arbitrary text into something safe inside a markdown table cell.

    Two hazards, both of which have to be handled here rather than at the call sites: a
    literal pipe ends the cell, and a newline ends the whole row. Length is deliberately
    not one of them -- see the note on the bullet constants above.
    """
    return re.sub(r"\s+", " ", (text or "").replace("|", "\\|")).strip()


def _bullets(items: list[tuple[str, str]]) -> str:
    """(label, value) pairs as a bulleted list inside one table cell.

    An empty value is dropped rather than printed as "Year: not specified": a bullet
    that costs a line and says only that the posting was silent is noise, and its
    absence already carries the same information. An empty *label* is allowed, for the
    caveats, which read as sentences rather than as fields.
    """
    lines = []
    for label, value in items:
        value = _cell(value).rstrip(" .;,")
        if not value:
            continue
        lines.append(f"{BULLET}**{label}:** {value}" if label else f"{BULLET}{value}")
    return BULLET_JOIN.join(lines)


# An aggregator row's key carries the real employer, as a markdown link:
# "[InfiniteQuant](https://simplify.jobs/c/InfiniteQuant) / Quantitative Trader @ NYC".
# Matching the link shape rather than splitting every key on " / " is deliberate: a
# job-board key is "Title @ Location", and a title containing a slash ("Software
# Engineer / Backend") would otherwise be read as a company called "Software Engineer".
#
# The link is not the only shape, though: zshah-2027's Company cell is plain text, so its
# keys are "ABB / AI Robotics Intern @ Milpitas" and every one of them printed the list's
# own name as the company (2026-09-26, 14 rows). `parse_readme` builds every aggregator
# key as f"{entity} / {role}", so for those sources -- and only those -- the first " / "
# is the employer boundary by construction, linked or not.
_LINKED_ENTITY = re.compile(r"^\[([^\]]+)\]\([^)]*\)\s*/\s*(.+)$")
_PLAIN_ENTITY = re.compile(r"^(.+?)\s+/\s+(.+)$")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def _unlink(text: str) -> str:
    """Markdown link syntax down to its label.

    Escaping the brackets instead, which is what the first version did, rendered
    "[InfiniteQuant](url) / Quantitative Trader" as "(InfiniteQuant)(url) /
    Quantitative Trader" inside the cell -- the URL printed twice and the employer in
    parentheses.
    """
    return _MD_LINK.sub(r"\1", text)


def _company_and_position(judgment: models.Judgment) -> tuple[str, str]:
    """The table's company and position, with a Workday account name replaced by the
    real employer the classifier named ("Globalhr" is RTX)."""
    company, position = _split_company_and_position(judgment)
    if judgment.employer_name and _is_workday_account(company, judgment.change):
        company = judgment.employer_name
    return company, position


def _is_workday_account(company: str, change: models.Change) -> bool:
    for link in (change.posting_url, change.url):
        host = (link or "").split("//", 1)[-1].split("/", 1)[0].lower()
        if host.endswith(".myworkdayjobs.com"):
            account = host.split(".", 1)[0]
            return reuse.normalise_employer(company) == reuse.normalise_employer(account)
    return False


def _split_company_and_position(judgment: models.Judgment) -> tuple[str, str]:
    """Split one change into the table's company and position columns.

    Job-board rows are already keyed "Title @ Location", which is exactly the position
    column. Page-text rows are keyed on the programme name instead -- "Optiver
    FutureFocus (3 added, 1 removed)" -- so the company name would otherwise be printed
    twice and waste the only two columns that carry the identity of the thing.
    """
    change = judgment.change
    company = judgment.program_name or change.program_name or change.source_id
    position = change.key

    # Prefer the employer named in the row over the aggregator that carried it. For a
    # Simplify or zshah row, `program_names` is the list's own name, which is the same
    # useless string on every one of its 500+ rows.
    # This also has to win over `judgment.program_name`: the prompt names the
    # aggregator as the "tracked program", and the model hands that name straight back.
    linked = _LINKED_ENTITY.match(position)
    if not linked and change.source_id in parse_readme.REPO_CONFIGS and not change.structural:
        linked = _PLAIN_ENTITY.match(position)
    if linked:
        # .strip(): speedyapply's anchor wraps <strong>, which leaves "[ HRT ](url)".
        return _unlink(linked.group(1)).strip(), _unlink(linked.group(2)).strip()

    position = _unlink(position)
    title, at, _place = position.rpartition(" @ ")
    tracked = {n.strip().lower() for n in (change.program_name or "").split("|")}
    if at and not change.structural and company.lower() not in tracked:
        # A board row, and the model's programme is not one we track: it is the role, a
        # page heading ("Open Roles") or a variant of the firm's name. The employer is a
        # field of its own, and the board knows whose it is when the model does not say.
        company = judgment.employer_name or change.program_name or company
    if at and title.lower() == company.lower():
        return company, position
    if company and position.lower().startswith(company.lower()):
        position = position[len(company):].lstrip(" -–—:·,").strip()
        # What is left of a page-text key is the bare change count, "(2 added, 0
        # removed)", which is not a position and reads as a typo as a link label.
        if position.startswith("("):
            position = f"page updated {position}"
    return company, position or "page updated"


def _deadline_note(judgment: models.Judgment) -> str:
    """The deadline bullet's text: the rolling sentinel spelled out, or the date.

    A value the model returned that is neither `rolling` nor an ISO date is still
    shown, verbatim. It just never counts as urgent -- see `deliver.urgency`. Showing
    it is the point: a deadline the code could not parse is exactly the one a
    human needs to read.
    """
    if judgment.change.rolling or urgency.is_rolling(judgment):
        return ROLLING_NOTE
    return judgment.deadline


def _notes(judgment: models.Judgment) -> str:
    """The Notes cell: three labelled facts, then the caveats.

    Bullets rather than one run-on clause, because this column answers separate
    questions, read in this order: how long is left (Deadline), is the posting open to
    this applicant at all (Year), and where is it (Location). They used to be crushed into a
    single semicolon-joined sentence, which is what made the old truncation so costly --
    the class year and the location were inside the model's one prose sentence, so they
    were both only ever present by luck.

    **`why` is deliberately not here.** It was a fourth bullet justifying the row's
    presence, and it was removed on 2026-09-17 because the justification is redundant: a
    row in the table has already been judged relevant, so explaining that it is worth
    looking at repeats what its appearance in the digest already says.
    It was also the longest bullet by a wide margin. `why` is still requested, still
    stored on the Judgment, still in the artifacts and the state commit, and still
    printed in RULED OUT, as a few words -- where the row's presence proves the opposite.

    Ordered most-decision-relevant first. A rolling deadline changes what the owner
    does today; a confidence caveat only changes how far to trust a row already being
    read, so it goes last.
    """
    items: list[tuple[str, str]] = [
        ("Deadline", _deadline_note(judgment)),
        ("Year", judgment.class_year),
        ("Location", judgment.location),
        ("Backed by", judgment.change.backers),
    ]
    if not judgment.classified:
        items.append(("", "⚠ unverified — open the page"))
    elif judgment.confidence == "low":
        items.append(("", "low confidence, kept deliberately"))
    cell = _bullets(items)
    if cell:
        return cell
    # Nothing the posting stated and no caveat, which a page diff can produce: the
    # change is that a watched page moved, not that a posting appeared, so there is no
    # deadline or class year to report. An empty table cell reads as a bug, so fall back
    # to naming the kind of change. `why` is not used even here -- it is the one thing
    # this cell is no longer for.
    return {
        "removed": f"{BULLET}row disappeared from the source",
        "changed": f"{BULLET}page changed on the source",
    }.get(judgment.change.kind, f"{BULLET}no details stated on the posting")


VALUE = "value"
ELIGIBILITY = "eligibility"

# The deterministic screen's own `why` quotes the posting at length, which is what
# `.run/screened.json` is for. The digest prints only the rule, in a few words: RULED OUT
# had grown to 145 rows and 39,494 characters at a median of 271 a row, the largest block
# in the body, and a reason the reader can take in at a glance is all it needs to carry.
_SCREEN_LABELS = {
    "graduation-window": "graduates before 2030",
    "already-graduated": "degree already required",
    "advanced-standing": "juniors and above",
    "graduate-only": "graduate students only",
    "graduate-title": "graduate students only",
    "sophomore-title": "sophomores only",
    "engineering-field-title": "non-software engineering role",
    "non-us-location": "outside the US",
}

# The field a title-only rule-out matched, e.g. ("Civil Engineering").
_QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{3,60})[\"\u201d]")


def _ruled_out_line(judgment: models.Judgment) -> str:
    """One RULED OUT entry: the row and its reason in a few words.

    The model is asked for a two-to-five-word phrase when it rules a row out, so its
    `why` is printed as it stands. A screen rule-out is printed as its rule's label.
    """
    why = judgment.why or "not relevant"
    if judgment.screen_rule in ("out-of-field-title", "engineering-field-title"):
        quoted = _QUOTED.search(why)
        why = f"{quoted.group(1)} role" if quoted else "out-of-field role"
    elif judgment.screen_rule == "non-us-location":
        quoted = _QUOTED.search(why)
        why = f"outside the US ({quoted.group(1)})" if quoted else "outside the US"
    elif judgment.screen_rule in _SCREEN_LABELS:
        why = _SCREEN_LABELS[judgment.screen_rule]
    return f"- **{judgment.change.key}** — {why}"


def _table_row(priority: str | None, company: str, position: str, notes: str,
               url: str = "") -> str:
    """One table row. `priority` None is the underclassman block, which has no tier."""
    company = _cell(company)
    position = _cell(position)
    if url:
        # Any remaining brackets would terminate the link text early. By here the
        # markdown links are already reduced to their labels by `_unlink`, so this is
        # a backstop for a literal bracket in a job title.
        label = position.replace("[", "(").replace("]", ")")
        position = f"[{label}]({url})"
    if priority is None:
        return f"| {company} | {position} | {notes} |"
    return f"| {priority} | {company} | {position} | {notes} |"


def company_and_position(judgment: models.Judgment) -> tuple[str, str]:
    """Public alias. `jobs.daily` needs the same employer/position split the table uses
    when it records a pin, so the pinned row reads identically to the row it came from
    -- and so the two cannot drift into disagreeing about who the employer is."""
    return _company_and_position(judgment)


def _pinned_row(pin: models.PinnedRow, today: str) -> str:
    """A carried-over pin, deliberately compact.

    A pin is in the table because it is still open, not because anything happened to
    it, so it costs one line of facts rather than the full bullet cell: the owner has
    already read the cell on the morning the row arrived, and repeating it every day of
    the pin's week is what would make a standing block unreadable -- and, at 577 bytes a
    full row, undeliverable. "pinned <date>" is there so a row carried for several days
    says so instead of reading as today's news.
    """
    facts = [bit for bit in (pin.deadline, pin.class_year, pin.location) if bit.strip()]
    facts.append(f"pinned {pin.first_pinned}" if pin.first_pinned != today else "pinned today")
    return _table_row(None, pin.company, pin.position, _cell(" · ".join(facts)), pin.url)


def _judgment_row(judgment: models.Judgment, ranked: bool = True) -> str:
    company, position = _company_and_position(judgment)
    return _table_row(
        _priority(*urgency.rank(judgment)) if ranked else None,
        company,
        position,
        _notes(judgment),
        judgment.change.url,
    )


def render(
    judgments: list[models.Judgment],
    results: list[models.SourceMetrics],
    sources: dict[str, dict[str, str]],
    suppressed_applied: int = 0,
    suppressed_muted: int = 0,
    discovery_lines: list[str] | None = None,
    status_only: bool = False,
    enriched: dict[str, enrich_bodies.PostingBody] | None = None,
    filters: list[models.FilterReport] | None = None,
    usage: models.Usage | None = None,
    pinned: list[models.PinnedRow] | None = None,
    coverage_line: str | None = None,
    notes: list[str] | None = None,
    limit: int | None = paths.MAX_ISSUE_BODY_CHARS,
    channel: str = ISSUE,
) -> tuple[str, str]:
    """Return (title, body).

    `limit` is the issue's body ceiling, and the default is what gets posted. None gives
    every row: the full digest, which is the email on any morning under
    `paths.MAX_EMAIL_CHARS` and is kept with the workflow run. `channel=EMAIL` trims for
    the email instead (`mail.fit` picks its limit), in the email's own order and with
    its own notes.

    `notes` are the weekly pass's warnings, printed as the last HEALTH lines. They are
    rendered here rather than appended by the caller so that they count toward the
    limit: appended after the fit, they could push a body that fitted back over it.

    `status_only` says there was no news -- it only picks the title. The body is the
    same shape every day: on a quiet day that is the calendar block and the health
    block, which is exactly what a reminder with nothing to report should look like.
    """
    today = clock.today_iso()  # compared with the pin dates, which are recorded facts
    label = clock.digest_date()  # the title, and the date the one-a-day cap counts
    health_lines, escalated = health.source_lines(results, sources)

    # Sorted by tier, then by reason, best first (`urgency.order`). A stable sort, so the
    # order within a reason is unchanged and trimming from the end still drops the least
    # interesting row.
    underclass = [j for j in judgments if urgency.in_top_block(j)]
    rest = [j for j in judgments if j.relevant and not urgency.in_top_block(j)]
    # A change with nothing to apply to -- a programme page that moved, a new section
    # heading -- is listed under the table rather than tiered by its firm (2026-11-20).
    page_changes = [j for j in rest if tiers.is_page_change(
        j.change, sources.get(j.change.source_id, {}))]
    paged = {id(j) for j in page_changes}
    postings = sorted((j for j in rest if id(j) not in paged), key=urgency.order)
    ruled_out = [j for j in judgments if not j.relevant]

    # A blind source no longer marks the title. It used to append "(source failing)",
    # and some source was blind on every digest from 2026-11-03 to 2026-11-16, so the
    # suffix carried no information. Blind sources are still listed and counted in
    # HEALTH. What stays is the other half of the rule: a morning with
    # a blind source is never titled "(no changes)", because that would read as quiet.
    if status_only and not escalated:
        # Quiet days mail now, so the title has to carry the whole message for an owner
        # triaging a notification list without opening anything.
        title = f"Opportunity digest — {label} (no changes)"
    else:
        title = f"Opportunity digest — {label}"

    body: list[str] = [f"Opportunity digest — {label}", ""]

    # Degraded mode announces itself once, at the top. When every unclassified item
    # shares one reason -- almost always "no classifier credentials are configured" --
    # that reason is a fact about the whole run rather than about any row, and the rows
    # carry "unverified - open the page" individually anyway. This used to also suppress
    # a per-row `why` bullet; the bullet is gone, so all that remains is the notice.
    reasons = {j.why for j in judgments if not j.classified and j.why}
    if len(reasons) == 1:
        body.append(f"> Note: {reasons.pop()}")
        body.append("")

    # Postings built for first- or second-years come first, in their own block, since
    # 2026-10-08. They are the rows this owner is most likely to land, and they used to
    # compete for the top tier with every posting that had a deadline. A pin keeps a row
    # here every morning until its posting comes down; one that moved today prints its
    # full cell, and a carried one prints compactly -- see `_pinned_row`. Stanford's own
    # programme pages join them on the morning they change; see `urgency.is_stanford`.
    # The blocks `_fit` may shorten if the whole body will not fit, keyed by what it
    # trims first. Each is built best-first, so trimming from the end is always safe.
    blocks: dict[str, _Block] = {}

    moved = {j.change.change_id for j in judgments}
    first_years = [_judgment_row(j, ranked=False) for j in underclass]
    first_years += [_pinned_row(pin, today) for pin in (pinned or [])
                    if pin.change_id not in moved]
    if first_years:
        body.append(f"## ■ FOR FRESHMEN & UNDERCLASSMEN ({len(first_years)})")
        body.append("")
        body.append("_Built for first- or second-years (these count as SS), plus Stanford's "
                    f"own programmes. A posting stays here for {urgency.PIN_DAYS} days or "
                    "until it comes down; a Stanford page shows on the morning it changes._")
        body.append("")
        body.append("| Company | Position | Notes |")
        body.append("|---|---|---|")
        blocks[_FRESHMEN] = _Block(len(body), len(first_years))
        body += first_years
        body.append("")

    # Every other posting is one table sorted SS, S, A, B, and the first column says which
    # cell of the grid put it there. Blind sources are not in it (2026-11-19): they are
    # SOURCE BLIND lines in HEALTH, and the table is only things to apply to.
    #
    # The table is the first block trimmed if the whole digest will not fit. Built in
    # priority order, so trimming from the end always drops the least urgent row.
    table: list[str] = [_judgment_row(j) for j in postings]
    if table:
        body.append(f"## ■ OPPORTUNITIES ({len(table)})")
        body.append("")
        body.append("| Priority | Company | Position | Notes |")
        body.append("|---|---|---|---|")
        blocks[_TABLE] = _Block(len(body), len(table))
        body += table
        body.append("")

    if page_changes:
        body.append(f"## ■ PAGE CHANGES ({len(page_changes)})")
        body.append("")
        body.append("_Pages that changed with no posting to apply to. Open the page to "
                    "see what moved._")
        body.append("")
        blocks[_PAGE_CHANGES] = _Block(len(body), len(page_changes))
        for judgment in page_changes:
            company, position = _company_and_position(judgment)
            label = _cell(position).replace("[", "(").replace("]", ")")
            link = f"[{label}]({judgment.change.url})" if judgment.change.url else label
            body.append(f"- **{_cell(company)}** — {link}")
        body.append("")

    if ruled_out:
        body.append(f"<details><summary>■ RULED OUT ({len(ruled_out)})</summary>")
        body.append("")
        body.append("_Read and judged out of scope, with the reason in a few words._")
        body.append("")
        # Value first: they are the arguable ones, and the reader who opens this block
        # is usually opening it to disagree with one.
        blocks[_RULED_OUT] = _Block(len(body), len(ruled_out))
        for judgment in sorted(ruled_out, key=lambda j: j.ruled_out_by != VALUE):
            body.append(_ruled_out_line(judgment))
        body.append("")
        body.append("</details>")
        body.append("")

    if discovery_lines:
        body.append("## ■ DISCOVERED")
        blocks[_DISCOVERED] = _Block(len(body), len(discovery_lines))
        body += discovery_lines
        body.append("")

    month, reminders = calendar_reminders.for_month()
    body.append(f"## ■ CALENDAR ({month})")
    for reminder in reminders or ["Nothing scheduled for this month."]:
        body.append(f"- {reminder}")
    for reminder in calendar_reminders.ALWAYS:
        body.append(f"- {reminder}")
    for line in (_rollover_line(sources), _stale_profile_line()):
        if line:
            body.append(f"- {line}")
    body.append("")

    body.append("## ■ HEALTH")
    for line in health_lines:
        body.append(f"- {line}")
    # Weekly, with discovery. Off the artifacts for the same reason DISCOVERED is.
    if coverage_line:
        body.append(f"- {coverage_line}")
    # What the run cost, in the run's own report. A cost that only appears on a billing
    # page a day later is a cost nobody notices drifting upward.
    # Before the spend line, because it explains part of it: a change the screen
    # settled is a model call that did not happen.
    # Before the run-wide filter lines, because it comes first in the pipeline and
    # because a posting that could not be read is the reason a screen had no opinion
    # about it.
    enrich_line = enrich_bodies.health_line(enriched or {})
    if enrich_line:
        body.append(f"- {enrich_line}")
    # Every filter in the pipeline reports through one shape and is rendered by one
    # function, here: the per-source screens each checker applied, the two run-wide
    # mute filters, and the deterministic screen. The screen's tally used to be a
    # bespoke sentence read off a module global, which is why a stage could not be run
    # on its own -- `render` on a fresh process printed an empty line against
    # freshly-initialised counters.
    for line in health.filter_lines(filters or []):
        body.append(f"- {line}")
    spend = health.usage_line(usage or models.Usage())
    if spend:
        body.append(f"- {spend}")
    reused = sum(1 for j in judgments if j.outcome == models.REUSED)
    if reused:
        # Said beside the spend line because it is the other half of it: answers this
        # run had without paying, from process.reuse.
        body.append(
            f"- · {reused} judgment(s) reused instead of new model calls: the same posting "
            "judged earlier this cycle, or an employer rule 8 already ruled out.")
    if pinned:
        # A standing block is the one part of the digest that can grow without anyone
        # deciding to grow it, so its size is stated rather than left to be counted.
        # Carried rows print no reasoning, so without this line a reader could not tell
        # a block that is working from one that has quietly filled up with stale pins.
        carried = sum(1 for pin in pinned if pin.change_id not in moved)
        body.append(
            f"- {len(pinned)} underclassman posting(s) pinned to the top block; "
            f"{carried} carried over from an earlier morning. A pin stays "
            f"{urgency.PIN_DAYS} days, or until its posting comes down or its deadline "
            "passes."
        )
    if suppressed_applied:
        body.append(
            f"- {suppressed_applied} item(s) are muted in data/applied.tsv and were "
            "hidden. Delete the line to bring one back."
        )
    if suppressed_muted:
        # This filter reported through nothing at all until 2026-09-12, which is how it
        # went unnoticed that it was not filtering either.
        body.append(
            f"- {suppressed_muted} item(s) were hidden because every programme their "
            "source informs is muted=true in data/programs.csv."
        )
    if ruled_out:
        # Surfaced here as well as in the collapsed block: the filter silently eating
        # real opportunities is the failure mode worth noticing, and an implausible
        # count is the cheapest signal that it is happening.
        body.append(
            f"- {len(ruled_out)} of {len(judgments)} changes were filtered out by the "
            "classifier (see RULED OUT above)."
        )
    for note in notes or []:
        body.append(f"- ⚠ {note}")

    if limit is None:
        return title, "\n".join(body)
    return title, _fit(body, blocks, limit, channel)


class _Block:
    """A run of `size` lines starting at `start` in the body, which `_fit` may shorten."""

    def __init__(self, start: int, size: int) -> None:
        self.start, self.size = start, size


_TABLE, _RULED_OUT, _PAGE_CHANGES, _DISCOVERED, _FRESHMEN = (
    "table", "ruled_out", "page_changes", "discovered", "freshmen")

# The order `_fit` trims in. In the issue the table goes first because it is the
# largest block and the one built for trimming from the end; that was the only block
# trimmed before 2026-11-23, so the order leaves every digest that used to fit, trimmed
# or not, byte-identical. The rest go only when the table alone cannot make room, and
# the freshman block goes last because it is the most valuable rows in the digest.
# The email trims RULED OUT first. Its rows are the reasons for leaving postings out,
# which the issue keeps when it trims its table, so on a morning both are trimmed the
# email still carries the postings and the issue the reasons.
_TRIM_ORDER = {
    ISSUE: (_TABLE, _RULED_OUT, _PAGE_CHANGES, _DISCOVERED, _FRESHMEN),
    EMAIL: (_RULED_OUT, _TABLE, _PAGE_CHANGES, _DISCOVERED, _FRESHMEN),
}
# The full digest goes up with the workflow run as an artifact (daily.yml), so every
# note can point there. None of them names the run: a note has to render the same in
# `run.py render`, which has no run to name.
_KEPT = "The full digest is kept with this morning's workflow run for 7 days."
_ISSUE_REST = "The email carries them unless it is over its own size limit. " + _KEPT
_EMAIL_LIMIT = "the email's {ceiling:,}-character size limit"
_TRIM_NOTES = {
    ISSUE: {
        _TABLE: "rows did not fit GitHub's {limit:,}-character issue body limit and "
                "were withheld here, least urgent first. " + _ISSUE_REST,
        _RULED_OUT: "rule-outs did not fit GitHub's {limit:,}-character issue body "
                    "limit and were withheld here, value rule-outs kept first. "
                    + _ISSUE_REST,
        _PAGE_CHANGES: "page changes did not fit GitHub's {limit:,}-character issue "
                       "body limit and were withheld here. " + _ISSUE_REST,
        _DISCOVERED: "discovery lines did not fit GitHub's {limit:,}-character issue "
                     "body limit and were withheld here. " + _ISSUE_REST,
        _FRESHMEN: "rows did not fit GitHub's {limit:,}-character issue body limit and "
                   "were withheld here. " + _ISSUE_REST,
    },
    EMAIL: {
        _TABLE: f"rows did not fit {_EMAIL_LIMIT} and were left out, least urgent "
                f"first. {_KEPT}",
        _RULED_OUT: f"rule-outs did not fit {_EMAIL_LIMIT} and were left out, value "
                    f"rule-outs kept first. The issue lists them unless it is over its "
                    f"own limit. {_KEPT}",
        _PAGE_CHANGES: f"page changes did not fit {_EMAIL_LIMIT} and were left out. "
                       f"{_KEPT}",
        _DISCOVERED: f"discovery lines did not fit {_EMAIL_LIMIT} and were left out. "
                     f"{_KEPT}",
        _FRESHMEN: f"rows did not fit {_EMAIL_LIMIT} and were left out. {_KEPT}",
    },
}
_CUT_NOTICES = {
    ISSUE: "- ⚠ _This issue was cut at GitHub's {limit:,}-character issue body limit "
           "after every trimmable block was emptied. " + _KEPT + "_",
    EMAIL: f"- ⚠ _This email was cut at {_EMAIL_LIMIT} after every trimmable block "
           f"was emptied. {_KEPT}_",
}


def _fit(
    body: list[str], blocks: dict[str, _Block],
    limit: int = paths.MAX_ISSUE_BODY_CHARS, channel: str = ISSUE,
) -> str:
    """Join the body, trimming blocks until GitHub will accept it. Always fits.

    A 422 for an over-long body opens no issue at all. The email and the state commit
    both run after the issue opens, so a busy morning loses them too. That is the
    failure this project cares about most. Silence is supposed to mean broken, and it
    did, but the reader has no way to know which morning it was or what it would have
    said.

    Trimming is the last resort and not a strategy. The digest is short because the
    screen and the classifier are selective; when it is still too long, rows go from
    the end of each block in `_TRIM_ORDER`, and each trimmed block says how many it
    withheld. It does nothing at all to a digest that already fits, so the
    byte-identical re-render property is untouched on every normal day.

    Until 2026-11-23 only the table could be trimmed, and a body still too long without
    it was returned whole so that delivery would fail loudly. That morning showed what
    a failed delivery costs. The weekly discovery notes were appended after the fit and
    took a trimmed body back over the limit (by about 1,800 characters, reproduced),
    and the email and the state commit were lost with the issue. The notes now go
    through `render`, and the final fallback is a cut at a line boundary, followed by a
    line saying the issue was cut.

    The email is trimmed the same way when it is over `paths.MAX_EMAIL_CHARS`, with
    `limit` chosen by `mail.fit` and its own order and notes.
    """
    rendered = "\n".join(body)
    if len(rendered) <= limit:
        return rendered

    kept = {name: block.size for name, block in blocks.items()}

    def assemble() -> str:
        out: list[str] = []
        cursor = 0
        for name, block in sorted(blocks.items(), key=lambda item: item[1].start):
            keep = kept[name]
            out += body[cursor:block.start + keep]
            if keep < block.size:
                note = _TRIM_NOTES[channel][name].format(
                    limit=limit, ceiling=paths.MAX_EMAIL_CHARS)
                out += ["", f"- _{block.size - keep} of {block.size} {note}_"]
            cursor = block.start + block.size
        return "\n".join(out + body[cursor:])

    for name in _TRIM_ORDER[channel]:
        if name not in blocks:
            continue
        # Reassembled each time: the note's own length is part of what has to fit, and
        # its digits change as rows come off.
        for keep in range(blocks[name].size - 1, -1, -1):
            kept[name] = keep
            candidate = assemble()
            if len(candidate) <= limit:
                return candidate
    return _cut(assemble(), limit, channel)


def _cut(text: str, limit: int, channel: str = ISSUE) -> str:
    """The last resort: whole lines up to the limit, then a line saying it was cut."""
    notice = _CUT_NOTICES[channel].format(limit=limit, ceiling=paths.MAX_EMAIL_CHARS)
    head = text[:limit - len(notice) - 1]
    if "\n" in head:
        head = head[:head.rindex("\n")]
    return head + "\n" + notice
