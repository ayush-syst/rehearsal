-- Corner Shop, a made-up online store.

create table customers (
    id          bigint generated always as identity primary key,
    email       text not null,
    full_name   text not null,
    created_at  timestamptz not null default now()
);

create table products (
    id     int generated always as identity primary key,
    name   text not null,
    price  numeric(10,2) not null,
    stock  int not null
);

create table orders (
    id           bigint generated always as identity primary key,
    customer_id  bigint not null,
    product_id   int not null,
    quantity     int not null default 1,
    status       text not null default 'new',
    total        numeric(10,2) not null,
    currency     char(3),
    placed_at    timestamptz not null default now()
);

create table payments (
    id        bigint generated always as identity primary key,
    order_id  int not null,
    amount    numeric(10,2) not null,
    provider  text not null,
    paid_at   timestamptz not null default now()
);

create table order_history (
    order_id    bigint not null,
    old_status  text,
    new_status  text,
    changed_at  timestamptz not null default now()
);

create function log_order_change() returns trigger language plpgsql as $$
begin
    insert into order_history (order_id, old_status, new_status)
    values (new.id, old.status, new.status);
    return new;
end $$;

create view sales_by_day as
    select date_trunc('day', placed_at) as day, currency, sum(total) as total
    from orders
    group by 1, 2;
