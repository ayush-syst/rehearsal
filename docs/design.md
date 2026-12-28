# Design

## The problem

Coding agents write database changes all day. A linter can tell them the rules of
Postgres. It cannot tell them that *this* `orders` table has two million rows, that a
warehouse report holds a lock on it for six seconds, or that the 2019 import left rows
with no currency. Teams learn those things from outages, one at a time, and the next
agent starts from zero.

## The idea

1. An agent asks for a **brief** before it writes a change. The brief is what earlier
   runs on this database taught us.
2. The change is **rehearsed**: run on a full copy of the database while simulated
   customers keep shopping. We measure how long they waited and what broke.
3. A run that goes wrong and is then put right leaves a **note**. The numbers in a note
   come from the run, never from the model.
4. A person **approves** the note. From then on it is shared knowledge, and every agent
   gets it, whichever tool it lives in.
5. Only SQL that passed its rehearsal can be **released** to the real database.

## Goals

- Two different coding agents share one memory, and the second avoids a mistake that
  only the first one made.
- Every number shown to a person or an agent was measured.
- Someone who does not know databases can see what went wrong.

## Not goals

- Replacing a migration tool. Rehearsal runs plain SQL.
- Predicting production timings to the millisecond. A laptop is not production; what
  carries over is what blocks what.
- Letting an agent approve its own notes, or reach the real database.

## Ways we could have built it

| Way | For | Against |
|---|---|---|
| Static SQL linter with shared rules | Quick, no database needed | Knows Postgres, not your data. Good ones exist already |
| Database branch per change, run the tests | Real data | An idle branch never shows a lock queue, and nothing is remembered |
| **Copy, live traffic, shared notes** | Shows waiting customers, and the lesson outlives the session | Needs a machine that can hold the copy |

We chose the third.

## Parts

```
Claude Code ─┐                       ┌─ copy of the database ← simulated customers
             ├─ MCP ─ Rehearsal ─────┤
OpenCode ────┘            │          └─ the real database (only `rehearsal release`)
                          │
                        Meko: notes, knowledge, conversations, traces, run reports
                          │
                     web page: a person watches runs and approves notes
```

| Part | Job |
|---|---|
| `copies.py` | Make and drop copies of the database |
| `traffic.py` | Send customer requests at a steady rate and time each one |
| `watch.py` | Sample who is waiting for whom |
| `rehearse.py` | Put one run together and produce a report |
| `verdict.py` | Turn a report into pass or fail, with reasons |
| `notes.py` | Turn a failed run and the passing run after it into a note |
| `meko.py` | Talk to Meko |
| `service.py` | The rules: what agents may do, what a reviewer may do, what may be released |
| `server.py` | MCP tools for agents, and the web page |
| `cli.py` | Commands for people: set up, check, release, serve |

## What passes

A run fails if any of these is true:

- the SQL raised an error
- a customer request took more than one second
- a customer request failed
- data was lost that the change did not say it would drop
- a broken index was left behind

## How Meko is used

| Meko | Here |
|---|---|
| Conversations | One per change. Each draft and its result is a turn |
| Memory | Notes waiting for approval |
| Promotion | Approving a note moves it to collective memory |
| Knowledge base | The team's documents: how the shop works and what was decided |
| Artifacts | The full report of every run, found by its hash |
| Traces | The lookups before a draft, the notes the agent had been given, and its reasons |

## Checking that it works

The same tickets go to an agent twice: once with an empty memory, once with notes that
came from a *different* agent working on *different* tickets. Both arms get the same
tools and the same instructions. We compare the first draft, before any feedback:
how long customers waited, how many requests failed, and how many drafts it took to
pass. All runs are kept, including the ones that do not help our case.

## Limits we accept

- Local Meko and local Postgres are the default, so anyone can run this for free.
- The traffic is simulated. It is written to look like the shop's own queries.
- The cage is for SQL, not for a hostile program on the same computer. An agent with a shell could
  run `rehearsal release` or read Meko's token itself. Where that matters, run Rehearsal on another
  machine and give agents only the MCP address.
