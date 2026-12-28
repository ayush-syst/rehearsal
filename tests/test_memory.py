"""The M lines in SPEC.md, against a real Meko. The runs are canned so these stay quick."""

import asyncio
import base64
import hashlib
import json

import pytest

from rehearsal.meko import Meko
from rehearsal.rehearse import sql_hash
from rehearsal.service import NotAllowed, Service
from rehearsal.verdict import judge

BAD = "alter table orders add column gift_note text;"
GOOD = "set lock_timeout = '300ms';\n" + BAD


def canned(sql, passed):
    slow = [] if passed else [[3.0, 5.18, "checkout", None]] * 246
    report = {
        "id": hashlib.sha256(sql.encode()).hexdigest()[:10],
        "sql": sql, "sql_hash": sql_hash(sql), "agent": "", "task": "",
        "started_at": "2030-01-01T00:00:00+00:00",
        "requests": [[0.1, 0.002, "look up order", None]] * 275 + slow,
        "statements": [{"sql": sql, "start": 2, "end": 2.1, "tries": 1}],
        "watch": {"change_queued": 0 if passed else 5.11, "change_blocked_customers": 0,
                  "most_customers_stuck": 0, "locks": {"orders": {"AccessExclusiveLock": 0.05}}},
        "rows": {"orders": [4_000_000, 4_000_010]}, "dropped_columns": [], "broken_indexes": [],
    }
    report["verdict"] = judge(report, 1.0)
    return report


async def fake_run(cfg, sql, **_):
    return canned(sql, "lock_timeout" in sql)


async def always_fails(cfg, sql, **_):
    return canned(sql, False)


@pytest.fixture
def service(tmp_path, meko):
    from conftest import small_config
    return Service(small_config(tmp_path), meko, run=fake_run)


async def learn(service, agent="agent-one"):
    change = (await service.brief(agent, "Let customers leave a gift note", ["orders"]))["change"]
    await service.rehearse(agent, change, BAD, "A nullable column needs no rewrite.")
    return change, await service.rehearse(agent, change, GOOD, "Give up quickly, try again.")


async def test_m1_and_m5_agents_see_only_approved_notes(service):
    await learn(service)
    task = ("agent-two", "Add a delivery window to orders", ["orders"])
    assert (await service.brief(*task))["notes"] == []

    [note] = await service.waiting()
    await service.approve(note["id"], service.reviewer_key)
    [shown] = (await service.brief(*task))["notes"]
    assert "lock_timeout" in shown["text"]
    assert shown["by"] == "agent-one"
    assert await service.waiting() == []

    await learn(service, "agent-three")
    [note] = await service.waiting()
    await service.reject(note["id"], service.reviewer_key)
    assert await service.waiting() == []
    assert len((await service.brief(*task))["notes"]) == 1


async def test_m2_a_note_carries_the_measured_numbers(service):
    _, result = await learn(service)
    [note] = await service.waiting()
    assert result["note"] == note["text"]
    for measured in ("orders", "5.11 s", "246 of 521", "5.18 s", GOOD):
        assert measured in note["text"]


async def test_m2_one_note_per_change_even_if_it_is_rehearsed_again(service):
    change, _ = await learn(service)
    await service.rehearse("agent-one", change, GOOD, "Once more.")
    assert len(await service.waiting()) == 1


async def test_m3_no_note_when_the_first_draft_passes(service):
    change = (await service.brief("agent-one", "Gift notes", ["orders"]))["change"]
    result = await service.rehearse("agent-one", change, GOOD, "")
    assert result["passed"] and result["note"] is None
    assert await service.waiting() == []


async def test_m4_approval_needs_the_key(service):
    await learn(service)
    [note] = await service.waiting()
    for key in ("", "wrong", None):
        with pytest.raises(NotAllowed):
            await service.approve(note["id"], key)
        with pytest.raises(NotAllowed):
            await service.reject(note["id"], key)
    assert len(await service.waiting()) == 1


async def test_m6_and_m7_reports_and_reasoning_are_kept(service, meko):
    change, result = await learn(service)
    stored = await meko.call(
        "artifact_get", content_hash=result["artifact"], conversation_id=change
    )
    body = base64.b64decode(stored["content_base64"])
    assert hashlib.sha256(body).hexdigest() == stored["content_hash"].removeprefix("sha256:")
    assert json.loads(body)["sql"] == GOOD

    talk = await meko.call("conversation_get", conversation_id=change, agent_id="agent-one",
                           include_messages=True)
    turns = json.dumps(talk["messages"])
    assert "A nullable column needs no rewrite." in turns
    assert "Give up quickly, try again." in turns
    assert "had been given" not in turns

    [note] = await service.waiting()
    await service.approve(note["id"], service.reviewer_key)
    change = (await service.brief("agent-two", "Add a delivery window", ["orders"]))["change"]
    await service.rehearse("agent-two", change, GOOD, "")
    talk = await meko.call("conversation_get", conversation_id=change, agent_id="agent-two",
                           include_messages=True)
    said = json.dumps(talk["messages"])
    assert "It had been given a note by agent-one (orders: Let customers leave a gift note)" in said


async def test_m8_without_meko_the_verdict_still_comes(tmp_path):
    from conftest import small_config
    service = Service(small_config(tmp_path), Meko("http://127.0.0.1:9", ""), run=fake_run)
    brief = await service.brief("agent-one", "Gift notes", ["orders"])
    assert brief["memory"] == "off" and brief["notes"] == []
    result = await service.rehearse("agent-one", brief["change"], BAD, "")
    assert not result["passed"] and result["saved"] is False


async def test_m9_documents_come_back_in_a_brief(service, meko, tmp_path):
    doc = tmp_path / "about.md"
    doc.write_text("# Parcels\n\nThe table parcels is filled by the courier every night at two.\n")
    await meko.add_document(doc)
    for _ in range(40):
        brief = await service.brief("agent-one", "Who fills the parcels table?", ["parcels"])
        if brief["documents"]:
            break
        await asyncio.sleep(0.5)
    assert "every night at two" in brief["documents"][0]
    assert brief["notes"] == []


async def test_m10_a_trial_is_never_remembered_or_merged(service):
    change = (await service.brief("agent-one", "Gift notes", ["orders"]))["change"]
    await service.rehearse("agent-one", change, BAD, "")
    tried = await service.rehearse("agent-one", change, GOOD, "Does this part work?", trial=True)
    assert tried["passed"] and tried["note"] is None
    assert "does not count" in tried["next"]
    with pytest.raises(NotAllowed, match="not been rehearsed"):
        service.check(GOOD)
    assert (await service.rehearse("agent-one", change, GOOD, ""))["note"]
    service.check(GOOD)
    service.run = always_fails
    await service.rehearse("agent-one", change, GOOD, "", trial=True)
    with pytest.raises(NotAllowed, match="did not pass"):
        service.check(GOOD)


async def test_l5_a_release_during_a_run_makes_its_pass_old(service):
    change = (await service.brief("agent-one", "Gift notes", ["orders"]))["change"]
    quick = service.run

    async def slow(cfg, sql, on_start, **rest):
        on_start({}, None, None)
        service._write("release", change="x", agent="y", sql_hash="z", released=True, error=None)
        return await quick(cfg, sql, on_start=lambda *_: None, **rest)

    service.run = slow
    assert (await service.rehearse("agent-one", change, GOOD, ""))["passed"]
    with pytest.raises(NotAllowed, match="changed since"):
        service.check(GOOD)


async def test_m12_a_change_id_that_no_brief_gave_out_is_refused(service):
    with pytest.raises(NotAllowed, match="Call `brief` first"):
        await service.rehearse("agent-one", "0003_gift_note", GOOD, "")
    assert service.journal() == []


async def test_empty_sql_is_answered(service):
    change = (await service.brief("agent-one", "Gift notes", ["orders"]))["change"]

    async def nothing(cfg, sql, **_):
        report = canned(sql, False)
        report["statements"] = [{"sql": "", "start": 0, "end": 0, "error": "no SQL"}]
        return report

    service.run = nothing
    assert not (await service.rehearse("agent-one", change, "", ""))["passed"]


async def test_m11_a_note_about_the_same_kind_of_change_elsewhere_is_found(service):
    async def teach(task, table, bad, good):
        async def run(cfg, sql, **_):
            return canned(sql, sql == good)
        service.run = run
        change = (await service.brief("agent-one", task, [table]))["change"]
        await service.rehearse("agent-one", change, bad, "")
        await service.rehearse("agent-one", change, good, "")

    rename = "alter table orders rename column total to gross_total;"
    await teach("Rename orders.total to gross_total", "orders", rename,
                "alter table orders add column gross_total numeric; -- and copy it over")
    await teach("One account per email address", "customers",
                "create unique index on customers (lower(email));",
                "create unique index concurrently on customers (lower(email));")
    for note in await service.waiting():
        await service.approve(note["id"], service.reviewer_key)

    brief = await service.brief("agent-two", "Rename customers.full_name to display_name",
                                ["customers"], "rename a column")
    assert any(rename in n["text"] for n in brief["notes"])
    assert len({n["id"] for n in brief["notes"]}) == len(brief["notes"])


async def test_a_change_from_an_older_journal_can_still_be_rehearsed(service):
    service._write("brief", change="old", agent="agent-one", task="Gift notes", tables=["orders"],
                   notes=[], trace=None)
    assert (await service.rehearse("agent-one", "old", GOOD, ""))["passed"]
