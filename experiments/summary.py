"""Print what compare.py measured.

    python experiments/summary.py                 tables for the README
    python experiments/summary.py --site FOLDER   the same as a page, next to an exported one
"""

import json
import shutil
import sys
import tomllib
from collections import defaultdict
from pathlib import Path
from textwrap import shorten

HERE = Path(__file__).parent
RESULTS = HERE / "results.jsonl"
REPORTS = HERE / "first-drafts"
ARMS = ("empty", "notes")


def load():
    return [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines()]


def taught(rows):
    """Tickets the first agent got wrong and then right. Those are the ones that left a note."""
    found = defaultdict(set)
    for r in rows:
        failed = False
        for d in r["runs"]:
            if r["arm"] == "learn" and failed and d["passed"] and not d["trial"]:
                found[r["agent"]].add(r["ticket"])
            failed = failed or not d["passed"]
    return found


def until_done(row):
    """The runs up to the first one that passed with the whole change."""
    for i, d in enumerate(row["runs"], 1):
        if d["passed"] and not d["trial"]:
            return row["runs"][:i]
    return row["runs"]


def numbers(rows):
    """A first draft is the first SQL an agent rehearsed for a ticket, before it saw any result.
    It counts even when the agent called it a trial, or bad first tries could hide."""
    ran = [r for r in rows if r["runs"]]
    first = [r["runs"][0] for r in ran]
    whole = [next((d for d in r["runs"] if not d["trial"]), None) for r in ran]
    n = len(first) or 1
    return {
        "sessions": len(first),
        "no rehearsal at all": len(rows) - len(ran),
        "first try failed its rehearsal": sum(not d["passed"] for d in first),
        "the same, trials left out": sum(bool(d) and not d["passed"] for d in whole),
        "customer requests that waited over 1 s, first tries": sum(d["waited"] for d in first),
        "customer requests that failed, first tries": sum(d["failed"] for d in first),
        "longest wait, s": max((d["longest_wait"] for d in first), default=0),
        "rehearsals until done, average": round(sum(len(until_done(r)) for r in ran) / n, 2),
        "ended with a pass": sum(until_done(r)[-1]["passed"]
                                 and not until_done(r)[-1]["trial"] for r in ran),
        "tokens written, average": round(sum(r["tokens"] or 0 for r in ran) / n),
        "seconds, average": round(sum(r["seconds"] for r in ran) / n),
    }


def table(title, rows):
    columns = {arm: numbers([r for r in rows if r["arm"] == arm]) for arm in ARMS}
    print(f"\n### {title}\n\n| | Empty memory | With notes |\n|---|---:|---:|")
    for name in columns["empty"]:
        print(f"| {name.capitalize()} | {columns['empty'][name]:,} | {columns['notes'][name]:,} |")


def first_reason(row):
    return (row["runs"][0]["reasons"] or [""])[0]


def write_site(folder):
    """results.html, its numbers, and the report of every first draft."""
    texts = {t["id"]: t["text"] for t in tomllib.loads(
        (HERE / "tickets.toml").read_text(encoding="utf-8"))["follow"]}
    rows, groups = load(), []
    lessons = taught(rows)
    for group in sorted({r["group"] for r in rows if r["arm"] != "learn"}):
        teacher, follower = group.split(">")
        mine = [r for r in rows if r["group"] == group and r["runs"]]
        entry = {"teacher": teacher, "follower": follower, "notes": len(lessons[teacher]),
                 "times": max(r["time"] for r in mine), "tickets": [], "related": {}, "other": {}}
        for ticket in dict.fromkeys(r["ticket"] for r in mine):
            these = [r for r in mine if r["ticket"] == ticket]
            shown = {arm: [{**r["runs"][0], "reason": shorten(first_reason(r), 100, placeholder=" …")}
                           for r in these if r["arm"] == arm] for arm in ARMS}
            kind = "related" if these[0]["like"] in lessons[teacher] else "other"
            entry["tickets"].append({"text": texts[ticket], "kind": kind, **shown})
        for kind in ("related", "other"):
            for arm in ARMS:
                got = numbers([r for r in mine if r["arm"] == arm
                               and (r["like"] in lessons[teacher]) == (kind == "related")])
                entry[kind][arm] = {
                    "sessions": got["sessions"], "unsafe": got["first try failed its rehearsal"],
                    "waited": got["customer requests that waited over 1 s, first tries"],
                    "failed": got["customer requests that failed, first tries"],
                    "rehearsals": got["rehearsals until done, average"]}
        groups.append(entry)
    shutil.copytree(REPORTS, folder / "results", dirs_exist_ok=True)
    shutil.copy(HERE / "results.html", folder)
    (folder / "results" / "summary.json").write_text(json.dumps({"groups": groups}))
    (folder / "api" / "live").write_text(json.dumps({"recorded": True, "results": "results.html"}))


def main():
    if "--site" in sys.argv:
        return write_site(Path(sys.argv[2]))
    rows = load()
    lessons = taught(rows)
    for group in sorted({r["group"] for r in rows if r["arm"] != "learn"}):
        teacher, follower = group.split(">")
        mine = [r for r in rows if r["group"] == group]
        related = [r for r in mine if r["like"] in lessons[teacher]]
        print(f"\n## {teacher} learns, {follower} follows")
        table("Tickets close to one that left a note", related)
        table("Other tickets", [r for r in mine if r not in related])
        print("\n| Ticket | Note existed | First tries, empty memory | First tries, with notes |")
        print("|---|---|---|---|")
        for ticket in dict.fromkeys(r["ticket"] for r in mine):
            cells = []
            for arm in ARMS:
                these = [r for r in mine if r["ticket"] == ticket and r["arm"] == arm]
                cells.append(" ".join(
                    "–" if not r["runs"] else "pass" if r["runs"][0]["passed"] else "**fail**"
                    for r in these))
            like = next(r["like"] for r in mine if r["ticket"] == ticket)
            known = "yes" if like in lessons[teacher] else "no"
            print(f"| {ticket} | {known} | {cells[0]} | {cells[1]} |")


if __name__ == "__main__":
    main()
