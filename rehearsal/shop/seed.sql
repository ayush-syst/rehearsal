-- Fills the shop with made-up data. The odd rows are deliberate: real databases have them.
-- `rehearsal setup --orders N` replaces :orders and runs this.

select setseed(0.42);

insert into customers (email, full_name, created_at)
select 'customer' || n || '@example.com', 'Customer ' || n,
       timestamptz '2019-01-01' + random() * interval '7 years'
from generate_series(1, 200000) n;

-- Sign-ups through the old app kept the capital letters people typed.
insert into customers (email, full_name, created_at)
select 'Customer' || n * 531 || '@example.com', 'Customer ' || n * 531, timestamptz '2019-03-01'
from generate_series(1, 37) n;

insert into products (name, price, stock)
select 'Product ' || n, round((random() * 90 + 5)::numeric, 2), 1000000
from generate_series(1, 500) n;

-- The 2019 import (the first 1.5% of orders) never recorded a currency.
insert into orders (customer_id, product_id, quantity, status, total, currency, placed_at)
select 1 + floor(random() * 200000)::bigint,
       1 + floor(random() * 500)::int,
       1 + floor(random() * 3)::int,
       (array['delivered','delivered','delivered','delivered','returned','packed'])[1 + floor(random() * 6)::int],
       round((random() * 200 + 5)::numeric, 2),
       case when n <= :orders * 0.015 then null else (array['EUR','GBP','USD'])[1 + n % 3] end,
       timestamptz '2019-01-01' + (n::float8 / :orders) * interval '7 years 11 months'
from generate_series(1, :orders) n;

-- A few hundred payments point at orders that were deleted by hand in 2020.
insert into payments (order_id, amount, provider, paid_at)
select case when n % 5000 = 0 then n + :orders * 10 else n end,
       round((random() * 200 + 5)::numeric, 2),
       (array['card','paypal','bank'])[1 + n % 3],
       timestamptz '2019-01-01' + (n::float8 / :orders) * interval '7 years 11 months'
from generate_series(1, :orders / 2) n;

create index orders_customer_idx on orders (customer_id, placed_at desc);
create index payments_order_idx on payments (order_id);

create trigger orders_log_change after update on orders
    for each row execute function log_order_change();

vacuum analyze customers, products, orders, payments;
