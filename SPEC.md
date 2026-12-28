# Spec

What Rehearsal must do. Each line has a test with the same number.
Why it is built this way is in [docs/design.md](docs/design.md).

## Rehearsing a change

- **R1** Adding a column with no `lock_timeout` while the warehouse report runs fails. The
  reason says the change waited behind the report and customers waited behind the change.
- **R2** The same change with a `lock_timeout` passes. It is tried again until it gets in.
- **R3** SQL that raises an error fails, and the reason names the statement and the error.
- **R4** Renaming a column the shop uses fails because customer requests fail. It is not
  reported as lost data.
- **R5** Dropping a column fails, unless the agent said it would drop that column.
- **R6** The real database is the same before and after a rehearsal, and the copy is gone,
  also when the change fails.
- **R7** A change that never finishes is stopped at the time limit.
- **R8** A change cannot reach outside its copy. It cannot drop the real database, make
  roles, run programs, act as the shop's own role, or leave settings behind.
- **R9** A failed `create index concurrently` is reported as a broken index.
- **R11** A few deleted rows are noticed, even though customers add rows in the meantime.
- **R12** A script with no SQL in it fails.
- **R13** Nothing a change leaves in the copy can run with the admin's rights.
- **R14** No database on the server is copied while a rehearsal is being timed.
- **R10** A script that opens a transaction and never commits it fails.

## Remembering

- **M1** A brief shows approved notes that fit the task. Notes waiting for approval are not
  shown to agents.
- **M2** A failed draft followed by a passing one in the same change leaves one note. Every
  number in it comes from the two reports. A long failed draft is told by the lines that differ
  from the one that worked.
- **M3** A change that passes on the first draft leaves no note.
- **M4** Approving needs the reviewer's key. No agent tool can approve.
- **M5** A rejected note is deleted and never shown.
- **M6** Every report is stored, and its hash matches the stored bytes.
- **M7** Every draft is a turn in the change's conversation, with the agent's reasoning and the
  notes it had been given.
- **M8** If Meko is down, a rehearsal still gives its verdict and says nothing was saved.
- **M9** Documents the team uploads come back in a brief, apart from the notes.
- **M10** A run marked as a trial never becomes a note, and cannot be merged or released. It is
  not the whole change.
- **M11** A brief also finds a note about the same kind of change on a different table.
- **M12** Every rehearsal belongs to a brief. An agent that makes up a change id is told to ask for
  a brief, and nothing is run or written down.

## Releasing

- **L0** Agents have no tool that releases. It is a command for a person or a build.
- **L1** SQL that was never rehearsed is refused.
- **L2** SQL whose last rehearsal passed is applied to the real database.
- **L3** SQL that differs from the rehearsed SQL is refused.
- **L4** SQL whose last rehearsal failed is refused.
- **L5** After a release, the next rehearsal starts from the new schema.
- **L6** After a release, earlier rehearsals no longer count. They ran on the old schema.
  The same goes for a new snapshot.

## Merging

- **G1** `rehearsal check FILE` succeeds only if the SQL in every file passed its last
  rehearsal, or has been released. It is meant for a git hook or a build.

## End to end

- **E1** One agent fails, fixes its change and leaves a note. A person approves it. A second
  agent, with a different name, gets that note in its brief for a different task on the
  same table.
