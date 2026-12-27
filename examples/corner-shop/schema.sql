CREATE FUNCTION public.log_order_change() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
begin
    insert into order_history (order_id, old_status, new_status)
    values (new.id, old.status, new.status);
    return new;
end $$;
CREATE TABLE public.customers (
    id bigint NOT NULL,
    email text NOT NULL,
    full_name text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE public.customers ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.customers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.order_history (
    order_id bigint NOT NULL,
    old_status text,
    new_status text,
    changed_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.orders (
    id bigint NOT NULL,
    customer_id bigint NOT NULL,
    product_id integer NOT NULL,
    quantity integer DEFAULT 1 NOT NULL,
    status text DEFAULT 'new'::text NOT NULL,
    total numeric(10,2) NOT NULL,
    currency character(3),
    placed_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE public.orders ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.orders_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.payments (
    id bigint NOT NULL,
    order_id integer NOT NULL,
    amount numeric(10,2) NOT NULL,
    provider text NOT NULL,
    paid_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE public.payments ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.payments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.products (
    id integer NOT NULL,
    name text NOT NULL,
    price numeric(10,2) NOT NULL,
    stock integer NOT NULL
);
ALTER TABLE public.products ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.products_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE VIEW public.sales_by_day AS
 SELECT date_trunc('day'::text, placed_at) AS day,
    currency,
    sum(total) AS total
   FROM public.orders
  GROUP BY (date_trunc('day'::text, placed_at)), currency;
ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.orders
    ADD CONSTRAINT orders_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.products
    ADD CONSTRAINT products_pkey PRIMARY KEY (id);
CREATE INDEX orders_customer_idx ON public.orders USING btree (customer_id, placed_at DESC);
CREATE INDEX payments_order_idx ON public.payments USING btree (order_id);
CREATE TRIGGER orders_log_change AFTER UPDATE ON public.orders FOR EACH ROW EXECUTE FUNCTION public.log_order_change();
