"""Turn failed drafts and the one that passed into a note. All of it comes from the reports."""


def _short(text, limit=600):
    return text if len(text) <= limit else text[:limit].rstrip() + " ..."


def write_note(task, tables, failed, passed):
    lines = [f"{', '.join(tables) or 'Shop database'}: {task}"]
    seen = set()
    for report in failed:
        reasons = report["verdict"]["reasons"]
        codes = tuple(r["code"] for r in reasons)
        if codes in seen:
            continue
        seen.add(codes)
        lines += ["", "Did not work:", _short(report["sql"])]
        lines += [f"What happened: {_short(r['text'], 400)}" for r in reasons]
    lines += ["", "Worked:", _short(passed["sql"], 1200)]
    return "\n".join(lines)
