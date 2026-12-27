"""Print what compare.py measured.   python experiments/summary.py"""

import json
from collections import defaultdict
from pathlib import Path

RESULTS = Path(__file__).parent / "results.jsonl"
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


def drafts(row):
    """Runs of a whole change. An agent may also try things out first, and says so."""
    return [d for d in row["runs"] if not d["trial"]]


def numbers(rows):
    """Everything here is about first drafts, before the agent saw any result for this ticket."""
    ran = [r for r in rows if drafts(r)]
    first = [drafts(r)[0] for r in ran]
    n = len(first) or 1
    return {
        "sessions": len(first),
        "no draft at all": len(rows) - len(ran),
        "first draft unsafe": sum(not d["passed"] for d in first),
        "requests that waited over 1 s": sum(d["waited"] for d in first),
        "requests that failed": sum(d["failed"] for d in first),
        "longest wait, s": max((d["longest_wait"] for d in first), default=0),
        "rehearsals, average": round(sum(len(r["runs"]) for r in ran) / n, 2),
        "ended with a pass": sum(any(d["passed"] for d in drafts(r)) for r in ran),
        "tokens written, average": round(sum(r["tokens"] or 0 for r in ran) / n),
        "seconds, average": round(sum(r["seconds"] for r in ran) / n),
    }


def table(title, rows):
    columns = {arm: numbers([r for r in rows if r["arm"] == arm]) for arm in ARMS}
    print(f"\n### {title}\n\n| | Empty memory | With notes |\n|---|---:|---:|")
    for name in columns["empty"]:
        print(f"| {name.capitalize()} | {columns['empty'][name]:,} | {columns['notes'][name]:,} |")


def main():
    rows = load()
    lessons = taught(rows)
    for group in sorted({r["group"] for r in rows if r["arm"] != "learn"}):
        teacher, follower = group.split(">")
        mine = [r for r in rows if r["group"] == group]
        related = [r for r in mine if r["like"] in lessons[teacher]]
        print(f"\n## {teacher} learns, {follower} follows")
        table("Tickets near something the first agent got wrong", related)
        table("Other tickets", [r for r in mine if r not in related])
        print("\n| Ticket | Note existed | First drafts, empty memory | First drafts, with notes |")
        print("|---|---|---|---|")
        for ticket in dict.fromkeys(r["ticket"] for r in mine):
            cells = []
            for arm in ARMS:
                these = [r for r in mine if r["ticket"] == ticket and r["arm"] == arm]
                cells.append(" ".join(
                    "–" if not drafts(r) else "pass" if drafts(r)[0]["passed"] else "**fail**"
                    for r in these))
            like = next(r["like"] for r in mine if r["ticket"] == ticket)
            known = "yes" if like in lessons[teacher] else "no"
            print(f"| {ticket} | {known} | {cells[0]} | {cells[1]} |")


if __name__ == "__main__":
    main()
