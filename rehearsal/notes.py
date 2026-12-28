"""Turn failed drafts and the one that passed into a note. All of it comes from the reports."""


def _short(text, limit):
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " ..."


def _kind(reason):
    """Two reasons of one kind say the same thing, so the second is left out."""
    return (reason["code"], reason.get("error", "")[:5], reason.get("table"),
            reason.get("column"), reason.get("index"))


def _difference(failed, worked):
    """Two long drafts are often the same but for one line, and that line is the lesson."""
    if len(failed) <= 300:
        return failed.strip()

    def lines_only_in(one, other):
        others = {line.strip() for line in other.splitlines()}
        return "\n".join(line for line in one.splitlines()
                         if line.strip() and line.strip() not in others)

    extra, missing = lines_only_in(failed, worked), lines_only_in(worked, failed)
    if len(extra) >= len(failed) / 2 or not (extra or missing):
        return _short(failed, 300)
    parts = [("with", extra), ("without", missing)]
    return "\n".join(f"-- As below, but {word}:\n{_short(lines, 600)}"
                     for word, lines in parts if lines)


def write_note(task, tables, failed, passed):
    lines = [f"{', '.join(tables) or 'Shop database'}: {task}"]
    seen = set()
    for report in failed:
        news = [r for r in report["verdict"]["reasons"] if _kind(r) not in seen]
        seen.update(_kind(r) for r in news)
        if news:
            lines += ["", "Did not work:", _difference(report["sql"], passed["sql"])]
            lines += [f"What happened: {_short(r['text'], 400)}" for r in news]
    lines += ["", "Worked:", _short(passed["sql"], 3000)]
    return "\n".join(lines)
