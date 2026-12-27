# Rehearsal

Linters know Postgres. Rehearsal knows your database.

A coding agent writes a database change. It looks fine, the tests are green, and in production
the shop stops for five seconds, because the change was waiting behind a report nobody told the
agent about. The person who finds out writes it down somewhere, if you are lucky. The next agent
starts from zero.

Rehearsal makes agents practise first. Each change runs on a full copy of the database while
simulated customers keep shopping. If customers have to wait, the agent sees how many and for how
long, and tries again. What it learned becomes a note in [Meko](https://github.com/yugabyte/meko).
Once a person approves the note, every other agent gets it before writing its next change,
whichever tool it runs in.

![Left: 272 requests frozen behind one ALTER TABLE. Right: the same change, done safely.](docs/two-drafts.png)

Each line in the picture is one customer request, from the moment it was sent until it was
answered. The wedge on the left is a line of customers standing behind an `ALTER TABLE`.

**[Open the recorded demo](https://ayush-syst.github.io/rehearsal/)**, nothing to install.

## How it works

1. **Brief.** The agent says what it wants to change. Rehearsal asks Meko two questions: what is
   known about those tables, and what is known about that kind of change on any table. The answers
   are approved notes and the team's own documents.
2. **Rehearse.** The SQL runs on a fresh copy while about 60 customer requests arrive each second
   and the warehouse report holds its usual lock. Twenty times a second we ask Postgres who is
   waiting for whom.
3. **Learn.** When a draft fails and a later one passes, the two reports become a note. Nothing in
   it is written by a model. The numbers and the SQL come out of the runs.
4. **Approve.** A person reads the note on the web page and approves it or throws it away. Agents
   have no tool for this.
5. **Merge and release.** `rehearsal check` lets a branch through only with SQL that passed. The
   `rehearsal release` applies only that exact SQL. It is a command for a person or a build.
   Agents have no way to reach the real database.

## What Meko does here

| Meko | What we keep there |
|---|---|
| Conversations | One for each change. Every draft is a turn, with the agent's reasoning and the outcome |
| Memory | Notes that wait for a person |
| Collective memory | Notes a person approved. This is what other agents get |
| Knowledge base | The team's documents: how the shop works and what was decided |
| Artifacts | The full report of every run, stored under its hash |
| Decision traces | What was looked up, and what came back, before each draft |

Agents reach Meko through Rehearsal and not directly. Each one has its own `agent_id`, so you can
see who learned what, but no agent can promote its own memory.

RESULTS_GO_HERE

## Try it

You need Linux, macOS or WSL, Postgres 16 or newer, [uv](https://docs.astral.sh/uv/) and
[Meko](https://github.com/yugabyte/meko), which runs on your own machine for free. The demo shop
takes about 1 GB of disk.

```sh
git clone https://github.com/ayush-syst/rehearsal && cd rehearsal
uv sync

meko start                                      # memory, on port 7777
export REHEARSAL_PG_PORT=5432 REHEARSAL_PG_ADMIN=postgres

uv run rehearsal setup                          # builds the shop: 2 million orders
uv run rehearsal learn examples/corner-shop/docs/*.md
uv run rehearsal serve                          # prints the address for agents, and yours
```

The admin role has to be a superuser that can connect without a password from this machine, or
with one from `~/.pgpass`. Use a Postgres you can play with, not the one your company runs on.

Then connect two agents. The sample project has the settings for both:

```sh
cd examples/corner-shop
claude          # Claude Code reads .mcp.json
opencode        # OpenCode reads opencode.json, and has free models
```

Give the first one a ticket, such as *"Customers want to leave a gift note with an order"*, and
open the review link the server printed. Approve the note it leaves. Give the second one a
different ticket on the same table, and look at its first draft.

### Settings

| Variable | Default | |
|---|---|---|
| `REHEARSAL_PG_HOST`, `REHEARSAL_PG_PORT` | `127.0.0.1`, `5544` | Where Postgres is |
| `REHEARSAL_PG_ADMIN` | `rehearsal` | Superuser that makes the copies |
| `REHEARSAL_PG_ROLE` | `shop_app` | Role that owns the shop's tables |
| `REHEARSAL_DATA` | `data` | Reports and the journal |
| `MEKO_URL`, `MEKO_TOKEN` | the Meko on this machine | Set both to use Meko Cloud |
| `MEKO_DATAPACK` | `rehearsal` | Where the memory lives |

## Tests

```sh
uv run pytest
```

[SPEC.md](SPEC.md) lists what Rehearsal must do, and every line has a test. They run against a
real Postgres and a real Meko, and take about a minute.

## Limits

- It is built for the demo shop. To use it on your own database you would write your own
  `traffic.py`: the queries your customers send, and the slow ones that run beside them.
- A laptop is not production. What a rehearsal shows well is who blocks whom. It says less about
  exact timings on your hardware.
- The copy is a full copy, so it needs the disk space, and time that grows with the database.
- The server is for one machine. It listens on localhost only, and an agent that can read your
  terminal could read the review link.

More on why it is built this way: [docs/design.md](docs/design.md).

## License

Apache 2.0
