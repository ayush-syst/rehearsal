from rehearsal.sql import split, units


def test_semicolons_inside_quotes_and_bodies_do_not_split():
    script = """
    -- a comment; with a semicolon
    insert into notes values ('one; two', 'it''s; fine');
    do $$ begin perform 1; perform 2; end $$;
    create function f() returns int language sql as $body$ select 1; $body$;
    select "odd;name" from t /* and; this */
    """
    assert len(split(script)) == 4


def test_a_backslash_is_only_special_in_an_e_string():
    assert len(split(r"select 'C:\'; select 2")) == 2
    assert len(split(r"select E'it\'s; one'; select 2")) == 2


def test_empty_statements_and_trailing_comments_are_dropped():
    assert split("select 1;; -- done\n") == ["select 1"]


def test_transactions_stay_together():
    got = units(split("set lock_timeout = '1s'; begin; select 1; select 2; commit; select 3"))
    assert [len(u) for u in got] == [1, 4, 1]


def test_dollar_sign_in_a_name_is_not_a_quote():
    assert len(split("select a$b from t; select c$b from t")) == 2
