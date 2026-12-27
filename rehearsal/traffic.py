"""Simulated customers.

Requests start at a fixed rate whether or not earlier ones have finished. That matters:
if each customer waited for the last one, a frozen table would look like a quiet shop.
"""

import asyncio
import random
import time
from dataclasses import dataclass

import psycopg

LOOK_UP = "select id, status, total, currency, placed_at from orders where id = %s"
MY_ORDERS = (
    "select id, status, total, placed_at from orders "
    "where customer_id = %s order by placed_at desc limit 10"
)
CHECKOUT = (
    "insert into orders (customer_id, product_id, quantity, status, total, currency) "
    "values (%s, %s, 1, 'new', %s, 'EUR') returning id"
)
PAY = "insert into payments (order_id, amount, provider) values (%s, %s, 'card')"
MARK_PAID = "update orders set status = 'paid' where id = %s"
PROFILE = "select id, email, full_name from customers where id = %s"
ADDS = {CHECKOUT: "orders", PAY: "payments"}


@dataclass
class Request:
    at: float
    kind: str
    took: float | None = None
    error: str | None = None


class Customers:
    def __init__(self, dsn, rate, connections, clock, orders, customers, seed=7):
        self.dsn, self.rate, self.size, self.clock = dsn, rate, connections, clock
        self.orders, self.customers = orders, customers
        self.random = random.Random(seed)
        self.requests = []
        self.added = {"orders": 0, "payments": 0}
        self.idle = asyncio.Queue()
        self.open = []
        self.stopping = False

    async def __aenter__(self):
        self.open = await asyncio.gather(
            *(psycopg.AsyncConnection.connect(self.dsn, autocommit=True) for _ in range(self.size))
        )
        for conn in self.open:
            self.idle.put_nowait(conn)
        return self

    async def __aexit__(self, *_):
        await asyncio.gather(*(c.close() for c in self.open), return_exceptions=True)

    def _pick(self):
        r, roll = self.random, self.random.random()
        order = r.randint(1, self.orders)
        # Mostly recent orders, as in a real shop.
        if r.random() < 0.7:
            order = self.orders - r.randint(0, self.orders // 100)
        if roll < 0.40:
            return "look up order", [(LOOK_UP, (order,))]
        if roll < 0.60:
            return "my orders", [(MY_ORDERS, (r.randint(1, self.customers),))]
        if roll < 0.70:
            return "profile", [(PROFILE, (r.randint(1, self.customers),))]
        price = round(r.uniform(5, 200), 2)
        if roll < 0.88:
            args = (r.randint(1, self.customers), r.randint(1, 500), price)
            return "checkout", [(CHECKOUT, args)]
        return "pay", [(PAY, (order, price)), (MARK_PAID, (order,))]

    async def _serve(self, request, steps):
        conn = await self.idle.get()
        try:
            for sql, args in steps:
                await conn.execute(sql, args)
                if sql in ADDS:
                    self.added[ADDS[sql]] += 1
        except psycopg.Error as e:
            request.error = f"{e.sqlstate}: {str(e).splitlines()[0]}"
        finally:
            request.took = self.clock() - request.at
            self.idle.put_nowait(conn)

    async def shop(self):
        """Send requests until stop() is called, then let the ones in flight finish."""
        tasks, n = set(), 0
        started = self.clock()
        while not self.stopping:
            due = started + n / self.rate
            await asyncio.sleep(max(0, due - self.clock()))
            kind, steps = self._pick()
            request = Request(at=self.clock(), kind=kind)
            self.requests.append(request)
            task = asyncio.create_task(self._serve(request, steps))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
            n += 1
        if tasks:
            await asyncio.wait(tasks, timeout=20)

    def stop(self):
        self.stopping = True


async def warehouse_report(dsn, seconds):
    """The report that reads every packed order, the way the shop's warehouse does all day."""
    async with await psycopg.AsyncConnection.connect(dsn) as conn:
        await conn.execute("select count(*) from orders where status = 'packed'")
        await conn.execute("select pg_sleep(%s)", (seconds,))


def stopwatch():
    zero = time.perf_counter()
    return lambda: time.perf_counter() - zero
