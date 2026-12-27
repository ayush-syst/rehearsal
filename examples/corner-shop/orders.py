"""What the shop does with orders."""


def place_order(conn, customer_id, product_id, total, currency="EUR"):
    row = conn.execute(
        "insert into orders (customer_id, product_id, total, currency) "
        "values (%s, %s, %s, %s) returning id",
        (customer_id, product_id, total, currency),
    ).fetchone()
    return row[0]


def order_page(conn, order_id):
    return conn.execute(
        "select id, status, total, currency, placed_at from orders where id = %s", (order_id,)
    ).fetchone()


def pay(conn, order_id, amount, provider):
    with conn.transaction():
        conn.execute(
            "insert into payments (order_id, amount, provider) values (%s, %s, %s)",
            (order_id, amount, provider),
        )
        conn.execute("update orders set status = 'paid' where id = %s", (order_id,))
