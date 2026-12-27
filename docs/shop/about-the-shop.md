# About the Corner Shop database

The shop has run on this database since January 2019. Orders from before the summer of 2019
were imported from the system we used before.

**orders** is the busy table. Customers add to it at checkout, read it on the order page and
on their account page, and an order's status changes when it is paid. Every status change is
written to **order_history** by a trigger, because support needs to see what happened.

**payments** gets one row for each payment. Finance reads it at the end of the month.

**customers** holds accounts. People could sign up through the old mobile app until 2020.

**sales_by_day** is a view. The owner's dashboard reads it every morning.

The warehouse has a report that lists packed orders. It runs all day long and holds one
transaction open for a few seconds each time.

The shop is deployed separately from the database. When a database change goes out, the shop
that is running at that moment still uses the old columns.
