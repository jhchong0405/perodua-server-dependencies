import json
import os
from time import monotonic, sleep

import psycopg2
from psycopg2 import errors, sql

FIRST = "product_template"
SEQUENCES = {"forecast": "public.perodua_forecast_id_seq", "demand": "public.perodua_demand_point_id_seq"}
TABLES = {
    "seasons": ("perodua_domain_owner", "perodua_season_event"),
    "forecast": ("perodua_domain_owner", "perodua_forecast", "perodua_rp_feed", "perodua_rp_decision"),
    "demand": ("perodua_domain_owner", "perodua_demand_point", "perodua_rp_feed"),
}
ROWS = {"seasons": "perodua_season_event", "forecast": "perodua_forecast", "demand": "perodua_demand_point"}
RUNS = "perodua_forecast_generation_run"
DEMAND = "perodua_demand_load"
SIGNALS = "orm_signaling_stable"
LOAD = "rp refresh"
GUARDS = """SELECT c.relname, t.tgname, t.tgargs FROM pg_catalog.pg_trigger t
    JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
    JOIN pg_catalog.pg_proc p ON p.oid = t.tgfoid
    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'rp_exit' AND p.proname = 'domain_guard' AND NOT t.tgisinternal
      AND c.relnamespace = 'public'::regnamespace ORDER BY 1, 2"""
FEED = """SELECT epoch, last_number, reported_at::text, waiting_count, refused_count, oldest_waiting::text,
        jsonb_array_length(coalesce(nullif(missing_numbers::jsonb, 'null'), '[]'))
    FROM public.perodua_rp_feed WHERE domain = %s"""
ACCOUNT = """SELECT u.login, u.active, p.perodua_gateway_consumer, p.perodua_gateway_source, p.perodua_gateway_kinds
    FROM public.ir_model_data d JOIN public.res_users u ON u.id = d.res_id JOIN public.res_partner p ON p.id = u.partner_id
    WHERE d.model = 'res.users' AND d.module = %s AND d.name = %s"""
ACCOUNT_NAMES = ("login", "active", "consumer", "source", "kinds")
OWNERS = """SELECT coalesce(jsonb_object_agg(domain, jsonb_build_object('owner', owner,
        'since', to_char(since, 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"'))), '{}') FROM public.perodua_domain_owner"""
MODULE = "SELECT state, latest_version FROM public.ir_module_module WHERE name = %s"
READS = ("look", "account", "module")
FEED_NAMES = ("epoch", "last_number", "reported_at", "waiting", "refused", "oldest_waiting", "missing")
TURN, PAUSE = 2, 0.5


def one(cursor, query, values=()):
    cursor.execute(query, values)
    return cursor.fetchone()


def has(cursor, table):
    return one(cursor, "SELECT to_regclass(%s) IS NOT NULL", (f"public.{table}",))[0]


def guards(cursor, domain):
    cursor.execute(GUARDS)
    return [(table, name) for table, name, given in cursor.fetchall() if bytes(given).split(b"\0")[0].decode() == domain]


def look(cursor, asked):
    domain = asked["domain"]
    found = {"missing_tables": [name for name in TABLES[domain] if not has(cursor, name)]}
    found.update(owner=None, address=None, since=None, owners={}, runs=0, demand_loads=0, feed=None, signals=None)
    if has(cursor, "perodua_domain_owner"):
        row = one(
            cursor,
            """SELECT owner, address, to_char(since, 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"')
               FROM public.perodua_domain_owner WHERE domain = %s""",
            (domain,),
        )
        found.update(zip(("owner", "address", "since"), row or (None, None, None)))
        found["owners"] = one(cursor, OWNERS)[0]
    found["guards"] = len(guards(cursor, domain))
    if has(cursor, ROWS[domain]):
        table = sql.Identifier("public", ROWS[domain])
        found["rows"], found["highest"] = one(cursor, sql.SQL("SELECT count(*), coalesce(max(id), 0) FROM {}").format(table))
    if has(cursor, SIGNALS):
        found["signals"] = one(cursor, "SELECT coalesce(max(id), 0) FROM public.orm_signaling_stable")[0]
    if domain in SEQUENCES:
        if has(cursor, ROWS[domain]):
            found["number"] = one(cursor, f"SELECT last_value FROM {SEQUENCES[domain]}")[0]
        if domain == "forecast" and has(cursor, RUNS):
            found["runs"] = one(cursor, f"SELECT count(*) FROM public.{RUNS} WHERE state IN ('queued', 'running')")[0]
        if has(cursor, DEMAND):
            query = f"SELECT count(*) FROM public.{DEMAND} WHERE state IS NULL OR state NOT IN ('done', 'failed')"
            found["demand_loads"] = one(cursor, query)[0]
        if has(cursor, "perodua_rp_feed") and (row := one(cursor, FEED, (domain,))):
            found["feed"] = dict(zip(FEED_NAMES, row))
    return found


def account(cursor, asked):
    return dict(zip(ACCOUNT_NAMES, one(cursor, ACCOUNT, asked["account"].split(".", 1)) or ()))


def module(cursor, asked):
    return dict(zip(("state", "version"), one(cursor, MODULE, (asked["module"],)) or (None, None)))


def number(cursor, asked):
    domain = asked["domain"]
    before = one(cursor, f"SELECT last_value FROM {SEQUENCES[domain]}")[0]
    highest = one(cursor, f"SELECT coalesce(max(id), 1) FROM public.{ROWS[domain]}")[0]
    wanted = max(asked["floor"], highest) + asked["gap"]
    after = one(cursor, "SELECT setval(%s, %s)", (SEQUENCES[domain], max(before, wanted)))[0]
    return {"before": before, "highest": highest, "number": after}


def end_sessions(cursor, asked):
    found = one(
        cursor,
        """SELECT count(pg_terminate_backend(pid)) FROM pg_catalog.pg_stat_activity
           WHERE datname = current_database() AND usename = current_user AND application_name = %s""",
        (LOAD,),
    )
    return {"ended": found[0]}


def take_off(conn, domain):
    with conn, conn.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = %s", (f"{TURN}s",))
        found = guards(cursor, domain)
        for table in sorted({table for table, _ in found}, key=lambda name: (name != FIRST, name)):
            cursor.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(sql.Identifier("public", table)))
        for table, name in found:
            cursor.execute(
                sql.SQL("DROP TRIGGER {} ON {}").format(sql.Identifier(name), sql.Identifier("public", table))
            )
    return len(found)


def guard_off(conn, asked):
    end = monotonic() + asked["wait"]
    while True:
        try:
            removed = take_off(conn, asked["domain"])
            break
        except (errors.DeadlockDetected, errors.LockNotAvailable):
            if monotonic() >= end:
                raise
        sleep(PAUSE)
    with conn, conn.cursor() as cursor:
        return {"removed": removed, "guards": len(guards(cursor, asked["domain"]))}


ACTIONS = {"look": look, "account": account, "module": module, "number": number, "end_sessions": end_sessions}


def main():
    asked = json.loads(os.environ["RP_CUT"])
    if os.environ["DB_NAME"] != asked["database"]:
        raise SystemExit("The App uses another database.")
    conn = psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dbname=os.environ["DB_NAME"],
        connect_timeout=30,
        application_name="rp cut",
    )
    if asked["action"] == "guard_off":
        found = guard_off(conn, asked)
    else:
        with conn, conn.cursor() as cursor:
            if asked["action"] in READS:
                cursor.execute("SET TRANSACTION READ ONLY")
            found = ACTIONS[asked["action"]](cursor, asked)
    print("RP-CUT " + json.dumps(found), flush=True)


if __name__ == "__main__":
    main()
