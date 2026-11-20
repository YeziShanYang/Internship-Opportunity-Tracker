"""`run.py sources`: how reliable each kind of source has been, and why it failed.

A report, not a stage. It reads the committed history of data/sources.csv -- the job
commits that file every morning, so each day's state commit records which sources had a
failure streak running and, since 2026-11-20, what kind of failure it was
(`last_error_kind`). Nothing is fetched and nothing is written.

A morning counts as failed for a source when that day's state shows a failure streak
running and the page is not one already known to be taken down: a quarantined source
keeps its streak, so "we stopped looking" counts as failed, which is the rule HEALTH
follows too. Taken-down programme pages are counted separately, because they are
watched for their return rather than being broken.
"""
from __future__ import annotations

import collections
import csv
import datetime
import io
import subprocess

from core import clock, paths
from persist import store
from process import source_types

NOT_RECORDED = "not recorded"  # a failure from before the cause column existed


def history(days: int) -> list[tuple[str, list[dict[str, str]]]]:
    """[(date, sources.csv rows)] from the last state commit of each day in the window,
    oldest first. Empty when git or the history is unavailable."""
    since = (datetime.date.fromisoformat(clock.today_iso())
             - datetime.timedelta(days=days)).isoformat()
    try:
        log = subprocess.run(
            ["git", "log", f"--since={since}", "--format=%H %ad %s", "--date=short",
             "--", "data/sources.csv"],
            cwd=paths.ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    latest: dict[str, str] = {}
    for line in log.splitlines():
        sha, date, subject = (line.split(" ", 2) + ["", ""])[:3]
        if subject.startswith("state:") and date not in latest:
            latest[date] = sha  # git log is newest first
    out = []
    for date in sorted(latest):
        text = subprocess.run(["git", "show", f"{latest[date]}:data/sources.csv"],
                              cwd=paths.ROOT, capture_output=True, text=True).stdout
        out.append((date, list(csv.DictReader(io.StringIO(text)))))
    return out


def tabulate(current: list[dict[str, str]],
             snapshots: list[tuple[str, list[dict[str, str]]]]) -> dict:
    """Counts by source type and by failure kind. Pure, so it is tested without git."""
    types: dict[str, dict] = collections.defaultdict(lambda: {
        "sources": 0, "mornings": 0, "failed": 0, "gone": 0, "ever": set(),
        "now": 0, "gone_now": 0, "causes": collections.Counter()})
    by_source: dict[str, dict] = collections.defaultdict(lambda: {
        "failed": 0, "causes": collections.Counter(), "type": ""})
    kinds: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    for source in current:
        row = types[source_types.source_type(source)]
        row["sources"] += 1
        failing = int(source.get("consecutive_failures") or 0) > 0
        gone = bool((source.get("gone_since") or "").strip())
        row["now"] += failing and not gone and source.get("method") != "manual"
        row["gone_now"] += gone

    for _date, rows in snapshots:
        for source in rows:
            if (source.get("method") or "") == "manual":
                continue
            kind = source_types.source_type(source)
            row = types[kind]
            row["mornings"] += 1
            if (source.get("gone_since") or "").strip():
                row["gone"] += 1
                continue
            if int(source.get("consecutive_failures") or 0) <= 0:
                continue
            cause = (source.get("last_error_kind") or "").strip() or NOT_RECORDED
            row["failed"] += 1
            row["ever"].add(source["source_id"])
            row["causes"][cause] += 1
            kinds[cause][kind] += 1
            mine = by_source[source["source_id"]]
            mine["failed"] += 1
            mine["causes"][cause] += 1
            mine["type"] = kind

    return {"types": types, "kinds": kinds, "sources": by_source,
            "current": current, "mornings": len(snapshots)}


def _top(counter: collections.Counter, n: int = 3) -> str:
    return "; ".join(f"{k} {v}" for k, v in counter.most_common(n)) or "-"


def render(table: dict, days: int) -> str:
    out = [f"# Source reliability, last {days} days ({table['mornings']} mornings of history)",
           "", "## By source type", "",
           "| Type | Sources | Failed mornings | Ever failed | Failing now | Taken down now "
           "| Main causes |",
           "|:---|---:|---:|---:|---:|---:|:---|"]
    for kind, row in sorted(table["types"].items(), key=lambda kv: -kv[1]["sources"]):
        rate = f"{100 * row['failed'] / row['mornings']:.1f}%" if row["mornings"] else "-"
        out.append(f"| {kind} | {row['sources']} | {rate} | {len(row['ever'])} | "
                   f"{row['now']} | {row['gone_now']} | {_top(row['causes'])} |")

    out += ["", "## By cause", "", "| Cause | Failed mornings | Source types |",
            "|:---|---:|:---|"]
    for cause, counter in sorted(table["kinds"].items(), key=lambda kv: -sum(kv[1].values())):
        out.append(f"| {cause} | {sum(counter.values())} | {_top(counter)} |")

    failing = [s for s in table["current"]
               if int(s.get("consecutive_failures") or 0) > 0
               and s.get("method") != "manual"]
    out += ["", f"## Failing now ({len(failing)})", ""]
    if failing:
        out += ["| Source | Type | Streak | Cause | Last success |", "|:---|:---|---:|:---|:---|"]
        for s in sorted(failing, key=lambda s: -int(s.get("consecutive_failures") or 0)):
            state = "taken down" if (s.get("gone_since") or "").strip() else (
                s.get("last_error_kind") or NOT_RECORDED)
            out.append(f"| {s['source_id']} | {source_types.source_type(s)} | "
                       f"{s.get('consecutive_failures')} | {state} | "
                       f"{(s.get('last_success') or 'never')[:10]} |")
    else:
        out.append("None.")

    worst = sorted(table["sources"].items(), key=lambda kv: -kv[1]["failed"])[:10]
    out += ["", "## Most failed mornings", "", "| Source | Type | Failed mornings | Causes |",
            "|:---|:---|---:|:---|"]
    for source_id, row in worst:
        out.append(f"| {source_id} | {row['type']} | {row['failed']} | {_top(row['causes'])} |")
    if not worst:
        out.append("| none | | | |")
    out += ["", f"Causes are recorded from 2026-11-20; earlier failures show as "
                f"\"{NOT_RECORDED}\"."]
    return "\n".join(out) + "\n"


def run(days: int) -> int:
    snapshots = history(days)
    if not snapshots:
        print("note: no state commits found in git history; showing today's state only")
    print(render(tabulate(store.read_sources(), snapshots), days))
    return 0
