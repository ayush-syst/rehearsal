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

Round 2 starts from the same four notes and runs every session again, with and without them.
The change was made after seeing round 1, so eight of the tickets are no longer a surprise. That is
why there are two new ones, `order-source` and `rename-amount`, written after the change and not
used while making it.
