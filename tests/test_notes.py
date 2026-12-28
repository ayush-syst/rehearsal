from rehearsal.notes import write_note


def run(sql, *reasons):
    return {"sql": sql, "verdict": {"reasons": list(reasons)}}


DUPLICATE = {"code": "sql_error", "text": "It stopped.", "error": "23505: not unique"}
BROKEN = {"code": "broken_index", "text": "Half built.", "index": "i", "table": "customers"}
LOST = {"code": "data_lost", "text": "37 rows disappeared from customers.", "table": "customers"}


def test_each_thing_that_went_wrong_is_told_once():
    note = write_note("One account per person", ["customers"], [
        run("first", DUPLICATE, BROKEN), run("second", LOST, BROKEN), run("third", LOST),
    ], run("works"))
    assert note.count("Half built.") == note.count("37 rows") == 1
    assert "second" in note and "third" not in note
    assert note.startswith("customers: One account per person")
    assert note.endswith("Worked:\nworks")


def test_two_different_errors_are_both_told():
    other = DUPLICATE | {"error": "0A000: a view uses it", "text": "A view uses it."}
    note = write_note("t", [], [run("a", DUPLICATE), run("b", other)], run("c"))
    assert "It stopped." in note and "A view uses it." in note


def test_a_long_draft_is_told_by_what_differs():
    same = "\n".join(f"update orders set total = total where id = {i};" for i in range(20))
    slow, quick = "set lock_timeout = '1s';", "set lock_timeout = '200ms';"
    note = write_note("t", [], [run(f"{same}\n{slow}", DUPLICATE)], run(f"{same}\n{quick}"))
    failed, worked = note.split("Worked:")
    assert slow in failed and "update orders" not in failed
    assert quick in worked

    note = write_note("t", [], [run(same, DUPLICATE)], run(f"{quick}\n{same}"))
    failed, _ = note.split("Worked:")
    assert "but without" in failed and quick in failed


def test_a_long_draft_is_also_told_by_what_it_lacked():
    same = "\n".join(f"update orders set total = total where id = {i};" for i in range(20))
    quick = "set lock_timeout = '200ms';"
    note = write_note("t", [], [run(f"-- first try\n{same}", DUPLICATE)], run(f"{quick}\n{same}"))
    failed, _ = note.split("Worked:")
    assert "-- first try" in failed and quick in failed


def test_a_long_draft_with_the_same_lines_in_another_order_is_shown():
    same = "\n".join(f"update orders set total = total where id = {i};" for i in range(20))
    quick = "set lock_timeout = '200ms';"
    note = write_note("t", [], [run(f"{same}\n{quick}", DUPLICATE)], run(f"{quick}\n{same}"))
    failed, _ = note.split("Worked:")
    assert "update orders" in failed and "As below" not in failed
