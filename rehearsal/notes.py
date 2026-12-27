"""Turn failed drafts and the one that passed into a note. All of it comes from the reports."""


def _short(text, limit):
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " ..."


def _kind(reason):
    """Two reasons of one kind say the same thing, so the second is left out."""
    return (reason["code"], reason.get("error", "")[:5], reason.get("table"),
            reason.get("column"), reason.get("index"))


def write_note(task, tables, failed, passed):
    lines = [f"{', '.join(tables) or 'Shop database'}: {task}"]
    seen = set()
    for report in failed:
        news = [r for r in report["verdict"]["reasons"] if _kind(r) not in seen]
        seen.update(_kind(r) for r in news)
        if news:
            lines += ["", "Did not work:", _short(report["sql"], 300)]
            lines += [f"What happened: {_short(r['text'], 400)}" for r in news]
    lines += ["", "Worked:", _short(passed["sql"], 2000)]
    return "\n".join(lines)
