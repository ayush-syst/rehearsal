# Corner Shop

The code of a small online shop. `orders.py` is what the shop runs. The database it talks to is
described in `docs/about-the-shop.md` and `schema.sql`.

When a ticket needs a database change:

1. Call `brief` from the rehearsal tools before you design anything. It returns what other people
   and agents have learned about these tables.
2. Write the change in `migrations/`, as the next number, for example `0002_gift_note.sql`.
3. Call `rehearse` with the exact text of that file. If it fails, change the file and try again.
4. Change `orders.py` to use it.

Do not call `release`. That happens after the merge.
