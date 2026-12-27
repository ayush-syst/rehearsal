# Decisions

**Choices are text with a check.** When a column holds one of a few values, we use `text` with a
`check` constraint. We do not use enum types, because removing a value from one is hard.

**Old rows stay as they are.** A new column is empty for orders that were placed before it
existed. We do not guess a value for them.

**Money is `numeric`.** Never a floating point type.

**One change, one file.** Each file in `migrations/` does one thing and is never edited after it
has been merged.
