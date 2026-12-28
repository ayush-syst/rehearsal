# Does a note help the next agent?

`compare.py` runs the sessions, `tickets.toml` has the tickets, and `summary.py` prints the tables.
Every session is in `results.jsonl`, and the first SQL each one tried is in `first-drafts/`.

## Round 1

Claude Code worked on the "learn" tickets and left four notes. OpenCode then started on the
"follow" tickets. After 26 sessions the free model it uses reached its limit, and the rest of the
sessions ended after two seconds without doing anything. They are in `round-1/` as they were.

The part that did run showed a mistake in Rehearsal. For "customers.full_name should be called
display_name" there was a good note, about an earlier rename on `orders`. OpenCode was never shown
it before its first try. Rehearsal asked Meko about `customers`, and got what was known about
`customers`. Both of OpenCode's first tries made customer requests fail.

So a brief now asks a second question: what do we know about this kind of change, on any table?

## Round 2

Round 2 starts from nothing: Claude Code does its tickets again, and every OpenCode session runs
again, with and without the new notes. One more thing changed in between. When a long draft fails,
its note now shows the lines that differ from the draft that worked, not the first 300 characters.

Both changes were made after seeing round 1, so eight of the tickets are no longer a surprise. That
is why there are two new ones, `order-source` and `rename-amount`, written after the change to the
lookup and not used while making it.

Claude Code left three notes this time: `gift-note`, `one-account` and `rename-total`. It got
`payment-order` and `archive-status` right at once, and never finished `currency-required` with one
complete change, so those left none. The script approved all three notes.

A first try is the first SQL a session rehearsed, before it had seen any result. It counts even if
the agent called it a trial.

| Five tickets close to one that left a note | Empty memory | With notes |
|---|---:|---:|
| First tries that failed | 15 of 15 | 3 of 15 |
| The same, counting the first complete change and no trials | 13 of 15 | 2 of 15 |
| Customer requests kept waiting over 1 s, first tries | 1,372 | 0 |
| Customer requests that failed, first tries | 53 | 35 |
| Rehearsals until the change was done, average | 3.3 | 1.7 |

| Five other tickets | Empty memory | With notes |
|---|---:|---:|
| First tries that failed | 6 of 15 | 5 of 15 |
| Customer requests kept waiting over 1 s, first tries | 241 | 2 |
| Rehearsals until the change was done, average | 3.1 | 2.5 |

What we make of it:

- Adding a column and the unique email went from failing every time to passing every time.
- Renames stayed hard. All three failures with notes are renames, and all three had been shown the
  note. Two tried a plain `RENAME` first. One followed the note up to the end and then dropped the
  old column, which the shop was still reading.
- On the two tickets written for this round, 6 of 6 first tries failed without notes and 2 of 6 with
  them.
- Notes do not help where they do not apply. `delete-with-order` failed three times out of three with
  notes, and two out of three without.

The rename note told its failed draft only by the lines that draft had and the good one did not. Since
this round a note also lists the lines that were missing. We did not measure that again.

It is a small experiment: one shop, one pair of agents, ten tickets that we wrote, three times each.

Two sessions had already rehearsed something when the free model's limit cut them off, one of
`delete-with-order` with an empty memory and one of `delivery-window` with notes. Both ran again. The
first try that was lost had the same outcome as the one that counts: a fail and a pass.
