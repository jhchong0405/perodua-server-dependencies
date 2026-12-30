import json
import os

shell = globals()["env"]
asked = json.loads(os.environ["RP_CUT"])
if shell.cr.dbname != asked["database"]:
    raise SystemExit("The App uses another database.")
shell.cr.execute(
    """SELECT t.tgargs FROM pg_catalog.pg_trigger t JOIN pg_catalog.pg_proc p ON p.oid = t.tgfoid
       JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
       WHERE n.nspname = 'rp_exit' AND p.proname = 'domain_guard'"""
)
guarded = {bytes(arguments).split(b"\0")[0].decode() for (arguments,) in shell.cr.fetchall()}
if asked["owner"] == "odoo" and asked["domain"] in guarded:
    raise SystemExit("The guard is on. The owner did not change.")
owners = shell["perodua.domain.owner"]
if asked.get("drop"):
    owners = owners.with_context(perodua_drop_open_demand=True)
owners._set_owner(asked["domain"], asked["owner"], asked["address"])
shell.cr.commit()
shell.cr.execute(
    """SELECT owner, address, to_char(since, 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"')
       FROM perodua_domain_owner WHERE domain = %s""",
    (asked["domain"],),
)
print("RP-CUT " + json.dumps(dict(zip(("owner", "address", "since"), shell.cr.fetchone()))), flush=True)
