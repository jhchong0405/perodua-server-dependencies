import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = SCRIPTS / "rp-service.sh"
SOURCE = SCRIPTS / "rp-service"
PROJECT = "perodua-rp"
SECOND = "perodua-rp-uat"
LOADS = "perodua-rp-loads"
LABEL = f"label=com.docker.compose.project={PROJECT}"
COMMIT = "a1" * 20
REGISTRY = "registry.example/rp-service"
PINS = {
    "RP_SERVICE_IMAGE": f"{REGISTRY}:a1a1@sha256:{'1' * 64}",
    "RP_REFRESH_IMAGE": f"{REGISTRY}:a1a1-refresh@sha256:{'2' * 64}",
    "RP_DB_IMAGE": f"{REGISTRY}:a1a1-db@sha256:{'3' * 64}",
}
WEB_IMAGE = f"registry.example/web:v1@sha256:{'4' * 64}"
PASSWORD = "made-up-source-password"
ISSUER = "https://stgiss.perodua.com.my/dev/uiux/api/oidc"
UP = ["up", "--detach", "--no-build", "--force-recreate", "--remove-orphans"]
RUN = ["run", "--detach", "--no-deps", "-T"]
IN_CONTAINER = Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()
ROLL_LOCKS = [Path("/root/grey-oracle.lock"), Path("/root/uat.lock")]
SYSTEMD = Path("/run/systemd/system")
NEW_FILES = [
    SCRIPT, SCRIPTS / "rp-image.sh", SCRIPTS / "rp-service.env.example", SOURCE / "service.yml", SOURCE / "launch.py",
    SOURCE / "checks.py", SOURCE / "beside.yml", SOURCE / "beside.conf.template", SOURCE / "release.env",
    SCRIPTS / "nginx-snippets" / "perodua-dev-close.conf",
]
GB = 1024 * 1024
UAT_ISSUER = ISSUER.replace("/dev/", "/uat/")
JWK = {"kty": "RSA", "kid": "one", "use": "sig", "alg": "RS256", "n": "u" * 342, "e": "AQAB"}
ARCHIVE = "ab" * 32
RESTORE_DSN = "RP_ADMIN_DSN=host=db dbname=rp_restore user=rp_owner passfile=/run/rp/pgpass"
SETTINGS = [
    "RP_HOST", "RP_PREFIX", "RP_PORT", "RP_ISSUER", "RP_HUB_BASE", "RP_APP_DIR", "RP_SOURCE_DATABASE", "RP_COMPANY",
    "RP_DB_MEMORY", "RP_API_MEMORY", "RP_WEB_MEMORY", "RP_MIGRATE_MEMORY", "RP_REFRESH_MEMORY", "RP_REFRESH_TIME",
    "RP_REFRESH_LIMIT", "RP_FREE_DISK",
]
COMPOSE_VALUES = [
    "RP_SERVICE_IMAGE", "RP_REFRESH_IMAGE", "RP_DB_IMAGE", "RP_WEB_IMAGE", "RP_PREFIX", "RP_SOURCE_DATABASE", "RP_DB_MEMORY",
    "RP_API_MEMORY", "RP_WEB_MEMORY", "RP_MIGRATE_MEMORY", "RP_REFRESH_MEMORY", "RP_WEB_ORIGIN", "RP_WEB_PORT", "RP_HUB_ISSUER",
    "RP_HUB_CLIENT", "RP_HUB_SUBJECTS", "RP_HUB_KEYS_DIR", "RP_SOURCE_HOST", "RP_SOURCE_PORT", "RP_SOURCE_USER", "RP_SOURCE_PASSWORD_FILE",
]
UNITS = {
    "perodua-rp-refresh.service": """[Unit]
Description=Load the data of the RP service from the App
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash {dir}/rp-service.sh refresh --timer --dir {dir}
SuccessExitStatus=3
""",
    "perodua-rp-refresh.timer": """[Unit]
Description=Load the data of the RP service each night

[Timer]
OnCalendar=*-*-* 02:30:00 Asia/Kuala_Lumpur
OnCalendar=*-*-* 04:30:00 Asia/Kuala_Lumpur
Persistent=true
AccuracySec=1min

[Install]
WantedBy=timers.target
""",
    "perodua-rp-keys.service": """[Unit]
Description=Read the public keys of the sign-in hub for the RP service
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash {dir}/rp-service.sh keys --dir {dir}
""",
    "perodua-rp-keys.timer": """[Unit]
Description=Read the public keys of the sign-in hub each 5 minutes

[Timer]
OnCalendar=*:0/5
AccuracySec=10s

[Install]
WantedBy=timers.target
""",
}


def client(name, origin):
    return {"name": name, "redirect_uri": f"{origin}/signin-oidc", "post_logout_redirect_uri": f"{origin}/signout-callback-oidc",
            "backchannel_logout_uri": f"{origin}/backchannel-logout"}


CLIENTS = {"tms": client("TMS", "https://stgisstms.perodua.com.my"), "wom": client("WOM", "https://stgisswom.perodua.com.my"),
           "wom-dev": client("WOM (dev)", "https://wom-dev.example.com:8443")}
FAKE_DOCKER = r'''#!/usr/bin/env python3
import fcntl, json, os, sys, time
args = sys.argv[1:]
path = os.environ["FAKE_STATE"]
state = json.load(open(path))
entry = {"args": args, "lock": "free"}
with open(os.environ["FAKE_LOCK"], "a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        entry["lock"] = "held"
with open(os.environ["FAKE_LOCK"].replace(".lock", "-keys.lock"), "a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        entry["keys_lock"] = "free"
    except BlockingIOError:
        entry["keys_lock"] = "held"
with open(os.environ["FAKE_LOADS"], "a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        entry["loads"] = "free"
    except BlockingIOError:
        entry["loads"] = "held"
MARK = '{"schema": "rp.refresh-database/1", "live": "rp", "kind": "viewer", "run": "%s"}'
CREATE = "CREATE DATABASE rp_restore TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'en_US.utf8';\n"
KEYS = {"perodua-rp": "running", "perodua-rp-uat": "running of the second"}
IDS = {"perodua-rp": ["db1", "api1", "web1"], "perodua-rp-uat": ["db2", "api2", "web2"]}


def databases():
    return state["databases"].setdefault(args[2], {"rp": {"mark": "", "rows": {}, "archives": []}})


def load(folder):
    databases()["rp"] = {"mark": MARK % state["runs"], "rows": state["source"], "archives": [state["archive"]] if state["archive"] else []}
    if state["archive"]:
        with open(f"{folder}/archives/{state['archive']}.sqlite", "w") as file:
            file.write("the archive")


def swap(found):
    if "rp_previous" in found:
        found["rp_retired"] = found.pop("rp_previous")
    found["rp_previous"] = found.pop("rp")
    found["rp"] = found.pop("rp_restore")
    found["rp_previous"]["mark"] = found["rp_previous"]["mark"] or found["rp"]["mark"]


def query(name, text):
    found = databases()
    if state["psql"]:
        return "", state["psql"]
    out = ""
    if "LC_COLLATE %L" in text:
        out = CREATE + "COMMENT ON DATABASE rp_restore IS '" + found["rp"]["mark"] + "';\n"
    elif text.startswith("SELECT shobj_description"):
        out = found["rp"]["mark"] + "\n"
    elif text.startswith("CREATE DATABASE rp_restore"):
        found["rp_restore"] = {"mark": text.split(" IS '")[1].split("'")[0], "rows": {}, "archives": []}
    elif text.startswith("SELECT datname"):
        time.sleep(state["slow_list"])
        out = "".join(key + "\n" for key in found)
    elif text.startswith("SELECT rolname"):
        out = "".join(role + "\n" for role in state["roles"])
    elif "FROM rp.archive" in text:
        out = "".join(key + "\n" for key in found[name]["archives"])
    elif "count(*) FROM %I.%I" in text:
        out = "".join(f"{table} {count}\n" for table, count in found[name]["rows"].items())
    elif "RENAME TO rp_previous" in text and state["swap_errors"]:
        state["swap_errors"] -= 1
        sys.stderr.write('ERROR:  database "rp" is being accessed by other users\n')
        return "", 3
    elif "RENAME TO rp_previous" in text:
        swap(found)
        if state["swap_hangs"]:
            state["swap_hangs"] = False
            json.dump(state, open(path, "w"))
            time.sleep(50)
    elif text.startswith("DROP DATABASE rp_retired"):
        found.pop("rp_retired")
    for line in text.splitlines():
        if line.startswith("CREATE ROLE "):
            state["roles"].append(line.split()[2].rstrip(";"))
        elif line.startswith("DROP ROLE "):
            state["roles"].remove(line.split()[-1].rstrip(";"))
    if "DROP DATABASE rp_restore" in text:
        found.pop("rp_restore", None)
    return out, 0


def inside(command):
    name = command[command.index("--dbname") + 1] if "--dbname" in command else ""
    if command[0] == "pg_dump":
        return "PGDMP" + json.dumps(databases()[name]), state["pg_dump"]
    if command[0] == "pg_dumpall":
        return "".join(f"CREATE ROLE {role};\nALTER ROLE {role} WITH NOSUPERUSER;\n" for role in state["saved_roles"]), 0
    text = sys.stdin.read()
    if command[0] == "psql":
        entry["sql"] = text
        return query(name, text)
    saved = json.loads(text.removeprefix("PGDMP"))
    if "--data-only" in command:
        return "".join(f"COPY {table} (id) FROM stdin;\n" + "1\n" * count + "\\.\n\n" for table, count in saved["rows"].items()), 0
    if state["lost_row"]:
        saved["rows"][state["lost_row"]] -= 1
    databases()[name].update(rows=saved["rows"], archives=saved["archives"])
    return "", state["pg_restore"]


def save_report():
    if state["report_state"] != "none" and "--dry-run" not in state["asked"]:
        final = state["report_state"] or {"0": "swapped", "4": "running", "137": "running"}.get(str(state["result"]), "failed")
        value = "running" if state["result"] in ("runs", "stopped") else final
        with open(state["reports"] + "/last.json", "w") as file:
            json.dump({"state": value, "steps": [{"state": "done"}], "run": state["runs"]}, file, indent=1)


if (args[0] in ("inspect", "stop", "ps", "rm", "info") or args[:2] == ["logs", "--tail"]) and (
        state["silent"] == "always" or state["silent"] == "after_run" and state["once"]):
    time.sleep(3)
out, status = "", 0
PROJECT = "label=com.docker.compose.project="
if args == ["compose", "version"]:
    out = "Docker Compose version v5.5.1\n"
elif args == ["info", "--format", "{{.DockerRootDir}}"]:
    out = "/var/lib/docker\n"
elif args[:1] == ["compose"]:
    action = args[11:]
    entry["action"] = action
    entry["values"] = open(args[6]).read()
    if action == ["--profile", "refresh", "config", "--quiet"]:
        status = state["config"]
    elif action[:1] == ["up"]:
        status = state["up"].pop(0) if state["up"] else 0
        if status == "waits":
            json.dump(state, open(path, "w"))
            time.sleep(50)
        if status == 0:
            state[KEYS[args[2]]] = IDS[args[2]]
    elif action[:4] == ["run", "--detach", "--no-deps", "-T"]:
        out, state["once"] = "run1\n", ["run1"]
        state["result"] = state["refresh"] if action[4] == "refresh" else state["access"]
        if action[4] == "refresh":
            state.update(asked=action, runs=state["runs"] + 1, reports=args[4] + "/reports")
            save_report()
            if state["refresh"] == 0 and "--dry-run" not in action:
                load(args[4])
        if state["starts_late"]:
            json.dump(state, open(path, "w"))
            time.sleep(20)
        if state["during_refresh"]:
            entry["last_refresh"] = open(state["during_refresh"]).read()
    elif action[:3] == ["exec", "-T", "db"]:
        out, status = inside(action[3:])
    elif action[:1] == ["logs"]:
        out = "the log of the stack\n"
    elif action[:1] == ["ps"]:
        out = "NAME STATUS\n"
    else:
        sys.exit(f"fake docker: {args}")
elif args[:2] == ["ps", "--quiet"] and any(a.startswith("label=com.docker.compose.project.working_dir=") for a in args):
    out = "".join(name + "\n" for name in state["app"])
elif args[:3] == ["ps", "--all", "--format"]:
    out = "".join(name + "\n" for name in state["owners"])
elif args[:3] == ["ps", "--all", "--quiet"] and "label=com.docker.compose.oneoff=True" in args:
    out = "".join(name + "\n" for name in state["once"])
elif args[:1] == ["ps"] and args[-1].startswith(PROJECT):
    running = state[KEYS[args[-1].removeprefix(PROJECT)]]
    out = "".join(name + "\n" for name in running if "label=com.docker.compose.service=db" not in args or name.startswith("db"))
elif args[:3] == ["inspect", "--format", "{{.Config.Image}}"]:
    out = state["web_image"] + "\n"
elif args[:3] == ["image", "inspect", "--format"]:
    out = state["revision"] + "\n"
elif args[:2] == ["image", "inspect"]:
    status = 0 if args[2] in state["images"] else 1
elif args[:1] == ["pull"]:
    if state["pull_error"]:
        sys.stderr.write(state["pull_error"] + "\n")
        status = 1
    else:
        state["images"].append(args[-1])
elif args == ["logs", "--follow", "run1"]:
    out = "copy done tables=48\n"
    if state["result"] == "stopped":
        parent = os.getppid()
        if open(f"/proc/{parent}/comm").read().strip() == "timeout":
            parent = int(open(f"/proc/{parent}/stat").read().rsplit(")", 1)[1].split()[1])
        os.kill(parent, 15)
        sys.exit(143)
    if state["result"] == "runs" and not state["log_ends"] or state["log_hangs"]:
        time.sleep(20)
        state["result"] = 0
elif args == ["logs", "--tail", "1", "run1"]:
    out = "2026-12-22T02:31:07+08:00 export done 41.2s rows=5\n"
elif args == ["inspect", "--format", "{{.State.Running}} {{.State.ExitCode}}", "run1"]:
    out = "true 0\n" if state["result"] == "runs" else f"false {state['result']}\n"
elif args == ["wait", "run1"]:
    if state["result"] == "runs":
        time.sleep(20)
        state["result"] = 0
    out = f"{state['result']}\n"
elif args[:1] in (["stop"], ["rm"]) and state["once"] and args[-1] == state["once"][-1]:
    if not state["stays"]:
        state["once"] = [] if args[:1] == ["rm"] else state["once"]
        if state["result"] == "runs":
            state["result"] = state["after_stop"]
            save_report()
elif args[:1] in (["stop"], ["rm"]):
    for key in KEYS.values():
        state[key] = [name for name in state[key] if name not in args]
elif args[:2] == ["network", "ls"]:
    out = "n1\nn2\n"
elif args[:2] == ["volume", "ls"]:
    out = "v1\nv2\nv3\n"
elif args[:2] == ["volume", "rm"]:
    state["databases"] = {}
elif args[:2] in (["network", "rm"], ["image", "rm"]):
    pass
else:
    sys.exit(f"fake docker: {args}")
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(entry) + "\n")
json.dump(state, open(path, "w"))
sys.stdout.write(out)
sys.exit(status)
'''
FAKE_CURL = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
state = json.load(open(os.environ["FAKE_STATE"]))
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"curl": args}) + "\n")
if args[-1].endswith("/oidc/jwks"):
    if state["jwks"] is None:
        sys.exit("curl: (22) The requested URL returned error: 404")
    open(args[args.index("--output") + 1], "w").write(state["jwks"])
elif args[-1].endswith("/session/me"):
    print(state["answer"] if state["running"] or state["running of the second"] else "000", end="")
else:
    sys.exit(f"fake curl: {args}")
'''
FAKE_SS = r'''#!/usr/bin/env python3
import json, os
if json.load(open(os.environ["FAKE_STATE"]))["port_used"]:
    print("LISTEN 0 4096 127.0.0.1:18762 0.0.0.0:*")
'''
FAKE_DF = r'''#!/usr/bin/env python3
import json, os, sys
state = json.load(open(os.environ["FAKE_STATE"]))
assert sys.argv[1:3] == ["-Pk", "--"], sys.argv
print("Filesystem 1024-blocks Used Available Capacity Mounted on")
for path in sys.argv[3:]:
    print("/dev/vda1 103000000 1", state["free"].get(path, state["free"]["/"]), "1% /")
'''
FAKE_SYSTEMCTL = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"systemctl": sys.argv[1:]}) + "\n")
if sys.argv[1] == "is-active":
    print("active")
elif sys.argv[1] == "show":
    print("Wed 2026-12-23 02:30:00 +08")
'''


def load_checks():
    spec = importlib.util.spec_from_file_location("rp_checks", SOURCE / "checks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lock_path(name):
    return Path("/run/lock" if os.path.isdir("/run/lock") else "/run") / f"{name}.lock"


class Files(unittest.TestCase):
    def test_no_new_file_has_a_comment(self):
        for path in NEW_FILES:
            with self.subTest(file=path.name):
                lines = path.read_text().splitlines()
                if lines and lines[0].startswith("#!"):
                    lines = lines[1:]
                self.assertEqual([line for line in lines if line.lstrip().startswith("#")], [])

    def test_the_example_has_the_default_of_each_setting(self):
        text = SCRIPT.read_text()
        for line in (SCRIPTS / "rp-service.env.example").read_text().splitlines():
            self.assertRegex(text, rf"(?m)(^| ){re.escape(line)}( |$)")

    def test_the_files_of_the_application_have_their_hashes(self):
        listed = dict(reversed(line.split("  ")) for line in (SOURCE / "files.sha256").read_text().splitlines())
        self.assertEqual(set(listed), {"beside.yml", "beside.conf.template", "bootstrap.sql"})
        for name, digest in listed.items():
            self.assertEqual(hashlib.sha256((SOURCE / name).read_bytes()).hexdigest(), digest)

    def test_only_the_web_container_has_a_port_and_only_refresh_has_a_way_out(self):
        text = (SOURCE / "service.yml").read_text()
        self.assertNotIn("ports:", text)
        self.assertEqual((SOURCE / "beside.yml").read_text().count("ports:"), 1)
        self.assertIn('  edge:\n    driver_opts:\n      com.docker.network.bridge.enable_ip_masquerade: "false"\n', text)
        self.assertEqual(text.count("source]"), 1)

    def test_the_kernel_stops_this_service_before_the_app(self):
        text = (SOURCE / "service.yml").read_text()
        blocks = dict(re.findall(r"(?m)^  (db|migrate|api|web|refresh):\n((?:    .*\n)+)", text.split("\nnetworks:\n")[0]))
        self.assertEqual({name for name, block in blocks.items() if "    oom_score_adj: 1000\n" in block}, {"db", "migrate", "api", "web", "refresh"})
        for limit in ("cpus", "pids_limit"):
            self.assertEqual({name for name, block in blocks.items() if f"    {limit}: " in block}, {"db", "refresh"})


class Launch(unittest.TestCase):
    def test_the_password_goes_into_the_process_and_not_into_the_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for package in ("psycopg", "rp"):
                (root / package).mkdir()
                (root / package / "__init__.py").write_text("")
            (root / "psycopg" / "conninfo.py").write_text("import json\n\n\ndef make_conninfo(**values):\n    return json.dumps(values)\n")
            (root / "rp" / "refresh.py").write_text(
                "import json, os, sys\nprint(json.dumps([sys.argv[1:], json.loads(os.environ['RP_SOURCE_DSN'])]))\n")
            (root / "password").write_text("it's a \\ password\n")
            env = dict(os.environ, PYTHONPATH=folder, SOURCE_HOST="192.0.2.1", SOURCE_PORT="5432", SOURCE_USER="odoo",
                       SOURCE_DATABASE="demo", SOURCE_PASSWORD_FILE=str(root / "password"))
            result = subprocess.run([sys.executable, str(SOURCE / "launch.py"), "--scope", "demo"], env=env, cwd=folder,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), [["--scope", "demo"], {
                "host": "192.0.2.1", "port": "5432", "user": "odoo", "dbname": "demo", "password": "it's a \\ password"}])


class Checks(unittest.TestCase):
    def setUp(self):
        self.checks = load_checks()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "file"

    def refused(self, function, *arguments):
        with self.assertRaises((ValueError, KeyError, TypeError, AttributeError)) as caught:
            function(*arguments)
        return str(caught.exception)

    def entry(self, value):
        return self.checks.hub_entry("stgiss.perodua.com.my", "/rp", value if isinstance(value, str) else json.dumps(value))

    def test_the_new_client_joins_the_present_ones(self):
        found = json.loads(self.entry(CLIENTS))
        home = "https://stgiss.perodua.com.my/rp"
        self.assertEqual(list(found), ["tms", "wom", "wom-dev", "rp"])
        self.assertEqual({name: found[name] for name in CLIENTS}, CLIENTS)
        self.assertEqual(found["rp"], {
            "name": "RP", "redirect_uri": f"{home}/uiux/api/handover/callback", "post_logout_redirect_uri": f"{home}/app/",
            "backchannel_logout_uri": f"{home}/uiux/api/handover/backchannel-logout"})
        self.assertEqual(json.loads(self.entry(found)), found)
        self.assertEqual(list(json.loads(self.entry("{}"))), ["rp"])

    def test_an_input_that_would_lose_or_change_a_client_is_refused(self):
        self.assertIn("The input is empty", self.refused(self.entry, ""))
        self.assertIn("The input is empty", self.refused(self.entry, " \n"))
        twice = '{"wom": %s, "wom": %s}' % (json.dumps(CLIENTS["wom"]), json.dumps(CLIENTS["tms"]))
        self.assertIn("wom is in the JSON text two times", self.refused(self.entry, twice))
        other = dict(CLIENTS, rp=client("RP", "https://other.example.com"))
        self.assertIn("would be lost or changed: rp", self.refused(self.entry, other))
        for text in ("False", "[]", '"wom"', "{", "null"):
            self.refused(self.entry, text)

    def test_a_lost_client_stops_the_command(self):
        def lose(before, entry):
            kept = {name: value for name, value in before.items() if name != "wom-dev"}
            return {**kept, "rp": entry}

        with mock.patch.object(self.checks, "merge", lose):
            self.assertIn("would be lost or changed: wom-dev", self.refused(self.entry, CLIENTS))

    def test_a_client_that_the_hub_refuses_is_refused(self):
        cases = {"redirect_uri": "http://wom.example.com/signin", "post_logout_redirect_uri": None,
                 "backchannel_logout_uri": "https://user@wom.example.com/x", "name": "a" * 41}
        for key, value in cases.items():
            with self.subTest(key=key):
                self.assertIn("The hub then accepts no client", self.refused(self.entry, dict(CLIENTS, wom=dict(CLIENTS["wom"], **{key: value}))))
        self.assertIn("The client id", self.refused(self.entry, {"WOM": CLIENTS["wom"]}))
        self.assertIn("is not a JSON object", self.refused(self.entry, {"wom": "x"}))
        without = {key: value for key, value in CLIENTS["wom"].items() if key != "backchannel_logout_uri"}
        self.assertEqual(json.loads(self.entry({"wom": without}))["wom"], without)

    def test_the_key_file(self):
        def keys(*items):
            self.file.write_text(json.dumps({"keys": list(items)}))
            return self.checks.keys(self.file)

        self.assertEqual(keys(JWK, dict(JWK, kid="two")), 2)
        self.assertEqual(keys(JWK, {"kty": "EC", "kid": "three"}), 1)
        self.assertIn("holds a private key", self.refused(keys, JWK, dict(JWK, d="x")))
        self.assertIn("no RSA key", self.refused(keys))
        self.assertIn("no RSA key", self.refused(keys, dict(JWK, n="u" * 100)))
        self.file.write_text("<html></html>")
        self.refused(self.checks.keys, self.file)
        self.file.write_text(" " * (64 * 1024 + 1))
        self.assertIn("larger than a key file", self.refused(self.checks.keys, self.file))

    def test_the_user_list(self):
        self.file.write_text("7, 12\n7 100\r\n")
        self.assertEqual(self.checks.subjects(self.file), "7,12,100")
        self.file.write_text("7\nuser@example.com\n0\n")
        message = self.refused(self.checks.subjects, self.file)
        self.assertIn("2 entries of the file are not numbers", message)
        self.assertNotIn("example.com", message)
        self.file.write_text("\n")
        self.assertIn("has no number", self.refused(self.checks.subjects, self.file))

    def test_the_rows_of_a_dump(self):
        rows = lambda text: self.checks.rows(io.BytesIO(text))
        dump = (b"SET row_security = off;\nCOPY rp.part (id, name) FROM stdin;\n1\ta\\nb\n2\tCOPY rp.x (a) FROM stdin;\n3\t\\\\.\n\\.\n\n"
                b'COPY rp."Odd Name" (id) FROM stdin;\n\xff\n\\.\nCOPY rp.empty (id) FROM stdin;\n\\.\nCOPY rp.none  FROM stdin;\n\\.\n')
        self.assertEqual(rows(dump), 'rp."Odd Name" 1\nrp.empty 0\nrp.none 0\nrp.part 3')
        self.assertIn("ends inside the table rp.part", self.refused(rows, b"COPY rp.part (id) FROM stdin;\n1\n"))
        self.assertIn("has no table", self.refused(rows, b"SET row_security = off;\n"))

    def test_the_roles_that_the_server_does_not_have(self):
        lines = ["CREATE ROLE rp_app;", "ALTER ROLE rp_app WITH NOSUPERUSER LOGIN;", "ALTER ROLE rp_app SET jit TO 'off';",
                 "CREATE ROLE rp_owner;", "ALTER ROLE rp_owner WITH SUPERUSER;", "GRANT rp_app TO rp_owner GRANTED BY rp_owner;"]
        self.file.write_text("\\restrict key\nSET client_encoding = 'UTF8';\n\n" + "\n".join(lines) + "\n\\unrestrict key\n")
        self.assertEqual(self.checks.roles(self.file, ["rp_owner", "rp_app"]), "")
        self.assertEqual(self.checks.roles(self.file, ["rp_owner"]).splitlines(), [lines[0], lines[1], lines[2], lines[5]])
        self.file.write_text("CREATE ROLE rp_app;\nALTER ROLE rp_app WITH LOGIN PASSWORD 'x';\n")
        self.assertIn("holds a password", self.refused(self.checks.roles, self.file, []))


@unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0 and Path("/proc/self/fd").is_dir(), "needs root on Linux (the test image)")
class ServiceCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.dir, self.units, self.app = self.tmp / "opt" / "rp", self.tmp / "units", self.tmp / "app"
        (self.app / "secrets").mkdir(parents=True)
        (self.app / "secrets").chmod(0o700)
        (self.app / "secrets" / "db_password").write_text(PASSWORD)
        (self.app / "secrets" / "db_password").chmod(0o444)
        (self.app / "compose.yml").write_text(
            'services:\n  odoo:\n    environment:\n      DB_HOST: "192.0.2.12"\n      DB_PORT: "5432"\n      DB_USER: "odoo"\n'
            '      DB_PASSWORD_FILE: /run/secrets/db_password\n      DB_NAME: "demo"\n')
        self.config = self.tmp / "settings"
        self.config.write_text(f"RP_APP_DIR={self.app}\nRP_SOURCE_DATABASE=demo\n")
        self.release = self.tmp / "release.env"
        self.write_release()
        self.log, self.state = self.tmp / "log", self.tmp / "state.json"
        self.state.write_text(json.dumps({
            "config": 0, "up": [], "refresh": 0, "access": 0, "running": [], "owners": [], "app": ["appweb1"], "web_image": WEB_IMAGE,
            "images": [WEB_IMAGE], "revision": COMMIT, "pull_error": "", "answer": "401", "port_used": False,
            "jwks": json.dumps({"keys": [JWK]}), "during_refresh": "", "once": [], "psql": 0, "free": {"/": 40 * GB},
            "result": 0, "log_ends": False, "log_hangs": False, "starts_late": False, "after_stop": 143,
            "report_state": "", "asked": [], "runs": 0, "reports": "", "silent": "", "stays": False, "running of the second": [],
            "databases": {}, "source": {"rp.empty": 0, "rp.part": 3}, "archive": "", "roles": ["rp_owner", "rp_app"],
            "saved_roles": ["rp_owner", "rp_app"], "pg_dump": 0, "pg_restore": 0, "lost_row": "", "swap_errors": 0, "swap_hangs": False, "slow_list": 0}))
        fakes = self.tmp / "bin"
        fakes.mkdir()
        for name, text in (("docker", FAKE_DOCKER), ("curl", FAKE_CURL), ("ss", FAKE_SS), ("df", FAKE_DF), ("systemctl", FAKE_SYSTEMCTL)):
            (fakes / name).write_text(text)
            (fakes / name).chmod(0o755)
        self.lock = lock_path(PROJECT)
        for name in (PROJECT, f"{PROJECT}-keys", SECOND, f"{SECOND}-keys", LOADS):
            self.addCleanup(lock_path(name).unlink, missing_ok=True)
        self.env = dict(os.environ, PATH=f"{fakes}:{os.environ['PATH']}", FAKE_LOG=str(self.log), FAKE_STATE=str(self.state),
                        FAKE_LOCK=str(self.lock), FAKE_LOADS=str(lock_path(LOADS)), PERODUA_RP_WAIT="0", RP_WEB_IMAGE="from-the-environment")
        self.outputs = []
        self.project = []

    def write_release(self, **changes):
        values = {"RP_COMMIT": COMMIT, **PINS, **changes}
        self.release.write_text("".join(f"{key}={value}\n" for key, value in values.items()))

    def set_state(self, **changes):
        self.state.write_text(json.dumps({**json.loads(self.state.read_text()), **changes}))

    def run_script(self, *args, stdin=None, script=SCRIPT, **env):
        self.log.unlink(missing_ok=True)
        result = subprocess.run(["bash", str(script), *map(str, args), *self.project, "--dir", str(self.dir), "--unit-dir", str(self.units)],
                                env=dict(self.env, **env), input=stdin, capture_output=True, text=True, timeout=60,
                                **({} if stdin is not None else {"stdin": subprocess.DEVNULL}))
        self.outputs.append(result.stdout + result.stderr)
        return result

    def ok(self, *args, **options):
        result = self.run_script(*args, **options)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout

    def refused(self, code, *args, **options):
        result = self.run_script(*args, **options)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stderr

    def deploy(self, command="install", *args):
        return self.ok(command, "--config", self.config, "--release", self.release, *args)

    def deploy_output(self, *args):
        self.deploy(*args)
        return self.outputs[-1]

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def systemd(self):
        SYSTEMD.mkdir(parents=True)
        self.addCleanup(SYSTEMD.rmdir)

    def systemctl(self):
        return [call["systemctl"] for call in self.calls() if "systemctl" in call]

    def newer(self, letter="b2"):
        pins = {key: pin.replace("a1a1", letter * 2) for key, pin in PINS.items()}
        self.write_release(RP_COMMIT=letter * 20, **pins)
        self.set_state(revision=letter * 20)
        return pins

    def allow(self, text):
        users = self.tmp / "users"
        users.write_text(text)
        return self.ok("allow", users)

    def uat(self):
        app = self.tmp / "app-uat"
        if not app.exists():
            shutil.copytree(self.app, app)
            (app / "compose.yml").write_text((self.app / "compose.yml").read_text().replace('"demo"', '"perodua_uat"'))
        self.config.write_text(f"RP_APP_DIR={app}\nRP_SOURCE_DATABASE=perodua_uat\nRP_ISSUER={UAT_ISSUER}\nRP_HUB_BASE=http://127.0.0.1:8111/uat\n")

    def dev(self):
        self.config.write_text(f"RP_APP_DIR={self.app}\nRP_SOURCE_DATABASE=demo\nRP_ISSUER={ISSUER}\nRP_HUB_BASE=http://127.0.0.1:8110/dev\n")

    def good_ended(self, hours):
        ended = subprocess.run(["date", "-d", f"{hours} hours ago", "+%Y-%m-%d %H:%M:%S %z"], capture_output=True, text=True, check=True).stdout
        file = self.dir / "last-refresh"
        file.write_text(re.sub(r"(?m)^GOOD=.*\n", f"GOOD={ended}", file.read_text()))

    def actions(self, first):
        return [call for call in self.calls() if call.get("action", [None])[:1] == [first]]

    def files(self):
        return {str(path.relative_to(self.tmp)): path.read_bytes() for folder in (self.dir, self.units)
                for path in sorted(folder.rglob("*")) if path.is_file()}

    def values(self):
        return dict(line.split("=", 1) for line in (self.dir / "compose.env").read_text().splitlines())

    def last_refresh(self):
        return dict(line.split("=", 1) for line in (self.dir / "last-refresh").read_text().splitlines())

    def hold(self, path):
        file = open(path, "a")
        self.addCleanup(file.close)
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return file

    def assert_no_change(self):
        changing = {"up", "run", "pull", "stop", "rm"}
        for call in self.calls():
            words = set(call.get("args", [])) | set(call.get("systemctl", []))
            self.assertFalse(changing & words or {"enable", "disable", "daemon-reload"} & words, call)

    def record(self, name):
        return dict(line.split("=", 1) for line in (self.dir / name).read_text().splitlines())

    def change_setting(self, line):
        with (self.dir / "rp-service.env").open("a") as file:
            file.write(line + "\n")

    def use(self, project):
        folder = self.tmp / "opt" / project
        self.dir, self.project = folder, [] if project == PROJECT else ["--project", project]
        self.lock = lock_path(project)
        self.env["FAKE_LOCK"] = str(self.lock)

    def first(self):
        self.use(PROJECT)
        self.config.write_text(f"RP_APP_DIR={self.app}\nRP_SOURCE_DATABASE=demo\n")

    def second(self):
        self.use(SECOND)
        self.uat()
        self.config.write_text(f"RP_APP_DIR={self.tmp / 'app-uat'}\n")


class Service(ServiceCase):
    def test_install(self):
        output = self.deploy()
        self.assertIn("The RP service of commit a1a1a1a1a1a1 runs on http://127.0.0.1:18762/rp/ (this server only).", output)
        self.assertIn("rp-service.sh refresh", output)
        self.assertIn("rp-service.sh allow FILE", output)
        self.assertIn("stgiss.perodua.com.my   /rp/   18762   http,rp", output)
        values = self.values()
        self.assertEqual({key: values[key] for key in PINS}, PINS)
        self.assertEqual(values["RP_WEB_IMAGE"], WEB_IMAGE)
        self.assertEqual(values["RP_WEB_ORIGIN"], "https://stgiss.perodua.com.my")
        self.assertEqual(values["RP_HUB_ISSUER"], ISSUER)
        self.assertEqual(values["RP_HUB_SUBJECTS"], "999999999999")
        self.assertEqual((values["RP_SOURCE_HOST"], values["RP_SOURCE_PORT"], values["RP_SOURCE_USER"]), ("192.0.2.12", "5432", "odoo"))
        self.assertEqual(values["RP_SOURCE_PASSWORD_FILE"], str(self.app / "secrets" / "db_password"))
        self.assertEqual([call["action"] for call in self.actions("up")], [UP])
        self.assertEqual({call["lock"] for call in self.actions("up")}, {"held"})
        self.assertEqual(sorted(call["args"][-1] for call in self.calls() if call.get("args", [None])[0] == "pull"), sorted(PINS.values()))
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.dir / "keys").stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((self.dir / "keys" / "jwks.json").stat().st_mode), 0o644)
        for name in ("archives", "reports"):
            found = (self.dir / name).stat()
            self.assertEqual((stat.S_IMODE(found.st_mode), found.st_uid), (0o700, 10001))
        for name in ("bootstrap.sql", "beside.conf.template", "launch.py"):
            self.assertEqual(stat.S_IMODE((self.dir / name).stat().st_mode), 0o444)
        self.assertEqual(stat.S_IMODE((self.dir / "compose.env").stat().st_mode), 0o600)
        self.assertFalse((self.dir / ".stage").exists())
        self.assertIn("rp-service.sh update", self.refused(1, "install", "--config", self.config, "--release", self.release))

    def test_the_timers(self):
        self.deploy()
        read = lambda name: (self.units / name).read_text()
        self.assertIn("OnCalendar=*-*-* 02:30:00 Asia/Kuala_Lumpur\nOnCalendar=*-*-* 04:30:00 Asia/Kuala_Lumpur\nPersistent=true\n",
                      read("perodua-rp-refresh.timer"))
        self.assertIn("OnCalendar=*:0/5\n", read("perodua-rp-keys.timer"))
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh refresh --timer --dir {self.dir}\nSuccessExitStatus=3\n", read("perodua-rp-refresh.service"))
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh keys --dir {self.dir}\n", read("perodua-rp-keys.service"))
        for path in self.units.iterdir():
            self.assertNotIn("#", path.read_text())
        self.config.write_text(self.config.read_text() + "RP_REFRESH_TIME=22:08\n")
        self.deploy("update")
        self.assertIn("OnCalendar=*-*-* 22:08:00 Asia/Kuala_Lumpur\nOnCalendar=*-*-* 00:08:00 Asia/Kuala_Lumpur\n", read("perodua-rp-refresh.timer"))
        self.ok("keys", script=self.dir / "rp-service.sh")
        self.ok("refresh", script=self.dir / "rp-service.sh")

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_the_timers_start_and_stop_with_systemd(self):
        self.systemd()
        timers = ["perodua-rp-refresh.timer", "perodua-rp-keys.timer"]
        commands = self.systemctl
        self.deploy()
        self.assertEqual(commands(), [["daemon-reload"], ["enable", "--quiet", *timers], ["restart", *timers]])
        self.assertIn("perodua-rp-refresh.timer: active, next run Wed 2026-12-23 02:30:00 +08", self.ok("status"))
        self.ok("stop")
        self.assertEqual(commands(), [["disable", "--now", "--quiet", *timers]])
        self.ok("uninstall", "--confirm", PROJECT)
        units = [name for timer in timers for name in (timer.replace(".timer", ".service"), timer)]
        self.assertEqual(commands(), [["disable", "--now", "--quiet", *timers], ["clean", "--what=state", timers[0]],
                                      ["daemon-reload"], ["reset-failed", *units]])

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_a_failed_update_of_a_stopped_service_starts_the_timers_again(self):
        self.systemd()
        self.deploy()
        self.ok("stop")
        self.newer()
        self.set_state(up=[1, 0])
        (self.units / "perodua-rp-refresh.timer").unlink()
        self.assertIn("The last good release runs again", self.refused(1, "update", "--release", self.release))
        timers = ["perodua-rp-refresh.timer", "perodua-rp-keys.timer"]
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", *timers], ["restart", *timers]])
        self.assertTrue((self.units / "perodua-rp-refresh.timer").exists())

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_the_choice_of_the_refresh_timer_stays(self):
        self.systemd()
        refresh, keys = "perodua-rp-refresh.timer", "perodua-rp-keys.timer"
        only_keys = [["daemon-reload"], ["enable", "--quiet", keys], ["restart", keys]]
        self.deploy()
        before = self.files()
        self.assertIn(f"DRY-RUN: timer off would switch the timer {refresh} off", self.ok("timer", "off", "--dry-run"))
        self.assertEqual((self.files(), self.systemctl()), (before, []))
        self.assertIn(f"The timer {refresh} is off by choice", self.ok("timer", "off"))
        self.assertEqual(self.systemctl(), [["disable", "--now", "--quiet", refresh]])
        self.assertIn(f"keep the timer {refresh} off, by choice", self.deploy("update", "--dry-run"))
        self.assertIn(f"The timer {refresh} stays off by choice", self.deploy("update"))
        self.assertEqual(self.systemctl(), only_keys)
        status = self.ok("status")
        self.assertIn(f"Timer:    {refresh}: off by choice (", status)
        self.assertIn(f"Timer:    {keys}: active, next run ", status)
        self.ok("stop")
        self.assertEqual(self.systemctl(), [["disable", "--now", "--quiet", refresh, keys]])
        self.deploy("update")
        self.assertEqual(self.systemctl(), only_keys)
        self.ok("refresh", "--timer")
        self.assertEqual(len(self.actions("run")), 1)
        self.ok("uninstall", "--confirm", PROJECT)
        self.deploy()
        self.assertEqual(self.systemctl(), only_keys)
        self.assertIn(f"The timer {refresh} is on", self.ok("timer", "on"))
        self.assertEqual(self.systemctl(), [["enable", "--now", "--quiet", refresh]])
        self.assertNotIn("off by choice", self.ok("status"))
        self.deploy("update")
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", refresh, keys], ["restart", refresh, keys]])
        self.ok("timer", "off")
        self.ok("stop")
        self.assertIn(f"The RP service is stopped. The choice is removed, and update starts the timer {refresh}", self.ok("timer", "on"))
        self.assertEqual(self.systemctl(), [])
        self.assertNotIn("off by choice", self.ok("status"))
        self.deploy("update")
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", refresh, keys], ["restart", refresh, keys]])
        self.ok("timer", "off")
        self.ok("uninstall", "--purge", "--confirm", PROJECT)
        self.assertFalse(self.dir.exists())

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_a_failed_update_keeps_the_choice_of_the_refresh_timer(self):
        self.systemd()
        self.deploy()
        self.ok("timer", "off")
        self.newer()
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, "update", "--release", self.release))
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", "perodua-rp-keys.timer"], ["restart", "perodua-rp-keys.timer"]])
        self.assertIn("perodua-rp-refresh.timer: off by choice", self.ok("status"))

    def test_the_choice_of_the_refresh_timer_without_systemd(self):
        self.deploy()
        self.ok("timer", "off")
        self.assertIn("only the choice is saved", self.outputs[-1])
        self.assertIn("perodua-rp-refresh.timer: off by choice (systemd does not run here)", self.ok("status"))
        self.ok("stop")
        self.ok("timer", "on")
        self.assertIn("The choice is removed, and update starts the timer", self.outputs[-1])
        self.assertNotIn("off by choice", self.ok("status"))

    def test_a_dry_run_changes_nothing(self):
        before = self.files()
        output = self.deploy("install", "--dry-run")
        self.assertIn(f"pull {PINS['RP_SERVICE_IMAGE']}", output)
        self.assertIn(f"use {WEB_IMAGE}", output)
        self.assertEqual(self.files(), before)
        self.assertFalse(self.dir.exists())
        self.assert_no_change()
        self.deploy()
        users = self.tmp / "users"
        users.write_text("7\n12\n")
        before = self.files()
        for args, text in ((("update", "--config", self.config, "--release", self.release), "DRY-RUN: update would"),
                           (("allow", users), "DRY-RUN: allow would replace the list of 0 users with a list of 2 users"),
                           (("keys",), "DRY-RUN: the hub gives 1 public keys"), (("stop",), "DRY-RUN: stop would stop 3 containers"),
                           (("uninstall", "--purge"), "DRY-RUN: uninstall would remove 3 containers")):
            with self.subTest(command=args[0]):
                self.assertIn(text, self.ok(*args, "--dry-run"))
                self.assertEqual(self.files(), before)
                self.assert_no_change()
        self.assertIn("The running data did not change", self.ok("refresh", "--dry-run"))
        self.assertIn("--dry-run", self.actions("run")[0]["action"])
        self.assertEqual(self.files(), before)

    def test_install_refuses_what_it_cannot_run(self):
        cases = [
            (dict(settings="RP_HOST=stgiss\n"), "RP_HOST=stgiss cannot be used"),
            (dict(settings="RP_PREFIX=/dev/rp\n"), "it must be one path segment"),
            (dict(settings="RP_HUB_BASE=http://127.0.0.1:8111/uat\n"), "the same path as RP_ISSUER"),
            (dict(settings="RP_HUB_BASE=http://192.0.2.1:8110/dev\n"), "the address of the App on this server"),
            (dict(settings="RP_API_MEMORY=32m\n"), "it must be at least 64m"),
            (dict(settings="RP_REFRESH_TIME=24:00\n"), "a time such as 02:30"),
            (dict(settings="RP_REFRESH_LIMIT=4\n"), "RP_REFRESH_LIMIT=4 cannot be used: it must be a number of whole minutes, 5-600"),
            (dict(settings="RP_REFRESH_LIMIT=601\n"), "RP_REFRESH_LIMIT=601 cannot be used"),
            (dict(settings="RP_REFRESH_LIMIT=7.5\n"), "RP_REFRESH_LIMIT=7.5 cannot be used"),
            (dict(settings="RP_REFRESH_LIMIT=1h\n"), "RP_REFRESH_LIMIT=1h cannot be used"),
            (dict(settings="RP_REFRESH_LIMIT=\n"), "RP_REFRESH_LIMIT= cannot be used"),
            (dict(settings="RP_OTHER=1\n"), "has an unknown key"),
            (dict(settings="a line\n"), "is not a KEY=VALUE line"),
            (dict(settings=f"RP_APP_DIR={self.tmp}\n"), "is not the folder of an App"),
            (dict(settings="RP_SOURCE_DATABASE=perodua_uat\n"), "that App uses demo"),
            (dict(settings="RP_FREE_DISK=ten\n"), "a size, such as 10g"),
            (dict(state=dict(free={"/": 9 * GB})), "The disk has 9216 MB free, and RP_FREE_DISK needs 10240 MB. No image was pulled"),
            (dict(release=dict(RP_SERVICE_IMAGE="")), "RP_SERVICE_IMAGE in"),
            (dict(release=dict(RP_DB_IMAGE="postgres:16")), "is not an image with its digest"),
            (dict(release=dict(RP_COMMIT="master")), "is not a commit"),
            (dict(state=dict(app=[])), "does not run one web container"),
            (dict(state=dict(app=["one", "two"])), "does not run one web container"),
            (dict(state=dict(web_image="web:v1")), "which has no digest"),
            (dict(state=dict(port_used=True)), "Another program uses the port 18762"),
            (dict(state=dict(owners=["/opt/other"])), "runs from /opt/other"),
        ]
        settings, state = self.config.read_text(), json.loads(self.state.read_text())
        for case, message in cases:
            with self.subTest(message=message):
                self.config.write_text(settings + case.get("settings", ""))
                self.write_release(**case.get("release", {}))
                self.set_state(**{**state, **case.get("state", {})})
                self.assertIn(message, self.refused(1, "install", "--config", self.config, "--release", self.release))
                self.assertFalse(self.dir.exists())
                self.assert_no_change()

    def test_install_refuses_a_password_file_that_the_container_cannot_read(self):
        (self.app / "secrets" / "db_password").chmod(0o400)
        self.assertIn("cannot read", self.refused(1, "install", "--config", self.config, "--release", self.release))
        self.assertFalse(self.dir.exists())

    def test_install_refuses_changed_files_of_the_application(self):
        copy = self.tmp / "kit"
        copy.mkdir()
        shutil.copy(SCRIPT, copy)
        shutil.copytree(SOURCE, copy / "rp-service")
        with (copy / "rp-service" / "beside.yml").open("a") as file:
            file.write("\n")
        message = self.refused(1, "install", "--config", self.config, "--release", self.release, script=copy / SCRIPT.name)
        self.assertIn("do not have the hashes of files.sha256", message)
        self.assertFalse(self.dir.exists())

    def test_install_refuses_an_image_of_another_commit_and_a_failed_pull(self):
        self.set_state(revision="b2" * 20)
        self.assertIn("is not from the commit", self.refused(1, "install", "--config", self.config, "--release", self.release))
        self.assertEqual(self.actions("up"), [])
        self.set_state(revision=COMMIT, images=[WEB_IMAGE], pull_error="unauthorized: authentication required")
        self.assertIn("unauthorized", self.refused(1, "install", "--config", self.config, "--release", self.release))
        self.assertIn("KIT_NO_PULL=1 does not pull it",
                      self.refused(1, "install", "--config", self.config, "--release", self.release, KIT_NO_PULL="1"))
        self.assertNotIn("pull", [call["args"][0] for call in self.calls() if "args" in call])
        self.set_state(pull_error="")
        self.deploy()

    def test_the_disk_is_checked_only_for_a_pull(self):
        self.set_state(free={"/": GB}, images=[WEB_IMAGE, *PINS.values()])
        self.deploy()
        self.newer()
        before = self.files()
        for more in ((), ("--dry-run",)):
            self.assertIn("The disk has 1024 MB free", self.refused(1, "update", "--release", self.release, *more))
            self.assert_no_change()
            self.assertEqual(self.files(), before)
        self.config.write_text(self.config.read_text() + "RP_FREE_DISK=900m\n")
        self.deploy("update")

    def test_a_refresh_needs_free_disk_space(self):
        self.deploy()
        self.ok("refresh")
        good = self.last_refresh()["GOOD"]
        self.assertIn("Disk:     more than 10g free\n", self.ok("status"))
        for free in ({"/": 9 * GB}, {"/": 40 * GB, str(self.dir): 9 * GB}):
            with self.subTest(free=free):
                self.set_state(free=free)
                self.assertIn("The disk has 9216 MB free, and RP_FREE_DISK needs 10240 MB. The refresh did not start", self.refused(1, "refresh"))
                self.assertEqual([self.actions("run"), len(self.actions("exec"))], [[], 1])
                found = self.last_refresh()
                self.assertEqual((found["RESULT"], found["GOOD"]), ("failed", good))
                self.assertIn("Disk:     The disk has 9216 MB free", self.ok("status"))
                self.refused(1, "refresh", "--dry-run")
                self.assertEqual((self.actions("run"), self.last_refresh()), ([], found))
        self.set_state(free={"/": "-"})
        self.assertIn("Cannot read the free space of the disk", self.refused(1, "refresh"))
        self.set_state(free={"/": 10 * GB})
        self.ok("refresh")

    def test_a_second_run_stops_at_the_lock(self):
        self.deploy()
        before = self.files()
        held = self.hold(self.lock)
        for args in (("update", "--release", self.release), ("refresh",), ("allow", self.config), ("timer", "off"), ("stop",), ("uninstall", "--confirm", PROJECT)):
            with self.subTest(command=args[0]):
                self.assertIn("Another rp-service.sh command runs now", self.refused(3, *args))
                self.assert_no_change()
        self.assertEqual(self.files(), before)
        self.ok("keys")
        held.close()
        self.ok("refresh")

    @unittest.skipUnless(IN_CONTAINER, "makes the roll locks in /root of a container")
    def test_nothing_starts_while_a_roll_runs(self):
        self.deploy()
        self.ok("refresh")
        for path in ROLL_LOCKS:
            with self.subTest(lock=path.name):
                good = self.last_refresh()["GOOD"]
                self.addCleanup(path.unlink, missing_ok=True)
                held = self.hold(path)
                self.assertIn(f"A roll holds {path}", self.refused(3, "refresh"))
                self.assertEqual(self.actions("run"), [])
                self.assertEqual((self.last_refresh()["RESULT"], self.last_refresh()["GOOD"]), ("skipped", good))
                self.assertIn(f"A roll holds {path}", self.refused(3, "update", "--release", self.release))
                self.assert_no_change()
                held.close()
                self.ok("refresh")

    def test_the_timer_waits_for_another_command_and_names_a_skipped_refresh(self):
        self.deploy()
        self.ok("refresh")
        self.good_ended(24)
        good = self.last_refresh()["GOOD"]
        held = self.hold(self.lock)
        self.assertIn("runs for a long time", self.refused(3, "refresh", "--timer", PERODUA_RP_TIMER_WAIT="1"))
        found = self.last_refresh()
        self.assertEqual((found["RESULT"], found["GOOD"], self.actions("run")), ("skipped", good, []))
        self.assertIn("Refresh:  skipped, ", self.ok("status"))
        running = "".join(f"{key}={value}\n" for key, value in dict(found, RESULT="running").items())
        (self.dir / "last-refresh").write_text(running)
        self.refused(3, "refresh", "--timer", PERODUA_RP_TIMER_WAIT="1")
        self.assertEqual((self.dir / "last-refresh").read_text(), running)
        closer = threading.Timer(2, held.close)
        closer.start()
        self.ok("refresh", "--timer", PERODUA_RP_TIMER_WAIT="50")
        self.assertEqual(self.last_refresh()["RESULT"], "done")
        self.assertIn("must be a number of seconds", self.refused(2, "refresh", PERODUA_RP_TIMER_WAIT="x"))

    def test_the_second_start_of_the_timer_only_repeats_a_missing_refresh(self):
        self.deploy()
        self.ok("refresh", "--timer")
        self.assertEqual(len(self.actions("run")), 1)
        before = self.files()
        self.assertIn("The timer has nothing to do", self.ok("refresh", "--timer"))
        self.assertEqual((self.actions("run"), self.files()), ([], before))
        self.good_ended(24)
        self.set_state(refresh=1)
        self.refused(1, "refresh", "--timer")
        self.set_state(refresh=0)
        self.ok("refresh", "--timer")
        self.assertEqual((len(self.actions("run")), self.last_refresh()["RESULT"]), (1, "done"))
        self.ok("refresh")
        self.assertEqual(len(self.actions("run")), 1)

    def test_refresh(self):
        self.deploy()
        self.set_state(during_refresh=str(self.dir / "last-refresh"))
        self.assertIn("The RP service shows the data of", self.ok("refresh"))
        call = self.actions("run")[0]
        self.assertEqual(call["action"], [*RUN, "refresh", "--source", "odoo", "--scope", "demo", "--company", "1", "--report", "/reports/last.json"])
        self.assertEqual(call["lock"], "held")
        self.assertIn("RESULT=running\n", call["last_refresh"])
        found = self.last_refresh()
        self.assertEqual((found["RESULT"], found["EXIT"], found["GOOD"]), ("done", "0", found["ENDED"]))
        self.assertIn(f"Refresh:  done, {found['STARTED']} to {found['ENDED']}\n", self.ok("status"))

    def test_a_failed_refresh_is_named_and_keeps_the_time_of_the_good_one(self):
        self.deploy()
        self.ok("refresh")
        good = self.last_refresh()["GOOD"]
        self.set_state(refresh=1)
        self.assertIn("The refresh failed with exit 1 (above). The running data stays.", self.refused(1, "refresh"))
        self.assertEqual([call["action"][0] for call in self.calls() if "action" in call], ["exec", "run"])
        found = self.last_refresh()
        self.assertEqual((found["RESULT"], found["EXIT"], found["GOOD"]), ("failed", "1", good))
        self.assertIn(f"; the last good one ended {good}\n", self.ok("status"))
        self.assertIn("The check of a refresh failed", self.refused(1, "refresh", "--dry-run"))
        self.assertEqual(self.last_refresh(), found)
        self.set_state(running=[])
        self.assertIn("The database of the RP service does not run", self.refused(1, "refresh"))
        (self.dir / "last-refresh").write_text(f"RESULT=running\nSTARTED=then\nENDED=then\nEXIT=\nGOOD={good}\n")
        self.assertIn("stopped before its end, started then", self.ok("status"))

    def test_a_stopped_refresh_leaves_no_container(self):
        self.deploy()
        self.set_state(refresh="stopped")
        self.assertEqual(self.run_script("refresh").returncode, 143)
        calls = [call for call in self.calls() if call.get("args", [None])[0] in ("stop", "rm")]
        self.assertEqual([call["args"] for call in calls], [["stop", "-t", "60", "run1"], ["rm", "--force", "run1"]])
        self.assertEqual({call["lock"] for call in calls}, {"held"})
        self.assertIn("stopped before its end", self.ok("status"))
        self.set_state(refresh=0, once=["refresh0"])
        self.ok("refresh")
        self.assertEqual([(call.get("action") or call["args"])[0] for call in self.calls() if call.get("args", ["ps"])[0] != "ps"],
                         ["compose", "exec", "info", "stop", "rm", "run", "logs", "wait", "stop", "rm"])

    def short_limit(self):
        with (self.dir / "rp-service.env").open("a") as file:
            file.write("RP_REFRESH_LIMIT=5\n")
        self.env["PERODUA_RP_MINUTE"] = "1"

    def ends(self):
        return [call["args"] for call in self.calls() if call.get("args", [None])[0] in ("stop", "rm")]

    def test_a_refresh_above_the_limit_is_stopped(self):
        self.deploy()
        self.ok("refresh")
        self.good_ended(24)
        good = self.last_refresh()["GOOD"]
        self.short_limit()
        for more, ends in (((), False), (("--timer",), True)):
            with self.subTest(more=more, ends=ends):
                self.set_state(refresh="runs", log_ends=ends)
                message = self.refused(1, "refresh", *more)
                self.assertIn("The refresh ran longer than 5 minutes and was stopped. The running data stays.", message)
                self.assertIn("Its last line was: 2026-12-22T02:31:07+08:00 export done 41.2s rows=5\n", message)
                self.assertEqual(self.ends()[0], ["stop", "-t", "60", "run1"])
                self.assertEqual(self.ends()[-1], ["rm", "--force", "run1"])
                self.assertEqual({call["lock"] for call in self.calls() if call.get("args", [None])[0] in ("stop", "rm")}, {"held"})
                found = self.last_refresh()
                self.assertEqual((found["RESULT"], found["EXIT"], found["GOOD"]), ("failed", "124", good))
        self.assertIn("Refresh:  failed, ", self.ok("status"))
        self.set_state(refresh=0)
        self.ok("refresh")

    def test_a_dry_run_above_the_limit_is_stopped_and_not_recorded(self):
        self.deploy()
        self.ok("refresh")
        before = self.last_refresh()
        self.short_limit()
        self.set_state(refresh="runs")
        self.assertIn("The refresh ran longer than 5 minutes and was stopped. The running data stays.", self.refused(1, "refresh", "--dry-run"))
        self.assertEqual((self.ends()[0], self.ends()[-1]), (["stop", "-t", "60", "run1"], ["rm", "--force", "run1"]))
        self.assertEqual(self.last_refresh(), before)

    def test_a_refresh_whose_container_does_not_start_before_the_limit_ends(self):
        self.deploy()
        self.short_limit()
        self.set_state(starts_late=True, refresh="runs", after_stop=137)
        self.assertIn("The refresh ran longer than 5 minutes and was stopped. Run refresh again. After a good refresh, status shows", self.refused(1, "refresh"))
        self.assertEqual(self.last_refresh()["RESULT"], "failed")
        self.assertEqual(self.ends(), [["stop", "-t", "60", "run1"], ["rm", "--force", "run1"]])
        self.assertEqual(json.loads(self.state.read_text())["once"], [])

    def report(self, name="last.json"):
        return json.loads((self.dir / "reports" / name).read_text())

    def test_a_refresh_that_is_stopped_after_its_swap_is_done(self):
        self.deploy()
        self.ok("refresh")
        self.short_limit()
        for state, code in ((dict(refresh="runs", after_stop=143), "124"), (dict(refresh="runs", after_stop=137), "124"),
                            (dict(refresh=137), "137"), (dict(refresh=143), "143"), (dict(refresh=1), "1")):
            with self.subTest(state=state):
                self.good_ended(24)
                self.set_state(report_state="swapped", **state)
                result = self.run_script("refresh")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertRegex(result.stderr, rf"The refresh was stopped after its swap with exit {code}\b.*: the new data is live\n")
                self.assertNotIn("The running data stays", result.stderr)
                found = self.last_refresh()
                self.assertEqual((found["RESULT"], found["EXIT"], found["GOOD"]), ("done", code, found["ENDED"]))

    def test_a_refresh_without_a_final_report_makes_no_statement_about_the_data(self):
        self.deploy()
        self.ok("refresh")
        self.good_ended(24)
        good = self.last_refresh()["GOOD"]
        self.short_limit()
        for state in (dict(refresh=137, report_state="none"), dict(refresh=137, report_state="running"),
                      dict(refresh=1, report_state="running"), dict(refresh="runs", after_stop=137, report_state="running")):
            with self.subTest(state=state):
                self.set_state(**state)
                message = self.refused(1, "refresh")
                self.assertIn("Run refresh again. After a good refresh, status shows the time of the data.", message)
                self.assertNotIn("The running data stays", message)
                self.assertNotIn("is live", message)
                self.assertEqual((self.last_refresh()["RESULT"], self.last_refresh()["GOOD"]), ("failed", good))
                self.assertEqual((self.report("last.good.json")["state"], self.report("last.good.json")["run"]), ("swapped", 1))
        self.set_state(refresh=1, report_state="none")
        self.assertIn("The refresh failed with exit 1 (above). The running data stays.", self.refused(1, "refresh"))

    def test_a_docker_that_does_not_answer_does_not_hold_the_lock(self):
        self.deploy()
        self.ok("refresh")
        self.short_limit()
        self.env["PERODUA_RP_CALL"] = "1"
        self.set_state(silent="always")
        for more in ((), ("--dry-run",)):
            self.assertIn("Docker does not answer: the refresh did not start", self.refused(1, "refresh", *more))
            self.assertEqual(self.actions("run"), [])
        self.set_state(silent="after_run", refresh="runs")
        for more in ((), ("--dry-run",)):
            with self.subTest(more=more):
                self.set_state(once=[])
                message = self.refused(1, "refresh", *more)
                self.assertIn("Docker did not answer in 1 seconds (docker stop)", message)
                self.assertIn("The refresh ran longer than 5 minutes, and its container could not be stopped. Correct Docker. ", message)
                self.assertNotIn("was stopped", message)
                self.assertEqual("The running data stays" in message, bool(more))
        self.hold(self.lock).close()
        self.assertEqual((self.last_refresh()["RESULT"], self.last_refresh()["EXIT"]), ("failed", "124"))
        self.set_state(silent="", refresh=0)
        self.ok("refresh")
        self.assertIn("PERODUA_RP_CALL must be a number of seconds", self.refused(2, "refresh", PERODUA_RP_CALL="0"))

    def test_a_container_that_stays_is_an_error(self):
        self.deploy()
        self.ok("refresh")
        self.short_limit()
        for state, message, result in ((dict(refresh="runs"), "minutes, and its container could not be stopped", "failed"),
                                       (dict(refresh=0), "The new data is live, and the container of the refresh could not be stopped", "done")):
            with self.subTest(state=state):
                self.set_state(stays=True, once=[], **state)
                error = self.refused(1, "refresh")
                self.assertIn(message, error)
                self.assertNotIn("was stopped", error)
                self.assertEqual(self.last_refresh()["RESULT"], result)
        self.assertIn("The refresh did not start: the container of an earlier run could not be stopped", self.refused(1, "refresh"))
        self.assertEqual(self.actions("run"), [])
        self.set_state(stays=False)
        self.ok("refresh")

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_an_update_of_an_older_folder_takes_the_default_limit_and_starts_both_timers(self):
        self.systemd()
        self.deploy()
        settings = self.dir / "rp-service.env"
        settings.write_text(settings.read_text().replace("RP_REFRESH_LIMIT=60\n", ""))
        self.assertNotIn("RP_REFRESH_LIMIT", settings.read_text())
        self.assertFalse((self.dir / "refresh-timer-off").exists())
        self.ok("status")
        self.ok("update", "--release", self.release)
        timers = ["perodua-rp-refresh.timer", "perodua-rp-keys.timer"]
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", *timers], ["restart", *timers]])
        self.assertIn("RP_REFRESH_LIMIT=60\n", settings.read_text())
        self.assertFalse((self.dir / "refresh-timer-off").exists())
        self.assertNotIn("off by choice", self.ok("status"))

    def test_a_refresh_that_ends_at_the_limit_keeps_its_own_result(self):
        self.deploy()
        self.ok("refresh")
        self.short_limit()
        for state, code, result, exit_code in ((dict(refresh=0, log_hangs=True), 0, "done", "0"), (dict(refresh=1, log_hangs=True), 1, "failed", "1"),
                                               (dict(refresh="runs", after_stop=0, log_hangs=False), 0, "done", "0"),
                                               (dict(refresh="runs", after_stop=4, log_hangs=False), 0, "done", "0")):
            with self.subTest(state=state):
                self.set_state(**state)
                found = self.run_script("refresh")
                self.assertEqual(found.returncode, code, found.stderr)
                self.assertNotIn("ran longer", found.stderr)
                self.assertEqual((self.last_refresh()["RESULT"], self.last_refresh()["EXIT"]), (result, exit_code))
        self.assertIn("PERODUA_RP_MINUTE and PERODUA_RP_CALL must be a number of seconds", self.refused(2, "refresh", PERODUA_RP_MINUTE="0"))

    def test_a_refresh_first_removes_a_database_that_a_stopped_one_left(self):
        self.deploy()
        self.ok("refresh")
        call = self.actions("exec")[0]
        self.assertIn("datconnlimit = -2 AND datname IN ('rp_scratch', 'rp_next', 'rp_retired') \\gexec", call["sql"])
        self.assertEqual(call["lock"], "held")
        self.set_state(psql=2)
        self.ok("refresh")
        self.assertIn("The database did not remove what a stopped refresh left", self.outputs[-1])

    def test_a_refresh_that_cannot_write_its_report_is_done(self):
        self.deploy()
        self.set_state(refresh=4)
        self.assertIn("The RP service shows the data of", self.ok("refresh"))
        self.assertIn(f"could not write {self.dir}/reports/last.json", self.outputs[-1])
        found = self.last_refresh()
        self.assertEqual((found["RESULT"], found["GOOD"]), ("done", found["ENDED"]))
        self.assertIn("the new database is correct", self.ok("refresh", "--dry-run"))

    def test_keys(self):
        self.deploy()
        keys = self.dir / "keys" / "jwks.json"
        self.set_state(jwks=json.dumps({"keys": [JWK, dict(JWK, kid="two")]}))
        inode = keys.stat().st_ino
        self.assertIn("Public keys of the hub: 2", self.ok("keys"))
        self.assertNotEqual(keys.stat().st_ino, inode)
        call = [call["curl"] for call in self.calls() if "curl" in call][0]
        self.assertEqual(call[-1], "http://127.0.0.1:8110/dev/uiux/api/oidc/jwks")
        self.assertIn("Host: stgiss.perodua.com.my", call)
        before = keys.read_bytes()
        for answer in (None, "<html></html>", '{"keys": []}', json.dumps({"keys": [dict(JWK, d="private")]})):
            with self.subTest(answer=answer):
                self.set_state(jwks=answer)
                self.assertIn("The present key file stays", self.refused(1, "keys"))
                self.assertEqual(keys.read_bytes(), before)
                self.assertEqual([path.name for path in keys.parent.iterdir()], ["jwks.json"])

    def test_the_key_timer_can_run_while_the_containers_start(self):
        self.deploy()
        self.assertEqual([call["keys_lock"] for call in self.actions("up")], ["free"])

    def test_an_install_without_keys_starts_and_says_so(self):
        self.set_state(jwks=None)
        self.deploy()
        self.assertIn("Nobody can sign in until", self.outputs[-1])
        self.assertIn("Keys:     none: nobody can sign in", self.ok("status"))

    def test_allow(self):
        self.deploy()
        users = self.tmp / "users"
        users.write_text("12\n7\n")
        self.assertIn("The list has 2 users", self.ok("allow", users))
        call = self.actions("run")[0]
        self.assertEqual(call["action"], [*RUN, "migrate", "python", "-m", "rp.beside", "access"])
        self.assertIn("RP_HUB_SUBJECTS=7,12\n", call["values"])
        self.assertEqual((self.dir / "subjects").read_text(), f"RP_HUB_ISSUER={ISSUER}\nRP_HUB_SUBJECTS=7,12\n")
        self.assertEqual((self.dir / ".last-good" / "compose.env").read_bytes(), (self.dir / "compose.env").read_bytes())
        self.assertIn("Users:    2 may sign in", self.ok("status"))
        before = self.files()
        users.write_text("9\n")
        self.set_state(access=1)
        self.assertIn("The present list stays", self.refused(1, "allow", users))
        self.assertEqual(self.files(), before)
        users.write_text("nine\n")
        self.assertIn("are not numbers of Odoo users", self.refused(1, "allow", users))
        self.assertEqual(self.actions("run"), [])
        self.assertEqual(self.files(), before)
        self.deploy("update")
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "7,12")
        self.ok("stop")
        users.write_text("9\n")
        for more in ((), ("--dry-run",)):
            self.assertIn("The database of the RP service does not run", self.refused(1, "allow", users, *more))
            self.assertEqual(self.actions("run"), [])
        self.assertEqual(self.files(), before)

    def test_a_stopped_allow_keeps_the_present_list(self):
        self.deploy()
        self.allow("7\n12\n")
        before = self.files()
        self.set_state(access="stopped")
        (self.tmp / "users").write_text("7\n")
        self.assertEqual(self.run_script("allow", self.tmp / "users").returncode, 143)
        self.assertIn("RP_HUB_SUBJECTS=7\n", self.actions("run")[0]["values"])
        self.assertEqual(self.files(), before)

    def test_allow_changes_only_the_list_of_the_last_good_release(self):
        self.deploy()
        good = self.dir / ".last-good" / "compose.env"
        older = good.read_text().replace("a1a1", "0c0c")
        good.write_text(older)
        self.allow("7\n")
        self.assertEqual(good.read_text(), older.replace("RP_HUB_SUBJECTS=999999999999\n", "RP_HUB_SUBJECTS=7\n"))
        self.assertEqual(self.values()["RP_SERVICE_IMAGE"], PINS["RP_SERVICE_IMAGE"])
        other = good.read_text().replace(ISSUER, UAT_ISSUER)
        good.write_text(other)
        self.allow("9\n")
        self.assertEqual(good.read_text(), other)

    def test_hub_entry_writes_nothing(self):
        present = json.dumps(CLIENTS)
        self.assertEqual(list(json.loads(self.ok("hub-entry", stdin=present))), ["tms", "wom", "wom-dev", "rp"])
        self.assertEqual(self.calls(), [])
        for text in ("", json.dumps(dict(CLIENTS, wom={"name": "WOM"})), json.dumps(dict(CLIENTS, rp=CLIENTS["wom"]))):
            result = self.run_script("hub-entry", stdin=text)
            self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.deploy()
        self.tmp.chmod(0o755)
        command = ["bash", str(SCRIPT), "hub-entry", "--dir", str(self.dir)]
        result = subprocess.run(command, env=self.env, input=present, capture_output=True, text=True, timeout=30, user=65534, group=65534, extra_groups=[])
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(f"Cannot read the saved settings in {self.dir}", result.stderr)
        command[-1] = str(self.tmp / "none")
        result = subprocess.run(command, env=self.env, input=present, capture_output=True, text=True, timeout=30, user=65534, group=65534, extra_groups=[])
        self.assertEqual((result.returncode, list(json.loads(result.stdout))), (0, ["tms", "wom", "wom-dev", "rp"]))
        self.config.write_text("RP_HOST=uat.example.com\nRP_PREFIX=/rpx\n")
        self.assertEqual(json.loads(self.ok("hub-entry", "--config", self.config, stdin=present))["rp"]["post_logout_redirect_uri"],
                         "https://uat.example.com/rpx/app/")

    def test_uat_is_a_change_of_settings_only(self):
        self.deploy()
        self.uat()
        self.deploy("update")
        self.assertEqual(self.values()["RP_HUB_ISSUER"], UAT_ISSUER)
        self.assertEqual(self.values()["RP_SOURCE_DATABASE"], "perodua_uat")
        self.assertIn("http://127.0.0.1:8111/uat/uiux/api/oidc/jwks", [call["curl"][-1] for call in self.calls() if "curl" in call])
        self.ok("update", "--release", self.release)
        self.assertEqual(self.values()["RP_SOURCE_DATABASE"], "perodua_uat")

    def test_the_list_of_one_hub_is_not_used_for_another_hub(self):
        self.deploy()
        self.allow("7\n12\n")
        self.uat()
        self.assertIn(f"The saved list of users is for the hub {ISSUER}", self.deploy_output("update", "--dry-run"))
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "7,12")
        output = self.deploy_output("update")
        self.assertIn(f"It is not used for {UAT_ISSUER}", output)
        self.assertIn("rp-service.sh allow FILE (nobody can sign in yet)", output)
        for command in (("status",), ("update", "--release", self.release)):
            self.ok(*command)
            self.assertIn("The saved list of users is for the hub", self.outputs[-1])
            self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "999999999999")
        self.assertIn("Users:    0 may sign in", self.ok("status"))
        self.allow("9\n")
        self.assertEqual((self.dir / "subjects").read_text(), f"RP_HUB_ISSUER={UAT_ISSUER}\nRP_HUB_SUBJECTS=9\n")
        self.ok("update", "--release", self.release)
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "9")
        self.dev()
        self.deploy("update")
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "999999999999")

    def test_a_failed_change_of_the_hub_keeps_the_list_and_the_keys_of_the_old_hub(self):
        self.deploy()
        self.allow("7\n12\n")
        self.uat()
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, "update", "--config", self.config, "--release", self.release))
        self.assertEqual([re.search(r"RP_HUB_SUBJECTS=(\S+)", call["values"]).group(1) for call in self.actions("up")], ["999999999999", "7,12"])
        self.assertEqual([call["curl"][-1] for call in self.calls() if call.get("curl", [""])[-1].endswith("/jwks")],
                         ["http://127.0.0.1:8111/uat/uiux/api/oidc/jwks", "http://127.0.0.1:8110/dev/uiux/api/oidc/jwks"])
        self.assertIn("Users:    2 may sign in", self.ok("status"))
        self.ok("update", "--release", self.release)
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "7,12")

    def test_a_release_that_does_not_start_gives_way_to_the_last_good_one(self):
        self.deploy()
        before = self.files()
        newer = {key: pin.replace("a1a1", "b2b2") for key, pin in PINS.items()}
        self.write_release(RP_COMMIT="b2" * 20, **newer)
        self.set_state(revision="b2" * 20, up=[1, 0])
        self.config.write_text(self.config.read_text() + "RP_API_MEMORY=1g\n")
        message = self.refused(1, "update", "--config", self.config, "--release", self.release)
        self.assertIn("The last good release runs again", message)
        self.assertIn("the log of the stack", message)
        self.assertEqual([re.search(r"RP_SERVICE_IMAGE=(\S+)", call["values"]).group(1) for call in self.actions("up")],
                         [newer["RP_SERVICE_IMAGE"], PINS["RP_SERVICE_IMAGE"]])
        same = lambda files: {name: data for name, data in files.items() if not name.endswith(("jwks.json", "/images"))}
        self.assertEqual(same(self.files()), same(before))
        self.set_state(up=[])
        self.deploy("update")
        self.assertEqual(self.values()["RP_API_MEMORY"], "1g")

    def test_a_limit_below_the_need_of_the_database_is_named(self):
        self.assertNotIn("is below", self.deploy_output())
        self.assertEqual(self.values()["RP_DB_MEMORY"], "4g")
        limit = self.tmp / "limit"
        for value, named in (("1g", True), ("4095m", True), ("4096m", False), ("6g", False)):
            limit.write_text(f"RP_DB_MEMORY={value}\n")
            for command in (("--config", limit), ("--dry-run",)):
                self.ok("update", "--release", self.release, *command)
                self.assertEqual(f"RP_DB_MEMORY={value} is below 4g" in self.outputs[-1], named, self.outputs[-1])
            self.assertEqual(self.values()["RP_DB_MEMORY"], value)

    def test_a_start_that_waits_for_the_database_ends(self):
        self.deploy()
        self.write_release(RP_COMMIT="b2" * 20)
        self.set_state(revision="b2" * 20, up=["waits", 0])
        message = self.refused(1, "update", "--release", self.release, PERODUA_RP_UP="1")
        self.assertIn("The last good release runs again", message)
        self.assertEqual(len(self.actions("logs")), 1)
        self.assertIn("must be a number of seconds", self.refused(2, "status", PERODUA_RP_UP="x"))

    def test_a_first_release_that_does_not_answer_is_an_error(self):
        self.set_state(answer="502")
        self.assertIn("The RP service does not start", self.refused(1, "install", "--config", self.config, "--release", self.release))
        self.assertFalse(self.units.exists())
        self.set_state(answer="401")
        self.deploy("update")
        self.assertTrue(self.units.exists())

    def test_stop_and_start_again(self):
        self.deploy()
        self.ok("stop")
        self.assertIn(["stop", "db1", "api1", "web1"], [call.get("args") for call in self.calls()])
        self.ok("update", "--release", self.release)
        self.assertEqual(len(self.actions("up")), 1)

    def test_uninstall_keeps_the_data(self):
        self.deploy()
        users = self.tmp / "users"
        users.write_text("7\n")
        self.ok("allow", users)
        self.ok("refresh")
        before = self.files()
        self.assertIn(f"--confirm {PROJECT}", self.refused(2, "uninstall"))
        self.assertEqual(self.files(), before)
        self.assert_no_change()
        self.assertIn("The data volumes, the archives, the user list and the settings stay", self.ok("uninstall", "--confirm", PROJECT))
        calls = [call["args"] for call in self.calls() if "args" in call]
        self.assertIn(["network", "rm", "n1", "n2"], calls)
        self.assertNotIn(["volume", "rm", "v1", "v2", "v3"], calls)
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()),
                         [".rp-service", "archives", "images", "last-refresh", "reports", "rp-service.env", "subjects"])
        self.assertEqual(list(self.units.iterdir()), [])
        self.ok("install", "--release", self.release)
        self.assertEqual(self.values()["RP_HUB_SUBJECTS"], "7")

    def test_uninstall_purge_removes_all_but_the_web_image_of_the_app(self):
        self.deploy()
        self.ok("uninstall", "--purge", "--confirm", PROJECT)
        calls = [call["args"] for call in self.calls() if "args" in call]
        self.assertIn(["volume", "rm", "v1", "v2", "v3"], calls)
        self.assertEqual(sorted(args[-1] for args in calls if args[:2] == ["image", "rm"]), sorted(PINS.values()))
        self.assertFalse(self.dir.exists())
        self.assertEqual((self.app / "secrets" / "db_password").read_text(), PASSWORD)

    def test_uninstall_purge_removes_the_images_of_the_older_releases_too(self):
        self.deploy()
        newer = {key: pin.replace("a1a1", "b2b2") for key, pin in PINS.items()}
        self.write_release(RP_COMMIT="b2" * 20, **newer)
        self.set_state(revision="b2" * 20)
        self.deploy("update")
        self.ok("uninstall", "--confirm", PROJECT)
        self.assertEqual([call for call in self.calls() if call.get("args", [])[:2] == ["image", "rm"]], [])
        self.ok("uninstall", "--purge", "--confirm", PROJECT)
        removed = [call["args"][-1] for call in self.calls() if call.get("args", [])[:2] == ["image", "rm"]]
        self.assertEqual(sorted(removed), sorted([*PINS.values(), *newer.values()]))
        self.assertFalse(self.dir.exists())

    def test_no_output_no_file_and_no_command_holds_the_password_of_the_app(self):
        self.deploy()
        logs = [self.log.read_text()]
        for args in (("status",), ("refresh",), ("keys",), ("update", "--release", self.release), ("uninstall", "--confirm", PROJECT)):
            self.ok(*args)
            logs.append(self.log.read_text())
            for name, data in self.files().items():
                self.assertNotIn(PASSWORD.encode(), data, name)
        for text in self.outputs + logs:
            self.assertNotIn(PASSWORD, text)

    def test_usage(self):
        for args in ((), ("start",), ("install", "--purge"), ("status", "--dry-run"), ("allow",), ("refresh", "now"), ("status", "--other"), ("keys", "--timer"),
                     ("timer",), ("timer", "later"), ("timer", "on", "off"), ("timer", "on", "backup", "now"), ("restore",), ("restore", "one", "two"),
                     ("restore", "one", "--timer"), ("backup", "now"), ("status", "--project"), ("status", "--project", "perodua-rp-other"),
                     ("status", "--project", "perodua-rp perodua-rp-uat"), ("status", "--project", ""), ("status", "--dir", "")):
            with self.subTest(args=args):
                result = subprocess.run(["bash", str(SCRIPT), *args], env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 2, result.stderr)
        for command in ("status", "refresh", "keys", "stop", "update", "backup"):
            with self.subTest(command=command):
                self.assertIn("There is no RP service in", self.refused(1, command))


class Projects(ServiceCase):
    def both(self):
        self.first()
        self.deploy()
        self.second()
        return self.deploy()

    def content(self, folder):
        return {str(path.relative_to(folder)): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()}

    def timers(self, project):
        return {path.name: re.findall(r"OnCalendar=\*-\*-\* (\S+):00 ", path.read_text()) for path in self.units.glob(f"{project}-[a-z]*.timer")
                if path.name in (f"{project}-refresh.timer", f"{project}-backup.timer")}

    def test_the_service_of_today_keeps_its_names_and_its_files(self):
        self.first()
        self.deploy()
        self.allow("7\n12\n")
        for command in (("update", "--release", self.release), ("refresh",)):
            self.ok(*command)
            self.assertEqual({call["args"][2] for call in self.calls() if "action" in call}, {PROJECT})
        self.assertEqual((self.dir / ".rp-service").read_text(), f"DIR={self.dir}\n")
        self.assertEqual([line.split("=")[0] for line in (self.dir / "rp-service.env").read_text().splitlines()], SETTINGS)
        self.assertEqual([line.split("=")[0] for line in (self.dir / "compose.env").read_text().splitlines()], COMPOSE_VALUES)
        self.assertEqual({path.name: path.read_text() for path in self.units.iterdir()},
                         {name: text.format(dir=self.dir) for name, text in UNITS.items()})
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()), sorted([
            ".last-good", ".rp-service", "archives", "beside.conf.template", "beside.yml", "bootstrap.sql", "checks.py", "compose.env", "images",
            "keys", "last-refresh", "launch.py", "release.env", "reports", "rp-service.env", "rp-service.sh", "service.yml", "subjects"]))

    def test_the_second_service_has_its_own_values(self):
        output = self.both()
        self.assertIn("runs on http://127.0.0.1:18763/uat-rp/ (this server only).", output)
        for text in ("rp-service.sh refresh --project perodua-rp-uat (the pages", "rp-service.sh allow FILE --project perodua-rp-uat (nobody",
                     "stgiss.perodua.com.my   /uat-rp/   18763   http,rp"):
            self.assertIn(text, output)
        self.assertEqual({call["args"][2] for call in self.calls() if "action" in call}, {SECOND})
        values = self.values()
        self.assertEqual({key: values[key] for key in ("RP_PREFIX", "RP_WEB_PORT", "RP_HUB_ISSUER", "RP_HUB_CLIENT", "RP_SOURCE_DATABASE")},
                         {"RP_PREFIX": "/uat-rp", "RP_WEB_PORT": "18763", "RP_HUB_ISSUER": UAT_ISSUER, "RP_HUB_CLIENT": "rp",
                          "RP_SOURCE_DATABASE": "perodua_uat"})
        self.assertEqual(values["RP_HUB_KEYS_DIR"], f"{self.dir}/keys")
        self.assertEqual(values["RP_SOURCE_PASSWORD_FILE"], str(self.tmp / "app-uat" / "secrets" / "db_password"))
        settings = (self.dir / "rp-service.env").read_text()
        for line in ("RP_REFRESH_TIME=03:30", "RP_FREE_DISK=15g", "RP_HUB_BASE=http://127.0.0.1:8111/uat"):
            self.assertIn(line + "\n", settings)
        self.assertEqual((self.dir / ".rp-service").read_text(), f"DIR={self.dir}\nPROJECT={SECOND}\n")
        self.assertIn(f"The RP service is stopped. To start it: sudo bash rp-service.sh update --project {SECOND}", self.ok("stop"))

    def test_the_second_service_changes_nothing_of_the_first_one(self):
        self.first()
        self.deploy()
        self.allow("7\n")
        self.ok("refresh")
        folder, units = self.dir, set(self.units.iterdir())
        before, texts = self.content(folder), {path: path.read_text() for path in units}
        self.second()
        self.deploy()
        self.allow("9\n")
        for command in (("refresh",), ("backup",), ("keys",), ("status",), ("stop",), ("update", "--release", self.release),
                        ("uninstall", "--confirm", SECOND)):
            with self.subTest(command=command[0]):
                self.ok(*command)
                self.assertEqual(self.content(folder), before)
                self.assertEqual({path: path.read_text() for path in units}, texts)
                self.assertEqual(json.loads(self.state.read_text())["running"], ["db1", "api1", "web1"])
        self.assertEqual(set(self.units.iterdir()), units)
        self.assertIn(f"--confirm {SECOND}", self.refused(2, "uninstall", "--confirm", PROJECT))

    def test_the_timers_never_start_at_the_same_time(self):
        self.both()
        self.ok("timer", "on", "backup")
        read = (self.units / f"{SECOND}-refresh.service").read_text()
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh refresh --timer --project {SECOND} --dir {self.dir}\n", read)
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh keys --project {SECOND} --dir {self.dir}\n",
                      (self.units / f"{SECOND}-keys.service").read_text())
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh backup --timer --project {SECOND} --dir {self.dir}\n",
                      (self.units / f"{SECOND}-backup.service").read_text())
        self.first()
        self.ok("timer", "on", "backup")
        times = [time for project in (PROJECT, SECOND) for found in self.timers(project).values() for time in found]
        self.assertEqual(sorted(times), ["01:00", "01:15", "02:30", "03:00", "03:15", "03:30", "04:30", "05:30"])
        self.second()
        self.ok("keys", script=self.dir / "rp-service.sh")
        self.ok("refresh", script=self.dir / "rp-service.sh")

    def test_a_folder_belongs_to_one_project(self):
        self.both()
        before = self.files()
        for project, owner in (([], SECOND), (["--project", SECOND], PROJECT)):
            self.dir, self.project = self.tmp / "opt" / owner, project
            for command in (("refresh",), ("update", "--release", self.release), ("restore", "x.tar.gz"), ("uninstall", "--confirm", owner)):
                with self.subTest(command=command[0], owner=owner):
                    self.assertIn(f"belongs to the project {owner}", self.refused(2, *command))
                    self.assertEqual(self.calls(), [])
        self.use(SECOND)
        self.assertEqual(self.files(), before)

    def test_one_load_at_a_time(self):
        self.both()
        for project in (self.first, self.second):
            project()
            self.ok("refresh")
            self.assertEqual({call["loads"] for call in self.actions("run")}, {"held"})
            self.ok("backup")
            self.assertEqual({call["loads"] for call in self.actions("exec")}, {"held"})
            name = next((self.dir / "backups").glob("*.tar.gz")).name
            held = self.hold(lock_path(LOADS))
            for command, file in ((("refresh",), "last-refresh"), (("backup",), "last-backup"), (("restore", name), "last-restore")):
                with self.subTest(project=self.dir.name, command=command[0]):
                    self.assertIn(f"A refresh, a backup or a restore of the other RP service runs. The {command[0]} did not start",
                                  self.refused(3, *command))
                    self.assertEqual(self.record(file)["RESULT"], "skipped")
                    self.assert_no_change()
                    before = self.files()
                    self.refused(3, *command, "--dry-run")
                    self.assertEqual(self.files(), before)
            self.ok("keys")
            self.allow("7\n")
            self.ok("update", "--release", self.release)
            held.close()
            self.ok("refresh")

    def test_the_timer_waits_for_the_load_of_the_other_service(self):
        self.both()
        for command in ("refresh", "backup"):
            with self.subTest(command=command):
                held = self.hold(lock_path(LOADS))
                self.assertIn("of the other RP service runs", self.refused(3, command, "--timer", PERODUA_RP_TIMER_WAIT="1"))
                closer = threading.Timer(2, held.close)
                closer.start()
                self.ok(command, "--timer", PERODUA_RP_TIMER_WAIT="50")
                self.assertEqual(self.record(f"last-{command}")["RESULT"], "done")

    @unittest.skipUnless(IN_CONTAINER, "makes the roll locks in /root of a container")
    def test_no_load_of_the_second_service_starts_while_a_roll_runs(self):
        self.both()
        self.ok("refresh")
        self.ok("backup")
        name = next((self.dir / "backups").glob("*.tar.gz")).name
        for path in ROLL_LOCKS:
            self.addCleanup(path.unlink, missing_ok=True)
            held = self.hold(path)
            for command in (("refresh",), ("backup",), ("restore", name)):
                with self.subTest(lock=path.name, command=command[0]):
                    self.assertIn(f"A roll holds {path}. The {command[0]} did not start", self.refused(3, *command))
                    self.assertEqual((self.actions("run"), self.actions("exec")), ([], []))
            held.close()

    def test_an_older_script_of_the_first_service_stops_the_second_one(self):
        self.first()
        self.deploy()
        script = self.dir / "rp-service.sh"
        newer = script.read_text()
        script.write_text(newer.replace(LOADS, "gone"))
        self.second()
        message = self.refused(1, "install", "--config", self.config, "--release", self.release)
        self.assertIn(f"The RP service in {script.parent} has the script of an older kit", message)
        self.assertFalse(self.dir.exists())
        self.assert_no_change()
        script.write_text(newer)
        self.deploy()
        script.write_text(newer.replace(LOADS, "gone"))
        for command in ("refresh", "backup"):
            self.assertIn(f"of an older kit, and its refresh does not wait for this service. First update that service with this kit. The {command} did not start",
                          self.refused(1, command))
            self.assertEqual(self.record(f"last-{command}")["RESULT"], "failed")
            self.assertEqual(self.actions("run"), [])
        self.first()
        self.ok("update", "--release", self.release)
        self.second()
        self.ok("refresh")

    def test_the_free_disk_counts_for_each_service(self):
        self.both()
        self.set_state(free={"/": 14 * GB})
        self.assertIn("The disk has 14336 MB free, and RP_FREE_DISK needs 15360 MB. The refresh did not start", self.refused(1, "refresh"))
        self.first()
        self.ok("refresh")
        self.change_setting("RP_FREE_DISK=15g")
        self.assertIn("RP_FREE_DISK needs 15360 MB", self.refused(1, "refresh"))

    def test_a_purge_keeps_the_images_of_the_other_service(self):
        self.both()
        images = lambda: sorted(call["args"][-1] for call in self.calls() if call.get("args", [])[:2] == ["image", "rm"])
        self.ok("uninstall", "--purge", "--confirm", SECOND)
        self.assertEqual(images(), [])
        self.assertFalse(self.dir.exists())
        self.first()
        self.ok("uninstall", "--purge", "--confirm", PROJECT)
        self.assertEqual(images(), sorted(PINS.values()))

    def test_the_hub_client_of_the_second_service(self):
        self.second()
        self.config.write_text("")
        found = json.loads(self.ok("hub-entry", stdin=json.dumps(CLIENTS)))["rp"]
        home = "https://stgiss.perodua.com.my/uat-rp"
        self.assertEqual(found, {"name": "RP", "redirect_uri": f"{home}/uiux/api/handover/callback", "post_logout_redirect_uri": f"{home}/app/",
                                 "backchannel_logout_uri": f"{home}/uiux/api/handover/backchannel-logout"})
        self.assertEqual(self.calls(), [])


class Backups(ServiceCase):
    def setUp(self):
        super().setUp()
        self.set_state(archive=ARCHIVE)
        self.first()

    def loaded(self):
        self.deploy()
        self.ok("refresh")

    def names(self):
        return sorted(path.name for path in (self.dir / "backups").iterdir())

    def backup(self):
        before = set(self.names()) if (self.dir / "backups").exists() else set()
        self.ok("backup")
        name, = set(self.names()) - before
        return name

    def databases(self, project=PROJECT):
        return json.loads(self.state.read_text())["databases"][project]

    def change_data(self, **rows):
        state = json.loads(self.state.read_text())
        state["databases"][self.dir.name]["rp"].update(rows=rows, archives=[])
        self.set_state(databases=state["databases"])

    def unpack(self, name):
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        subprocess.run(["tar", "-xzf", str(self.dir / "backups" / name), "-C", str(folder)], check=True)
        return folder

    def test_a_backup_has_the_database_the_roles_and_the_archive(self):
        self.loaded()
        self.assertIn("Backup:   none yet\n", self.ok("status"))
        output = self.ok("backup")
        name, = self.names()
        self.assertRegex(name, r"^perodua-rp-\d{8}-\d{6}\.tar\.gz$")
        self.assertIn(f"The backup is {self.dir}/backups/{name} (", output)
        self.assertEqual((stat.S_IMODE((self.dir / "backups").stat().st_mode), stat.S_IMODE((self.dir / "backups" / name).stat().st_mode)), (0o700, 0o600))
        folder = self.unpack(name)
        self.assertEqual({str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file()},
                         {"SHA256SUMS", "about", f"archives/{ARCHIVE}.sqlite", "database.dump", "database.sql", "roles.sql", "rows"})
        self.assertEqual((folder / "rows").read_text(), "rp.empty 0\nrp.part 3\n")
        about = dict(line.split("=", 1) for line in (folder / "about").read_text().splitlines())
        self.assertEqual((about["PROJECT"], about["SOURCE"], about["COMMIT"]), (PROJECT, "demo", COMMIT))
        self.assertIn("COMMENT ON DATABASE rp_restore IS '{\"schema\": \"rp.refresh-database/1\"", (folder / "database.sql").read_text())
        dumps = [call["action"][3:] for call in self.actions("exec") if call["action"][3].startswith("pg_dump")]
        self.assertEqual(dumps, [["pg_dump", "--username", "rp_owner", "--no-password", "--dbname", "rp", "--format", "custom"],
                                 ["pg_dumpall", "--username", "rp_owner", "--no-password", "--roles-only", "--no-role-passwords"]])
        self.assertEqual({(call["lock"], call["loads"]) for call in self.actions("exec")}, {("held", "held")})
        self.assert_no_change()
        found = self.record("last-backup")
        self.assertEqual((found["RESULT"], found["FILE"], found["GOOD"]), ("done", name, found["ENDED"]))
        self.assertIn(f"Backup:   done, {found['STARTED']} to {found['ENDED']}; files in {self.dir}/backups: 1\n", self.ok("status"))

    def test_the_newest_backups_stay(self):
        self.loaded()
        self.change_setting("RP_BACKUP_KEEP=2")
        folder = self.dir / "backups"
        folder.mkdir(mode=0o755)
        others = ["a-person-made-this.tar.gz", f"{SECOND}-20200101-000000.tar.gz"]
        for name in (f"{PROJECT}-20200101-000000.tar.gz", f"{PROJECT}-20200102-000000.tar.gz", f"{PROJECT}-20200103-000000.tar.gz", *others):
            (folder / name).write_text("x")
        self.assertIn("and keep the newest 2 files. Nothing was changed", self.ok("backup", "--dry-run"))
        self.assertEqual(len(self.names()), 5)
        name = self.backup()
        self.assertEqual(self.names(), sorted([f"{PROJECT}-20200103-000000.tar.gz", name, *others]))
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)

    def test_a_failed_backup_keeps_the_older_files_and_the_last_good_time(self):
        self.loaded()
        self.change_setting("RP_BACKUP_KEEP=1")
        name = self.backup()
        good = self.record("last-backup")["GOOD"]
        self.set_state(pg_dump=1)
        self.assertIn("The backup failed (above). The older backups stay.", self.refused(1, "backup"))
        self.assertEqual(self.names(), [name])
        found = self.record("last-backup")
        self.assertEqual((found["RESULT"], found["GOOD"]), ("failed", good))
        self.assertIn(f"; the last good one ended {good}; files in", self.ok("status"))

    def test_a_backup_needs_data_a_database_and_free_space(self):
        self.deploy()
        self.assertIn("The RP database has no data yet. The backup did not start", self.refused(1, "backup"))
        self.ok("refresh")
        self.set_state(free={"/": GB})
        self.assertIn("The disk has 1024 MB free, and RP_FREE_DISK needs 10240 MB. The backup did not start", self.refused(1, "backup"))
        self.set_state(free={"/": 40 * GB})
        self.ok("stop")
        self.assertIn("The database of the RP service does not run: the backup did not start", self.refused(1, "backup"))
        self.assertEqual(self.record("last-backup")["RESULT"], "failed")
        self.assertFalse((self.dir / "backups").exists())

    def test_a_restore_brings_the_data_back(self):
        self.loaded()
        name = self.backup()
        self.change_data(**{"rp.part": 9})
        (self.dir / "archives" / f"{ARCHIVE}.sqlite").unlink()
        output = self.ok("restore", name)
        self.assertIn("The new database has the rows of the backup in 2 tables.", output)
        self.assertIn(f"The RP service shows the data of the backup of {self.record('last-backup')['STARTED'][:10]}", output)
        run, = self.actions("run")
        self.assertEqual(run["action"], [*RUN, "--env", RESTORE_DSN, "migrate"])
        self.assertEqual((run["lock"], run["loads"]), ("held", "held"))
        steps = [(call["action"][call["action"].index("--dbname") + 1], call.get("sql", "")) for call in self.actions("exec") if "--dbname" in call["action"]]
        order = [next((number for number, (name, sql) in enumerate(steps) if (name, text in sql) == (database, True)), None) for database, text in (
            ("postgres", "CREATE DATABASE rp_restore"), ("rp_restore", "count(*) FROM %I.%I"), ("rp_restore", "UPDATE rp.credential"),
            ("postgres", "ALTER DATABASE rp_restore RENAME TO rp"))]
        self.assertNotIn(None, order)
        self.assertEqual(order, sorted(order))
        found = self.databases()
        self.assertEqual({key: value["rows"] for key, value in found.items()}, {"rp": {"rp.empty": 0, "rp.part": 3}, "rp_previous": {"rp.part": 9}})
        self.assertIn('"rp.refresh-database/1"', found["rp"]["mark"])
        archive = (self.dir / "archives" / f"{ARCHIVE}.sqlite").stat()
        self.assertEqual((stat.S_IMODE(archive.st_mode), archive.st_uid), (0o600, 10001))
        self.assertFalse((self.dir / ".restore").exists())
        last = self.record("last-restore")
        self.assertEqual((last["RESULT"], last["FILE"]), ("done", name))
        self.assertIn(f"Restore:  done, {last['STARTED']} to {last['ENDED']}; file {name}\n", self.ok("status"))
        moved = self.tmp / "moved.tar.gz"
        shutil.copy(self.dir / "backups" / name, moved)
        self.ok("restore", moved)
        self.assertEqual(sorted(self.databases()), ["rp", "rp_previous"])
        self.ok("refresh")

    def test_a_dry_run_of_a_restore_changes_nothing(self):
        self.loaded()
        name = self.backup()
        self.change_data(**{"rp.part": 9})
        self.set_state(roles=["rp_owner"])
        before, found = self.files(), self.databases()
        self.assertIn("The running data did not change", self.ok("restore", name, "--dry-run"))
        self.assertEqual((self.files(), self.databases()), (before, found))
        self.assertEqual(json.loads(self.state.read_text())["roles"], ["rp_owner"])
        self.assertEqual(len(self.actions("run")), 1)

    def test_a_restore_that_fails_keeps_the_running_data(self):
        self.loaded()
        name = self.backup()
        self.change_data(**{"rp.part": 9})
        self.change_setting("RP_REFRESH_LIMIT=5")
        self.env["PERODUA_RP_MINUTE"] = "2"
        found = self.databases()
        for state, message in ((dict(pg_restore=1), ""), (dict(lost_row="rp.part"), "does not have the rows of the backup"),
                               (dict(access=1), "does not take the new database"), (dict(swap_errors=99), "failed in its last step")):
            with self.subTest(state=state):
                self.set_state(**state)
                error = self.refused(1, "restore", name)
                self.assertIn(message, error)
                self.assertIn("The running data stays.", error)
                self.assertEqual(self.databases(), found)
                self.assertEqual((self.record("last-restore")["RESULT"], self.names()), ("failed", [name]))
                self.assertFalse((self.dir / ".restore").exists())
                self.set_state(pg_restore=0, lost_row="", access=0, swap_errors=0)
        self.set_state(swap_errors=2)
        self.ok("restore", name)
        self.assertEqual(self.databases()["rp"]["rows"], {"rp.empty": 0, "rp.part": 3})

    def slow_end(self, **state):
        self.change_setting("RP_REFRESH_LIMIT=5")
        self.env.update(PERODUA_RP_MINUTE="3", PERODUA_RP_CALL="10")
        self.set_state(slow_list=2, **state)

    def test_a_swap_that_ends_at_the_limit_is_a_good_restore(self):
        self.loaded()
        name = self.backup()
        self.ok("restore", name)
        self.change_data(**{"rp.part": 9})
        self.slow_end(swap_hangs=True)
        self.assertIn("The RP service shows the data of the backup of", self.ok("restore", name))
        self.assertNotIn("An old database stays", self.outputs[-1])
        self.assertEqual({key: value["rows"] for key, value in self.databases().items()},
                         {"rp": {"rp.empty": 0, "rp.part": 3}, "rp_previous": {"rp.part": 9}})
        self.assertEqual(self.record("last-restore")["RESULT"], "done")

    def test_a_swap_that_fails_until_the_limit_leaves_no_archive(self):
        self.loaded()
        name = self.backup()
        self.change_data(**{"rp.part": 9})
        archive = self.dir / "archives" / f"{ARCHIVE}.sqlite"
        archive.unlink()
        found = self.databases()
        self.slow_end(swap_errors=99)
        self.assertIn("The restore failed in its last step (above). The running data stays.", self.refused(1, "restore", name))
        self.assertEqual((self.databases(), archive.exists()), (found, False))

    def test_a_file_that_is_not_a_backup_of_this_service_is_refused(self):
        self.loaded()
        name = self.backup()
        found = self.databases()
        folder = self.unpack(name)
        pack = lambda target: subprocess.run(["tar", "-czf", str(target), "-C", str(folder), *sorted(path.name for path in folder.iterdir())], check=True)
        changed, other, short = (self.tmp / f"{word}.tar.gz" for word in ("changed", "other", "short"))
        (folder / "rows").write_text("rp.part 4\n")
        pack(changed)
        (folder / "SHA256SUMS").write_text("")
        pack(short)
        text = self.tmp / "text"
        text.write_text("no archive\n")
        self.second()
        self.deploy()
        self.ok("refresh")
        shutil.copy(self.dir / "backups" / self.backup(), other)
        self.first()
        for file, message in ((changed, "changed after the backup"), (short, "is not a backup of the RP service"), (text, "The restore failed (above)"),
                              (other, f"is from the project {SECOND} with the database perodua_uat"), (self.tmp / "none", "Cannot read")):
            with self.subTest(file=file.name):
                self.assertIn(message, self.refused(1, "restore", file))
                self.assertEqual(self.databases(), found)
                self.assertEqual((self.actions("run"), self.actions("up")), ([], []))

    def test_a_purge_keeps_the_backups_and_a_new_install_takes_one(self):
        self.loaded()
        name = self.backup()
        text = f"The backups stay in {self.dir}/backups."
        self.assertIn(text, self.ok("uninstall", "--purge", "--dry-run"))
        self.assertIn(text, self.ok("uninstall", "--purge", "--confirm", PROJECT))
        self.assertEqual(sorted(path.name for path in self.dir.glob("*")), [".rp-service", "backups", "last-backup"])
        self.deploy()
        self.ok("restore", name)
        found = self.databases()
        self.assertEqual(found["rp"]["rows"], {"rp.empty": 0, "rp.part": 3})
        self.assertEqual(found["rp_previous"]["mark"], found["rp"]["mark"])
        self.assertTrue((self.dir / "archives" / f"{ARCHIVE}.sqlite").exists())

    def test_a_purge_keeps_each_file_in_the_folder_of_the_backups(self):
        self.loaded()
        folder, other = self.dir / "backups", "before-the-change.tar.gz"
        (folder / self.backup()).rename(folder / other)
        (folder / ".new").mkdir()
        text = f"The backups stay in {folder}."
        self.assertIn(text, self.ok("uninstall", "--purge", "--dry-run"))
        self.assertIn(text, self.ok("uninstall", "--purge", "--confirm", PROJECT))
        self.assertEqual((sorted(path.name for path in self.dir.glob("*")), [path.name for path in folder.glob("*")]),
                         ([".rp-service", "backups", "last-backup"], [other]))
        self.deploy()
        self.ok("restore", other)
        self.assertEqual(self.databases()["rp"]["rows"], {"rp.empty": 0, "rp.part": 3})
        (folder / other).unlink()
        (folder / ".new").mkdir()
        self.assertNotIn("The backups stay", self.ok("uninstall", "--purge", "--confirm", PROJECT))
        self.assertFalse(self.dir.exists())

    def test_a_failed_update_keeps_the_time_of_the_backup_timer(self):
        self.deploy()
        self.ok("timer", "on", "backup")
        settings, unit = self.config.read_text(), self.units / "perodua-rp-backup.timer"
        for saved in ("01:00", "04:10"):
            with self.subTest(saved=saved):
                self.config.write_text(settings + f"RP_BACKUP_TIME={saved}\n")
                self.deploy("update")
                before = unit.read_text()
                self.assertIn(f"OnCalendar=*-*-* {saved}:00 Asia/Kuala_Lumpur\n", before)
                self.config.write_text(settings + "RP_BACKUP_TIME=03:30\n")
                self.set_state(up=[1, 0])
                self.assertIn("The last good release runs again", self.refused(1, "update", "--config", self.config, "--release", self.release))
                self.assertEqual(unit.read_text(), before)

    def test_the_timer_of_the_backup_repeats_only_a_missing_one(self):
        self.loaded()
        self.ok("backup", "--timer")
        self.assertIn("The last good backup ended", self.ok("backup", "--timer"))
        self.assertEqual((len(self.names()), self.actions("exec")), (1, []))
        held = self.hold(self.lock)
        file = self.dir / "last-backup"
        file.write_text(re.sub(r"(?m)^GOOD=.*$", "GOOD=2020-01-01 00:00:00 +0800", file.read_text()))
        self.assertIn("runs for a long time. The backup did not start", self.refused(3, "backup", "--timer", PERODUA_RP_TIMER_WAIT="1"))
        self.assertEqual((self.record("last-backup")["RESULT"], self.record("last-backup")["GOOD"]), ("skipped", "2020-01-01 00:00:00 +0800"))
        held.close()

    @unittest.skipUnless(IN_CONTAINER and not SYSTEMD.is_dir(), "needs a container without systemd")
    def test_the_timer_of_the_backup_is_off_by_default(self):
        self.systemd()
        refresh, keys, backup = (f"perodua-rp-{name}.timer" for name in ("refresh", "keys", "backup"))
        self.deploy()
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", refresh, keys], ["restart", refresh, keys]])
        self.assertFalse((self.units / backup).exists())
        self.assertIn(f"Timer:    {backup}: off, the default\n", self.ok("status"))
        before = self.files()
        self.assertIn(f"DRY-RUN: timer on would switch the timer {backup} on", self.ok("timer", "on", "backup", "--dry-run"))
        self.assertEqual((self.files(), self.systemctl()), (before, []))
        self.assertIn(f"The timer {backup} is on: at 01:00 KL, and at 03:00 KL", self.ok("timer", "on", "backup"))
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--now", "--quiet", backup]])
        self.assertIn("OnCalendar=*-*-* 01:00:00 Asia/Kuala_Lumpur\nOnCalendar=*-*-* 03:00:00 Asia/Kuala_Lumpur\nPersistent=true\n",
                      (self.units / backup).read_text())
        self.assertIn(f"ExecStart=/bin/bash {self.dir}/rp-service.sh backup --timer --dir {self.dir}\nSuccessExitStatus=3\n",
                      (self.units / "perodua-rp-backup.service").read_text())
        self.assertIn(f"Timer:    {backup}: active, next run ", self.ok("status"))
        self.assertIn("back up at 01:00 KL", self.deploy("update", "--dry-run"))
        self.deploy("update")
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", refresh, keys, backup], ["restart", refresh, keys, backup]])
        self.ok("timer", "off")
        self.deploy("update")
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", keys, backup], ["restart", keys, backup]])
        self.ok("stop")
        self.assertEqual(self.systemctl(), [["disable", "--now", "--quiet", refresh, keys, backup]])
        self.assertIn("The choice is saved, and update starts the timer", self.ok("timer", "on", "backup"))
        self.assertEqual(self.systemctl(), [])
        self.deploy("update")
        self.assertIn(f"The timer {backup} is off, also after an update", self.ok("timer", "off", "backup"))
        self.assertEqual(self.systemctl(), [["disable", "--now", "--quiet", backup], ["clean", "--what=state", backup], ["daemon-reload"]])
        self.assertEqual(sorted(path.name for path in self.units.iterdir()), sorted(UNITS))
        self.deploy("update")
        self.assertEqual(self.systemctl(), [["daemon-reload"], ["enable", "--quiet", keys], ["restart", keys]])
        self.ok("timer", "on", "backup")
        self.ok("uninstall", "--confirm", PROJECT)
        self.assertIn(["clean", "--what=state", refresh, backup], self.systemctl())

    def test_the_settings_of_the_backup(self):
        self.config.write_text(self.config.read_text() + "RP_BACKUP_KEEP=30\n")
        self.deploy()
        self.assertEqual([line for line in (self.dir / "rp-service.env").read_text().splitlines() if "BACKUP" in line], ["RP_BACKUP_KEEP=30"])
        self.ok("update", "--release", self.release)
        self.assertIn("RP_BACKUP_KEEP=30\n", (self.dir / "rp-service.env").read_text())
        for line, message in (("RP_BACKUP_KEEP=0", "a number of files, 1-365"), ("RP_BACKUP_KEEP=366", "a number of files, 1-365"),
                              ("RP_BACKUP_TIME=1:00", "a time such as 02:30")):
            with self.subTest(line=line):
                self.config.write_text(line + "\n")
                self.assertIn(message, self.refused(1, "update", "--config", self.config, "--release", self.release))

    def test_no_backup_shows_the_password_of_the_app(self):
        self.loaded()
        logs = [self.log.read_text()]
        name = self.backup()
        logs.append(self.log.read_text())
        self.ok("restore", name)
        logs.append(self.log.read_text())
        for text in self.outputs + logs:
            self.assertNotIn(PASSWORD, text)
        for path in self.unpack(name).rglob("*"):
            if path.is_file():
                self.assertNotIn(PASSWORD.encode(), path.read_bytes())


if __name__ == "__main__":
    unittest.main()
