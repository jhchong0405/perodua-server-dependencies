import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT, SOURCE, CUT = SCRIPTS / "rp-day.sh", SCRIPTS / "rp-day", SCRIPTS / "rp-cut"
PROJECT, SECOND = "perodua-rp", "perodua-rp-uat"
COMMIT = "a1" * 20
ADDRESS = "https://rp.example.com/rp"
DAY = "2027-01-05"
NOW = f"{DAY}T17:00:00+08:00"
SENDS = "The owner said yes to the sends"
SETTINGS = {
    "RP_HOST": "rp.example.com", "RP_PREFIX": "/rp", "RP_PORT": "18762", "RP_SOURCE_DATABASE": "demo", "RP_REFRESH_TIME": "02:30",
    "RP_REFRESH_LIMIT": "60", "RP_FREE_DISK": "1m", "RP_REFRESH_MEMORY": "64m", "RP_WORKER": "on", "RP_WOM_ENDPOINT": "https://wom.example.com/api",
    "RP_POWER_RANGE": "500-599", "RP_BATCH_RANGE": "70-79",
}
BACKUP = {"step": "backup", "text": "Make a backup of both databases now. Then run the same command with --backups FILE", "until": "backups"}
SHELL = ("In the shell of Odoo: RP_BACK_STEP={} RP_BACK_FILE=/reports/days/{} RP_BACK_REPORT=<report> RP_BACK_APPLY=yes odoo shell -d demo"
         " < tools/odoo_exit/odoo_back.py. Then run the same command with --odoo-report <report>")
HOLD = {"step": "hold", "text": SHELL.format("B5.hold", "B5-back.json"), "until": "odoo-report", "report": "B5.hold"}
RELEASE = {"step": "release", "text": SHELL.format("B5.release", "B5-release.json"), "until": "odoo-report", "report": "B5.release"}
SERIES = {"step": "numbers", "until": "series", "text": "Odoo has no counter for 1 number series of RP, or a counter of another form: spn. In the shell of Odoo:"
          " env['perodua.number.block']._perodua_take_back([{'series': 'spn', 'warehouse_id': None, 'next': 5}]), then env.cr.commit(). Then run the same command again."}
NAMES = {"step": "audit", "until": "names", "text": "Run tools/odoo_exit/odoo_audit.py in the shell of Odoo with RP_RIGHTS_FILE. Then run the same command with --names FILE"}
ROLES = {"step": "rights", "until": "role-file", "text": "Run the text of python3 -m tools.odoo_exit.role_rights --script in the shell of Odoo."
         " Then run the same command with --role-file FILE"}
DOOR = {"step": "door", "until": "door", "text": "Let the web tier send /perodua/api/v1/ to RP. Then run the same command with --door and the words of the person who did it"}
UNDONE, STANDS = {"step": "load", "fail": "undone"}, {"step": "senders", "fail": "stands"}
SHOWN = {"step": "look", "fail": "shown"}
WORLD = {
    "go": [], "back": [], "open": False, "command": None, "owner": "pages", "stop": "", "apps": [], "of_rp": 0, "size": 1000, "rights": 0, "targets": 0,
    "owners": {"forecast": "rp", "mvp": "pages"}, "background_fails": 0, "answers": "401", "slow": 0, "dump_fails": 0, "busy": 0,
    "said": {}, "runs": 0, "shown": False, "of_rp_later": 0, "plans": 3, "plans_fail": 0, "backup_fails": 0, "dies_after": 0,
}
FAKE = r'''
import contextlib, fcntl, gzip, io, json, os, re, shlex, signal, sys, time
from datetime import datetime, timedelta
from pathlib import Path

PLACE, RP = Path(os.environ["FAKE_PLACE"]), Path(os.environ["FAKE_RP"])
ROOT, NOW = PLACE / "fs", datetime.fromisoformat(os.environ["TEST_NOW"])
name, args = Path(sys.argv[0]).name, sys.argv[1:]
with open(PLACE / "called", "a") as called:
    called.write(json.dumps({"name": name, "args": args}) + "\n")
WORLD = PLACE / "world.json"


def world(**changes):
    found = json.loads(WORLD.read_text())
    if changes:
        WORLD.write_text(json.dumps({**found, **changes}))
    return found


def note(text, file="log"):
    with open(PLACE / file, "a") as log:
        log.write(text + "\n")


def wrong(text):
    note(text, "violations")


def held(path):
    if not path.exists():
        return False
    with open(path, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def settings(**changes):
    file = RP / "rp-service.env"
    found = dict(line.split("=", 1) for line in file.read_text().splitlines())
    if changes:
        found.update(changes)
        file.write_text("".join(f"{key}={value}\n" for key, value in found.items()))
    return found


def out(text, code=0):
    print(text)
    sys.exit(code)


def stop(text, code):
    print(text, file=sys.stderr)
    sys.exit(code)


def tell(names, command=None, result="running"):
    found, name = world(), "+".join(names)
    if command:
        world(runs=found["runs"] + 1, said={**found["said"], name: f"{command} {name} of 2027-01-05T09:{found['runs']:02}:00+00:00: {result}"})
    else:
        world(said={**found["said"], name: found["said"][name].rpartition(": ")[0] + f": {result}"})


def day_switch(words):
    command, rest = words[0], words[1:]
    names = [word for word in rest if not word.startswith("--")]
    options = dict(word[2:].partition("=")[::2] for word in rest if word.startswith("--"))
    apply = "apply" in options
    found = world()
    note(" ".join(["day", command, *names, *(["--apply"] if apply else [])]))
    if command in ("check", "go", "back"):
        (PLACE / "words.json").write_text(json.dumps(words))
    if apply:
        for lock in ("grey-oracle.lock", "uat.lock"):
            if not held(ROOT / "root" / lock):
                wrong(f"nobody holds {lock} during {command}")
        if command != "abort" and not (RP / "refresh-timer-off").exists():
            wrong(f"the nightly load is on during {command}")
        if "--with-roll-lock" not in args:
            wrong("the day does not know the roll lock")
    if command == "days":
        print("A1   pages  NCR and Storage Zones. Domains: ncr, zones. After: -")
        out("B1   rp     Goods in. Domains: mvp, zones, goodsin. After: A1, A3, A4, forecast")
    if command == "open":
        for name in names or ("B1", "B2"):
            count = found["of_rp" if name == "B1" else "of_rp_later"]
            print(json.dumps({"day": name, "domain": "mvp", "of_odoo": {"document": 2}, "numbers": {}, "of_rp": {"document": count} if count else {}, "moves": 0, "stays": 2}))
            print(json.dumps({"day": name, "jobs_that_odoo_still_runs": []}))
        out("Open documents of Odoo: 2. A deletion waits until this number is 0.", 1)
    if command == "status":
        out(found["said"].get("+".join(names), f"{'+'.join(names)}: no command ran yet") + "\nClosed time: none")
    if command == "abort":
        if not found["open"]:
            stop("STOP: No day is open here.", 4)
        if found["shown"]:
            stop(f"STOP: People can work on these pages already. Run back {' '.join(names)}.", 4)
        if not apply:
            out("DRY RUN of abort. Nothing was changed. --apply does it")
        if found["owner"] == "rp":
            out("RP owns the domains already. The day does not go back by itself", 1)
        world(open=False)
        tell(names, result="undone")
        out("The day did not take place. Odoo works as before. Cause: abort")
    if command in ("check", "go") and not (apply and found["open"]):
        if options.get("address") != "https://rp.example.com/rp" or "rights" not in options:
            out("STOP rights   Give the report of tools.odoo_exit.page_rights with --rights FILE.", 4)
        if not reports(options["rights"]).exists():
            wrong("the file of the rights is not there")
        if found["stop"]:
            print(f"STOP owners   {found['stop']}")
            out("Result: STOP. Not ready: owners", 4)
        if found["owner"] == "rp" and names[0].startswith("B"):
            print("STOP owners   RP owns mvp already")
            out("Result: STOP. Not ready: owners", 4)
        print("GO   release  2 pages")
        if not apply:
            out("Result: GO")
    if command == "back" and not apply:
        if found["owner"] != "rp" and not found["open"]:
            stop("STOP: This day does not own mvp. There is nothing to bring back.", 4)
        out("DRY RUN of back B1. Nothing was changed. --apply does it")
    if found["slow"]:
        print("load: starts. Wanted: all rows are equal", flush=True)
        if found["slow"] == "stop":
            world(slow=0, open=True)
            os.kill(int((ROOT / "run/lock/perodua-rp-cut-perodua-rp.lock").read_text()), signal.SIGTERM)
        time.sleep(60)
    if not found["open"] or not found["said"].get("+".join(names), "").startswith(f"{command} "):
        tell(names, command)
    world(open=True)
    walk(command, options, names)


def reports(path):
    return RP / "reports" / Path(path).relative_to("/reports")


def walk(command, options, names):
    queue = world()[command]
    while queue:
        item = queue[0]
        if "fail" in item:
            world(**{command: queue[1:], "open": item["fail"] != "undone", "owner": "rp" if item["fail"] == "stands" else world()["owner"], "shown": item["fail"] == "shown"})
            tell(names, result="undone" if item["fail"] == "undone" else "failed")
            out(f"FAILED {item['step']}: made by the test", 1)
        if not served(item, options):
            tell(names, result="waits")
            print(f"{item['step']}: starts. Wanted: something")
            out(f"{item['step']}: {item['text']}", 5)
        queue = queue[1:]
        world(**{command: queue})
        print(f"{item['step']}: done after 1.0 s. found")
    world(open=False, shown=False, owner="rp" if command == "go" else "pages")
    tell(names, result="done")
    if world()["dies_after"]:
        world(dies_after=0)
        out("The container was stopped", 137)
    out(f"{command} is done. Closed time: 1500 s")


def served(item, options):
    if "types" in item:
        world(plans=item["types"])
        return True
    if item["until"] == "series":
        return "series" in world()["apps"]
    if item["until"] not in options:
        return False
    if item["until"] == "odoo-report":
        return json.loads(reports(options["odoo-report"]).read_text())["step"] == item["report"]
    if item["until"] == "backups":
        lines = dict(line.split("=", 1) for line in reports(options["backups"]).read_text().splitlines())
        if sorted(lines) != ["ODOO_NAME", "ODOO_SIZE", "ODOO_TIME", "RP_NAME", "RP_SIZE", "RP_TIME"]:
            wrong(f"the file of the backups has the lines {sorted(lines)}")
        for side, start in (("ODOO", "demo"), ("RP", "rp")):
            if not Path(lines[f"{side}_NAME"]).name.startswith(start) or not int(lines[f"{side}_SIZE"]) or not datetime.fromisoformat(lines[f"{side}_TIME"]).tzinfo:
                wrong(f"the lines of {side} are wrong")
    return True


def kit():
    words, rest = [], list(args)
    more = rest[rest.index("--") + 1:] if "--" in rest else []
    rest = rest[:rest.index("--")] if "--" in rest else rest
    while rest:
        word = rest.pop(0)
        if word in ("--project", "--dir"):
            if rest.pop(0) not in ("perodua-rp", str(RP)):
                wrong(f"the command has another place: {args}")
        elif not word.startswith("--"):
            words.append(word)
    found, dry = world(), "--dry-run" in args
    if words[:2] == ["tool", "day"]:
        if found["busy"]:
            world(busy=found["busy"] - 1)
            stop("BUSY: Another rp-service.sh command runs now", 3)
        return day_switch(more)
    if words[:2] == ["tool", "day-file"]:
        source, place = Path(words[3]), RP / "reports/day-files" / words[2]
        if not source.exists():
            stop(f"ERROR: Cannot read {source}. Nothing was changed.", 1)
        place.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            place.mkdir(exist_ok=True)
        else:
            place.write_bytes(source.read_bytes())
        out(f"/reports/day-files/{words[2]}")
    if words[:2] == ["tool", "rights"]:
        given = json.loads(Path(words[2]).read_text())
        if given["database"] != "demo":
            wrong("the rights are of another database")
        if os.stat(words[2]).st_mode & 0o077:
            wrong("others can read the rights")
        (RP / "reports/day-files").mkdir(exist_ok=True)
        (RP / "reports/day-files/rights.json").write_text("{}")
        out(f"Differences: {found['rights']}", found["rights"])
    if words[:2] == ["tool", "targets"]:
        if words[2:] != ["B1", "check"] and words[2:] != ["B5", "check"] and words[2:] != ["B6", "check"]:
            wrong(f"the targets are asked with {words}")
        if found["targets"]:
            stop("ERROR: The adapter 0.141.0 does not let RP write to: power_asn.\nWrite the list with: sudo bash rp-service.sh tool targets B1.", found["targets"])
        out("RP may write to: svcpart_mvp.")
    if words[:2] == ["tool", "typed-plans"]:
        note("typed-plans")
        if found["plans_fail"]:
            stop("ERROR: RP does not give the rows of its MVPs", 1)
        digest, name = f"d{found['plans']}", f"typed-plans-{found['plans']}.jsonl.gz"
        if digest not in words[2:]:
            (RP / "reports/day-files").mkdir(exist_ok=True)
            with gzip.open(RP / "reports/day-files" / name, "wt") as file:
                file.write('mvp_line {"adjustment": 5}\n' * found["plans"])
        out(json.dumps({"file": None if digest in words[2:] else f"/reports/day-files/{name}", "rows": found["plans"], "digest": digest, "tables": {}, "absent": found.get("absent", [])}))
    if words[:2] == ["tool", "gateway"]:
        out("Odoo takes the saved key of rp-forecast and refuses a wrong key.")
    if words == ["tool", "sql", "owner"]:
        out(json.dumps({name: {"owner": owner, "since": None} for name, owner in found["owners"].items()}))
    if words[0] == "background":
        names = words[2:]
        if dry:
            out(f"DRY-RUN: background would switch these containers {words[1]}: {' '.join(names)}. Nothing was changed.")
        note(" ".join(words))
        if found["background_fails"] == 1:
            stop("ERROR: These containers do not start (log above)", 1)
        settings(**{f"RP_{name.upper()}": words[1] for name in names})
        if found["background_fails"] == "stop":
            world(background_fails=0)
            os.kill(int((ROOT / "run/lock/perodua-rp-cut-perodua-rp.lock").read_text()), signal.SIGTERM)
            time.sleep(60)
        out(f"These containers are {words[1]} now: {' '.join(names)}. The choice stays after an update.")
    if words[0] == "timer":
        note(" ".join(words))
        file = RP / {"refresh": "refresh-timer-off", "alarms": "alarms-timer-on"}[words[2]]
        if (words[1] == "off") == (words[2] == "refresh"):
            file.write_text("")
        else:
            file.unlink(missing_ok=True)
        return None
    if words[0] == "backup":
        note("backup")
        if found["backup_fails"]:
            stop("ERROR: The disk is full", 1)
        if "--with-roll-lock" not in args:
            wrong("the backup does not know the roll lock")
        (RP / "backups/perodua-rp-new.tar.gz").write_text("the backup")
        (RP / "last-backup").write_text(f"RESULT=done\nGOOD={NOW:%Y-%m-%d %H:%M:%S %z}\nFILE=perodua-rp-new.tar.gz\n")
        return None
    if words[0] == "status":
        found = settings()
        shown = {"Jobs": "RP_JOBS", "Timed": "RP_TIMED", "People": "RP_WOM_PEOPLE"}
        print("Worker:   on, running since 2027-01-04T09:00:00Z\nGateway key: there")
        out("\n".join(f"{title + ':':<10}{found.get(key, 'off')}" for title, key in shown.items()))
    return wrong(f"fake rp-service: {args}")


class Blocks:
    def _perodua_take_back(self, rows):
        note(f"take back {json.dumps(rows)}", "taken")


class Shell(dict):
    class cr:
        dbname = "demo"
        commit = staticmethod(lambda: note("commit", "taken"))

    def __missing__(self, name):
        return {"perodua.number.block": Blocks()}[name]


def app():
    command = args[args.index("odoo") + 1:]
    if command[0] == "pg_restore":
        out("1; 0 1 TABLE DATA public ir_module_module odoo" if sys.stdin.read() == "PGDMP" else "")
    if "psql" in command[-1]:
        out(f"a line of the entry point\ndemo {world()['size']}")
    if "pg_dump" in command[-1]:
        if "driver: none" not in Path(args[[place for place, word in enumerate(args) if word == "--file"][1] + 1]).read_text():
            wrong("Docker keeps the dump in a log")
        note("dump")
        if world()["dump_fails"]:
            stop("pg_dump: error: no answer", 1)
        sys.stdout.write("PGDMP")
        return None
    asked = json.loads(next(word for word in args if word.startswith("RP_CUT=")).partition("=")[2])
    if "odoo shell" not in command[-1] or asked["database"] != "demo":
        wrong(f"the App got {command}")
    note(f"app {asked['action']}")
    world(apps=[*world()["apps"], asked["action"]])
    text = sys.stdin.read()
    print("a line of the entry point")
    exec(compile(text, "stdin", "exec"), {"env": Shell(), "__name__": "builtins"})


PROGRAMS = {
    "tools.odoo_exit.page_rights": "import json, os\nif __name__ == '__main__':\n    open(os.environ['RP_RIGHTS_FILE'], 'w').write(json.dumps({'database': env.cr.dbname}))\n",
    "tools.odoo_exit.role_rights": "import os\nopen(os.environ['RP_RIGHTS_FILE'], 'w').write('{\"roles\": []}')\n",
}
SOURCES = {
    "odoo_back": """import json, os
given = json.load(open(os.environ["RP_BACK_FILE"]))
json.dump({"step": os.environ["RP_BACK_STEP"], "applied": os.environ["RP_BACK_APPLY"] == "yes", "digest": given["digest"]}, open(os.environ["RP_BACK_REPORT"], "w"))
""",
    "odoo_audit": """import os
from tools.odoo_exit.odoo_rights import PLACE
open(os.environ[PLACE], "w").write('{"names": []}')
""",
    "odoo_rights": 'PLACE = "RP_RIGHTS_FILE"\n',
}


def docker():
    if args[0] == "compose":
        return app()
    if args[0] == "ps":
        print("app1 demo-project")
    elif args[0] == "info":
        print("/")
    elif args[0] == "run":
        if args[args.index("--network") + 1] != "none" or "registry.example/refresh:v1" not in args:
            wrong(f"the script for Odoo comes from {args}")
        rest = args[args.index("registry.example/refresh:v1") + 1:]
        print(PROGRAMS[rest[1]] if rest[0] == "-m" else json.dumps({name: SOURCES[name] for name in rest[2:]}))
    elif args[0] != "rm":
        sys.exit(f"fake docker: {args}")


{"docker": docker, "curl": lambda: print(world()["answers"], end=""), "rp-service": kit, "systemctl": lambda: print("active")}[name]()
'''
DRIVER = r'''
import os, sys, time
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [os.environ["TEST_CUT"], os.environ["TEST_SOURCE"]]
import calls
import day
import rules

calls.ROOT, calls.PAUSE, calls.GRACE = Path(os.environ["FAKE_PLACE"]) / "fs", 0.01, 5
base, begun, speed = datetime.fromisoformat(os.environ["TEST_NOW"]), time.monotonic(), float(os.environ["TEST_SPEED"])
rules.now = lambda: base + timedelta(seconds=(time.monotonic() - begun) * speed)
sys.exit(day.main(sys.argv[1:]))
'''


class DayCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fs, self.rp, self.place = self.tmp / "fs", self.tmp / "opt" / PROJECT, self.tmp / "days"
        for folder in (self.fs / "root", self.fs / "run/lock", self.fs / "proc", self.rp / "reports/days", self.rp / "backups", self.tmp / "bin"):
            folder.mkdir(parents=True)
        for name in ("docker", "curl", "systemctl", "rp-service"):
            file = self.tmp / "bin" / name
            file.write_text(f"#!{sys.executable} -B\n{FAKE}")
            file.chmod(0o755)
        (self.tmp / "driver.py").write_text(DRIVER)
        (self.rp / "rp-service.sh").write_text(f'exec "{self.tmp}/bin/rp-service" "$@"\n')
        (self.rp / "release.env").write_text(f"RP_COMMIT={COMMIT}\nRP_REFRESH_IMAGE=registry.example/refresh:v1\n")
        (self.fs / "proc/meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable:    8000000 kB\n")
        (self.rp / "backup-timer-on").write_text("")
        good = datetime.fromisoformat(NOW) - timedelta(hours=10)
        (self.rp / "last-backup").write_text(f"RESULT=done\nGOOD={good:%Y-%m-%d %H:%M:%S %z}\nFILE=old.tar.gz\n")
        first = datetime.fromisoformat(NOW).astimezone(timezone.utc) - timedelta(hours=14)
        steps = [{"time": (first + timedelta(seconds=seconds)).isoformat(), "seconds": taken} for seconds, taken in ((40, 40.0), (840, 800.0))]
        self.steps = steps
        self.loaded(mvp="loaded", ncr="kept")
        for name in ("B5-back.json", "B5-release.json"):
            (self.rp / "reports/days" / name).write_text(json.dumps({"digest": "d1", "text": "a 'word' and \\ a line\n"}))
        self.set(**WORLD)
        self.settings()

    def loaded(self, name="last.json", state="swapped", **sets):
        domains = {key: {"state": value} for key, value in sets.items()}
        (self.rp / "reports" / name).write_text(json.dumps({"state": state, "steps": self.steps, "documents": {"domains": domains}}))

    def settings(self, **changes):
        values = {**SETTINGS, "RP_APP_DIR": str(self.tmp / "app"), **changes}
        (self.rp / "rp-service.env").write_text("".join(f"{key}={value}\n" for key, value in values.items() if value is not None))

    def shown_settings(self):
        return dict(line.split("=", 1) for line in (self.rp / "rp-service.env").read_text().splitlines())

    def world(self):
        return json.loads((self.tmp / "world.json").read_text())

    def set(self, **values):
        found = self.world() if (self.tmp / "world.json").exists() else {}
        (self.tmp / "world.json").write_text(json.dumps({**found, **values}))

    def command(self, *words, now=NOW, speed=1):
        self.environment = dict(
            os.environ, PATH=f"{self.tmp}/bin:{os.environ['PATH']}", FAKE_PLACE=str(self.tmp), FAKE_RP=str(self.rp), TEST_NOW=now, TEST_SPEED=str(speed),
            TEST_SOURCE=str(SOURCE), TEST_CUT=str(CUT))
        place = words.index("--") if "--" in words else len(words)
        places = ("--project", PROJECT, "--dir", self.place, "--rp-dir", self.rp)
        return [sys.executable, "-B", str(self.tmp / "driver.py"), *map(str, (*words[:place], *places, *words[place:]))]

    def run_day(self, *words, code=0, **options):
        (self.tmp / "log").write_text("")
        command = self.command(*words, **options)
        result = subprocess.run(command, env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
        text = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, text)
        self.assertNotIn("Traceback", text)
        violations = self.tmp / "violations"
        self.assertEqual(violations.read_text() if violations.exists() else "", "")
        return text

    def log(self):
        return (self.tmp / "log").read_text().splitlines()

    def changes(self):
        reads = {"day days", "day open", "day status", "day check", "app rights"}
        return [line for line in self.log() if line not in reads and not (line.startswith(("day go", "day back", "day abort", "day open", "day status", "day check")) and "--apply" not in line)]

    def words(self):
        return dict(word[2:].partition("=")[::2] for word in json.loads((self.tmp / "words.json").read_text()) if word.startswith("--"))

    def folder(self, day="B1"):
        return self.place / PROJECT / day

    def state(self, day="B1"):
        return json.loads((self.folder(day) / "state.json").read_text())

    def taken(self):
        file = self.tmp / "taken"
        return file.read_text().splitlines() if file.exists() else []

    def hold(self, name):
        file = open(self.fs / name, "a")
        self.addCleanup(file.close)
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return file

    def points(self, text):
        found = {}
        for line in text.splitlines():
            words = line.partition(": ")[2].split(None, 2)
            if words[:1] in (["GO"], ["STOP"]) and len(words) == 3:
                found.setdefault(words[1], (words[0], words[2]))
        return found

    def assert_night_on(self):
        self.assertFalse((self.rp / "refresh-timer-off").exists())


class Files(unittest.TestCase):
    def test_no_new_file_has_a_comment(self):
        for path in (SCRIPT, *SOURCE.glob("*.py")):
            with self.subTest(file=path.name):
                lines = path.read_text().splitlines()
                lines = lines[1:] if lines[0].startswith("#!") else lines
                self.assertEqual([line for line in lines if line.lstrip().startswith("#")], [])

    def test_each_option_is_in_the_usage(self):
        usage = SCRIPT.read_text().split("HELP")[1]
        environment = {**os.environ, "PYTHONPATH": str(CUT)}
        text = subprocess.run([sys.executable, "-B", SOURCE / "day.py", "--help"], env=environment, capture_output=True, text=True, check=True).stdout
        for option in sorted({*re.findall(r"--[a-z][a-z-]+", text)} - {"--help"}):
            with self.subTest(option=option):
                self.assertRegex(usage, rf"{option}\b")

    def test_the_script_asks_nothing(self):
        for path in (SCRIPT, *SOURCE.glob("*.py")):
            with self.subTest(file=path.name):
                self.assertNotRegex(path.read_text(), r"(?m)^\s*read\b|\binput\(")


class Check(DayCase):
    def test_all_points_are_go(self):
        before = self.world()
        text = self.run_day("check", "B1", "--at", "18:00", "--sends", SENDS)
        self.assertEqual(list(self.points(text))[:13],
                         ["state", "service", "worker", "sets", "services", "targets", "backups", "room", "disk", "memory", "night", "roll", "rights"])
        self.assertEqual(self.points(text)["day"][0], "GO")
        self.assertEqual((self.changes(), {**self.world(), "apps": []}), ([], before))
        self.assertEqual(self.words(), {"address": ADDRESS, "power-range": "500-599", "batch-range": "70-79", "sends": SENDS, "rights": "/reports/day-files/rights.json"})
        self.assertIn("Closed time for the users: about 30 minutes", text)
        self.assertRegex(text, r"\nThese pages take no change for about 30 minutes between 18:00 and 18:3[05]: Goods in\.\nSave your work before 18:00\.")
        self.assertIn(f"Next: sudo bash rp-day.sh go B1 --project {PROJECT} --apply --at 18:00. It uses the options of this check for 12 hours", text)
        found = json.loads((self.folder() / "check.json").read_text())
        self.assertEqual((found["result"], found["given"]), ("GO", {"sends": SENDS, "rights": "/reports/day-files/rights.json"}))
        self.assertFalse((self.folder() / "rights-odoo.json").exists())
        self.assertEqual(stat.S_IMODE(self.folder().stat().st_mode), 0o700)

    def test_page_days_go_together_and_need_less(self):
        text = self.run_day("check", "A3", "A1", "--leave-out", "spd-mvp")
        self.assertEqual((json.loads((self.tmp / "words.json").read_text())[:3], self.words()["leave-out"]), (["check", "A1", "A3"], "spd-mvp"))
        self.assertIn("day check A1 A3", self.log())
        self.assertFalse({"targets", "backups", "room"} & self.points(text).keys())
        self.assertIn("After 18:00 the menu opens these pages in RP: NCR and Storage Zones; A3.", text)
        self.assertIn("No page is closed", text)
        self.assertTrue((self.folder("A1+A3") / "check.json").exists())

    def test_each_point_can_stop(self):
        cases = [
            ("service", lambda: self.set(answers="000"), "RP answers 000 in place of 401"),
            ("sets", lambda: self.settings(RP_REFRESH_WITHOUT="stock"), "RP_REFRESH_WITHOUT=stock leaves page sets out, and a day needs all of them. Put RP_REFRESH_WITHOUT= into a file"),
            ("sets", lambda: self.loaded(mvp="loaded", stock="off", export="skipped"), "The last load left the page sets stock export out, and a day needs all of them. Run sudo bash rp-service.sh refresh --project perodua-rp"),
            ("sets", lambda: (self.loaded(state="failed"), self.loaded("last.good.json", stock="off")), "The last load left the page sets stock out"),
            ("sets", self.loaded, "The last load does not name its page sets"),
            ("sets", lambda: [file.unlink() for file in (self.rp / "reports").glob("last*.json")], "There is no report of a good load"),
            ("services", lambda: self.settings(RP_WOM_ENDPOINT=None), "RP_WOM_ENDPOINT is empty"),
            ("targets", lambda: self.set(targets=4), "does not let RP write to: power_asn. Write the list with: sudo bash rp-service.sh tool targets B1"),
            ("backups", (self.rp / "backup-timer-on").unlink, "The daily backup of RP is off"),
            ("room", lambda: self.set(size=10**18), "MB free for the backup of Odoo"),
            ("disk", lambda: self.settings(RP_FREE_DISK="9999999g"), "MB necessary"),
            ("rights", lambda: self.set(rights=4), "The rights of Odoo and RP are different"),
            ("day", lambda: self.set(stop="The owner of mvp is odoo"), "ended with 4: Result: STOP. Not ready: owners"),
        ]
        for name, make, reason in cases:
            with self.subTest(name=name):
                self.set(**WORLD)
                self.settings()
                self.loaded(mvp="loaded")
                (self.rp / "backup-timer-on").write_text("")
                make()
                text = self.run_day("check", "B1", code=4)
                stops = {key for key, (result, _) in self.points(text).items() if result == "STOP"}
                self.assertLessEqual({name}, stops)
                self.assertLessEqual(stops, {name, "day", "owners", "rights"})
                self.assertIn(reason, self.points(text)[name][1])
                self.assertIn("Result: STOP. These points are not ready: ", text)
                self.assertEqual((json.loads((self.folder() / "check.json").read_text())["result"], self.changes()), ("STOP", []))

    def test_a_dry_run_of_the_check_saves_nothing(self):
        self.run_day("check", "B1", "--dry-run")
        self.assertEqual([path.name for path in self.folder().iterdir()], ["calls"])

    def test_files_of_the_operator_go_to_the_program(self):
        given = self.tmp / "looked.txt"
        given.write_text("spd-mvp=Nobody has a document today\n")
        self.run_day("check", "A1", "--looked", given, "--", "--new-option=1")
        self.assertEqual({name: self.words().get(name) for name in ("looked", "new-option")}, {"looked": "/reports/day-files/A1/looked.txt", "new-option": "1"})
        self.assertIn("Cannot read", self.run_day("check", "A1", "--looked", self.tmp / "none", code=1))

    def test_usage(self):
        for words in (("check",), ("check", "X1"), ("go", "B1", "B2"), ("go", "A1", "B1"), ("days", "A1"), ("check", "B1", "--apply"), ("status", "B1", "--sends", "x"),
                      ("go", "B1", "--", "--new=1", "--apply"), ("check", "B1", "--", "--app"), ("back", "B1", "--apply", "--", "--apply"), ("go", "B1", "--apply", "--dry-run"), ("back", "B1", "--at", "18:00"), ("go", "B1", "--sends", " "), ("cut", "B1")):
            with self.subTest(words=words):
                self.run_day(*words, code=2)
                self.assertEqual(self.log(), [])


class Go(DayCase):
    def go(self, *words, code=0, day="B1", **options):
        return self.run_day("go", day, "--sends", SENDS, *words, "--apply", code=code, **options)

    def test_without_apply_nothing_changes(self):
        for words in ((), ("--dry-run",)):
            text = self.run_day("go", "B1", *words)
            self.assertIn("DRY-RUN: go would do these steps. Nothing was changed", text)
            self.assertEqual((self.changes(), (self.folder() / "state.json").exists()), ([], False))
        self.set(stop="The owner of mvp is odoo")
        self.run_day("go", "B1", code=4)
        self.assertEqual(self.changes(), [])

    def test_an_owner_day(self):
        self.set(go=[BACKUP])
        text = self.go()
        self.assertEqual(self.changes(), ["background on changes jobs timed", "timer off refresh", "day go B1 --apply", "dump", "backup", "day go B1 --apply",
                                          "timer on refresh", "backup", "timer on alarms"])
        found = self.state()
        self.assertEqual((found["command"], found["result"], found["facts"]["started"]), ("go", "done", ["changes", "jobs", "timed"]))
        self.assertEqual(self.world()["owner"], "rp")
        dump = Path(found["facts"]["odoo_backup"])
        self.assertEqual((dump.read_text(), dump.parent, stat.S_IMODE(dump.stat().st_mode) & 0o077), ("PGDMP", self.folder() / "backups", 0))
        self.assertIn("These pages take changes again: Goods in.", (self.folder() / "text-for-users.txt").read_text())
        self.assertIn("B1: The day is done", text)
        self.assert_night_on()
        self.assertEqual((self.folder() / "log").read_text().count("starts. Wanted: the nightly load is off"), 1)

    def test_page_days_start_only_the_reader_of_the_changes(self):
        self.run_day("go", "A1", "A3", "--apply")
        self.assertEqual(self.changes(), ["background on changes", "timer off refresh", "day go A1 A3 --apply", "timer on refresh", "timer on alarms"])
        self.assertIn(f"The menu opens these pages in RP now: NCR and Storage Zones; A3. The address is {ADDRESS}/app/", (self.folder("A1+A3") / "text-for-users.txt").read_text())

    def test_containers_that_run_already_do_not_belong_to_the_day(self):
        self.settings(RP_CHANGES="on", RP_JOBS="on")
        self.go()
        self.assertEqual(self.state()["facts"]["started"], ["timed"])
        self.assertIn("background on changes jobs timed", self.changes())

    def test_the_options_of_the_check_go_on(self):
        self.run_day("check", "B1", "--sends", SENDS, "--owner-decision", "The turn of the month is fine")
        self.run_day("go", "B1", "--sends", "Another text of the owner", "--apply")
        self.assertEqual((self.words()["owner-decision"], self.words()["sends"]), ("The turn of the month is fine", "Another text of the owner"))
        self.assertNotIn("app rights", self.log())

    def test_a_check_of_yesterday_gives_no_option(self):
        self.run_day("check", "B1", "--sends", SENDS)
        self.run_day("go", "B1", "--apply", now="2027-01-06T17:00:00+08:00", code=4)
        self.set(**WORLD)
        (self.rp / "last-backup").write_text("RESULT=done\nGOOD=2027-01-06 01:00:00 +0800\nFILE=old.tar.gz\n")
        self.run_day("go", "B1", "--apply", now="2027-01-06T17:00:00+08:00")
        self.assertNotIn("sends", self.words())
        self.assertIn("app rights", self.log())

    def test_a_point_that_is_not_ready_changes_nothing(self):
        self.set(targets=4)
        text = self.go(code=4)
        self.assertIn("The day does not start. These points are not ready: targets. Nothing was changed", text)
        self.assertEqual((self.changes(), (self.folder() / "state.json").exists()), ([], False))

    def test_a_stop_of_the_program_brings_the_containers_back(self):
        self.set(stop="The owner of mvp is odoo")
        text = self.go(code=4)
        self.assertEqual(self.changes(), ["background on changes jobs timed", "timer off refresh", "day go B1 --apply", "background off changes jobs timed", "timer on refresh"])
        self.assertIn("The day did not take place, and Odoo works as before", text)
        self.assertEqual((self.state()["command"], self.state()["result"], self.state()["facts"]["started"]), ("abort", "done", []))
        self.assert_night_on()

    def test_a_day_that_went_back_by_itself(self):
        self.set(go=[UNDONE])
        text = self.go(code=1)
        self.assertIn("The day did not take place", text)
        self.assertEqual({key: self.shown_settings()[key] for key in ("RP_CHANGES", "RP_JOBS", "RP_TIMED")}, dict.fromkeys(("RP_CHANGES", "RP_JOBS", "RP_TIMED"), "off"))
        self.assert_night_on()
        self.go()
        self.assertEqual(self.state()["result"], "done")

    def test_a_day_that_stands_goes_on_with_the_same_command(self):
        self.set(go=[BACKUP, STANDS])
        text = self.go(code=1)
        self.assertIn(f"Correct the cause, then go on with sudo bash rp-day.sh go B1 --project {PROJECT} --apply", text)
        self.assertEqual((self.state()["result"], (self.rp / "refresh-timer-off").exists()), ("failed", True))
        self.assertNotIn("background off changes jobs timed", self.changes())
        self.assertIn("is not at its end", self.run_day("status", "B1"))
        text = self.run_day("go", "B1", "--apply")
        self.assertIn("goes on", text)
        self.assertEqual(self.changes(), ["day go B1 --apply", "timer on refresh", "backup", "timer on alarms"])
        self.assertEqual(self.words()["sends"], SENDS)
        self.assertEqual(self.state()["result"], "done")

    def test_a_container_that_does_not_start_ends_the_day_before_it_begins(self):
        self.set(background_fails=1)
        text = self.go(code=1)
        self.assertIn("These containers do not start", text)
        self.assertNotIn("day go B1 --apply", self.log())

    def test_a_container_that_does_not_run_starts_though_its_setting_says_on(self):
        self.set(background_fails="stop")
        self.go(code=128 + signal.SIGTERM)
        self.assertEqual({self.shown_settings()[name] for name in ("RP_CHANGES", "RP_JOBS", "RP_TIMED")}, {"on"})
        self.go()
        self.assertEqual(self.changes()[0], "background on changes jobs timed")
        self.assertEqual(self.state()["facts"]["started"], ["changes", "jobs", "timed"])

    def test_the_users_of_wom_start_though_the_setting_says_on(self):
        self.settings(RP_WOM_PEOPLE="on")
        self.go(day="B6")
        self.assertIn("background on wom_people", self.changes())
        self.assertNotIn("wom_people", self.state("B6")["facts"]["started"])

    def test_the_check_of_the_last_day_asks_for_the_users_of_wom(self):
        self.assertIn("changes jobs timed wom_people", self.points(self.run_day("check", "B6"))["services"][1])
        self.assertNotIn("wom_people", self.points(self.run_day("check", "B5"))["services"][1])

    def test_a_day_that_is_done_does_not_start_again(self):
        self.go()
        text = self.go(code=1)
        self.assertIn(f"The day B1 is done: RP owns its data. Nothing was changed. To bring it back: sudo bash rp-day.sh back B1 --project {PROJECT} --apply", text)
        self.assertEqual((self.changes(), self.state()["command"], self.state()["result"]), ([], "go", "done"))

    def test_a_day_that_came_to_its_end_without_its_answer_goes_on(self):
        self.set(dies_after=1)
        text = self.go(code=1)
        self.assertIn("The day stops at the step day", text)
        self.assertEqual(self.changes(), ["background on changes jobs timed", "timer off refresh", "day go B1 --apply"])
        text = self.go()
        self.assertIn("the program of the day came to its end before", text)
        self.assertEqual(self.changes(), ["timer on refresh", "backup", "timer on alarms"])
        self.assertEqual(self.state()["result"], "done")

    def test_a_page_day_that_people_use_keeps_its_containers(self):
        self.set(go=[SHOWN])
        text = self.run_day("go", "A1", "--apply", code=1)
        self.assertIn("The day stops at the step day", text)
        self.assertNotIn("The day did not take place", text)
        self.assertNotIn("background off changes", self.changes())
        self.assertEqual((self.state("A1")["command"], self.state("A1")["result"]), ("go", "failed"))

    def test_a_second_go_of_page_days_that_is_refused_stops_nothing(self):
        self.run_day("go", "A1", "--apply")
        self.set(stop="A page is closed")
        self.assertIn("The day did not take place", self.run_day("go", "A1", "--apply", code=4))
        self.assertFalse([line for line in self.changes() if line.startswith("background off")])
        self.assertEqual(self.state("A1")["facts"]["started"], ["changes"])
        self.set(stop="", owners={"forecast": "rp", "ncr": "odoo"})
        self.run_day("back", "A1", "--apply")
        self.assertIn("background off changes", self.changes())

    def test_a_backup_that_fails_leaves_the_day_open(self):
        self.set(go=[BACKUP], dump_fails=1)
        text = self.go(code=1)
        self.assertIn("The backup of demo ended with 1: pg_dump: error: no answer", text)
        self.assertEqual((self.state()["result"], list((self.folder() / "backups").glob("*.dump"))), ("failed", []))
        self.set(dump_fails=0)
        self.go()
        self.assertEqual(self.state()["result"], "done")

    def test_only_a_person_can_do_this(self):
        self.set(go=[DOOR])
        text = self.go(code=5, day="B6")
        self.assertIn("A person does this: door: Let the web tier send /perodua/api/v1/ to RP.", text)
        self.assertEqual((self.state("B6")["result"], self.state("B6")["steps"]["day"]["state"]), ("stopped", "waits"))
        self.assertNotIn("FAILED", text)
        self.go("--door", "Release moved it at 17:20", day="B6")
        self.assertEqual(self.words()["door"], "Release moved it at 17:20")

    def test_the_last_day_leaves_the_nightly_load_off_and_sends_the_users(self):
        self.set(go=[NAMES, ROLES, BACKUP])
        text = self.go(day="B6")
        self.assertEqual(self.changes(), ["background on changes jobs timed", "timer off refresh", "day go B6 --apply", "app names", "day go B6 --apply", "app roles", "day go B6 --apply",
                                          "dump", "backup", "day go B6 --apply", "background on wom_people", "backup", "timer on alarms"])
        self.assertEqual({name: self.words()[name] for name in ("names", "role-file", "backups")},
                         {"names": "/reports/day-files/B6/names.json", "role-file": "/reports/day-files/B6/role-file.json", "backups": "/reports/day-files/B6/backups.txt"})
        self.assertTrue((self.rp / "refresh-timer-off").exists())
        self.assertIn("This script does not start the sign-in site of RP and sign_out_sender", text)

    def test_a_wait_that_comes_again_is_for_a_person(self):
        self.set(go=[{**NAMES, "until": "never"}])
        text = self.go(code=5, day="B6")
        self.assertEqual(self.log().count("app names"), 1)
        self.assertIn("A person does this: audit: Run tools/odoo_exit/odoo_audit.py", text)

    def test_the_start_time(self):
        text = self.go("--at", "17:20", speed=2000)
        self.assertIn("The users know the start time 17:20. The day waits for it", text)
        self.set(**WORLD)
        self.assertIn("is over, or it is more than 12 hours away", self.go("--at", "16:00", code=1))

    def test_the_locks(self):
        self.hold("run/lock/perodua-rp-cut-perodua-rp.lock").write("4242\n")
        text = self.go(code=3)
        self.assertIn("BUSY: another rp-day.sh or rp-cut.sh runs for perodua-rp. Nothing was changed.", text)
        self.assertEqual(self.log(), [])

    def test_a_roll_stops_the_start(self):
        self.hold("root/uat.lock")
        self.assertIn("These points are not ready: roll", self.go(code=4))
        self.assertEqual(self.changes(), [])

    def test_a_busy_service_is_asked_again(self):
        self.set(busy=2)
        self.go()
        self.set(busy=1000)
        self.assertIn("BUSY: ", self.run_day("open", "B1", code=3))

    def test_a_signal_stops_at_a_safe_point(self):
        self.set(slow="stop")
        text = self.go(code=128 + signal.SIGTERM)
        self.assertIn(f"Stopped by a signal. Run sudo bash rp-day.sh go B1 --project {PROJECT} --apply: it goes on at the right step", text)
        self.assertEqual(self.state()["result"], "stopped")
        self.go()
        self.assertEqual(self.state()["result"], "done")

    def test_status_beside_a_running_day(self):
        self.set(slow=1)
        command = self.command("go", "B1", "--sends", SENDS, "--apply")
        running = subprocess.Popen(command, env=self.environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(running.wait, 30)
        self.addCleanup(running.terminate)
        progress = self.folder() / "calls/day.out"
        for _ in range(300):
            if progress.exists() and "load: starts" in progress.read_text():
                break
            time.sleep(0.1)
        text = self.run_day("status", "B1")
        self.assertIn("runs now. The last lines of the program of the day:", text)
        self.assertIn("load: starts. Wanted: all rows are equal", text)
        self.assertNotIn("day status B1", self.log())


class Back(DayCase):
    def done(self, day="B1", **values):
        self.run_day("go", day, "--sends", SENDS, "--apply")
        self.set(**values)

    def test_without_apply_nothing_changes(self):
        self.done()
        text = self.run_day("back", "B1")
        self.assertIn("DRY-RUN: back would do these steps. Nothing was changed", text)
        self.assertIn("These pages take no change for some minutes: Goods in. Save your work now.", text)
        self.assertEqual((self.changes(), self.state()["command"]), ([], "go"))

    def test_the_way_back_stops_the_containers_of_the_day(self):
        self.done()
        self.run_day("back", "B1", "--apply")
        self.assertEqual(self.changes(), ["typed-plans", "timer off refresh", "day back B1 --apply", "typed-plans", "background off jobs timed", "timer on refresh", "backup"])
        self.assertEqual((self.state()["command"], self.state()["result"], self.state()["facts"]["started"]), ("back", "done", ["changes"]))
        self.assert_night_on()

    def test_the_reader_of_the_changes_stops_with_the_last_page_day(self):
        self.run_day("go", "A1", "--apply")
        self.set(owners={"forecast": "rp", "ncr": "odoo"}, owner="rp")
        self.run_day("back", "A1", "--apply")
        self.assertIn("background off changes", self.changes())

    def test_documents_of_rp_keep_their_containers(self):
        self.done(of_rp=3)
        text = self.run_day("back", "B1", "--apply")
        self.assertIn("stay on: RP finishes 3 documents of its own. To stop them later: sudo bash rp-service.sh background off changes jobs timed --project perodua-rp", text)
        self.assertFalse([line for line in self.changes() if line.startswith("background")])

    def test_documents_of_a_later_day_keep_the_containers_too(self):
        self.done(of_rp_later=2)
        text = self.run_day("back", "B1", "--apply")
        self.assertIn("stay on: RP finishes 2 documents of its own", text)
        self.assertFalse([line for line in self.changes() if line.startswith("background")])

    def test_the_values_that_users_typed_are_in_a_file(self):
        self.done(back=[{"step": "commands", "types": 7}])
        text = self.run_day("back", "B1", "--apply")
        files = [self.rp / "reports/day-files" / f"typed-plans-{count}.jsonl.gz" for count in (3, 7)]
        self.assertTrue(all(file.is_file() for file in files))
        self.assertIn(f"{files[0]} has the 3 rows of the MVPs of RP, and each of them was read again", text)
        self.assertIn(f"Values that users typed in the MVPs of RP are not in Odoo. They are in: {files[0]}, {files[1]}", (self.folder() / "log").read_text())
        self.assertEqual(self.changes()[:4], ["typed-plans", "timer off refresh", "day back B1 --apply", "typed-plans"])
        self.assertIn("Values that you typed in an MVP in RP are not on these pages.", (self.folder() / "text-for-users.txt").read_text())

    def test_a_file_that_is_not_new_is_not_written_again(self):
        self.done()
        text = self.run_day("back", "B1", "--apply")
        self.assertRegex(text, r"typed-new: done after .* no value changed after the file \S+/typed-plans-3\.jsonl\.gz")
        self.assertEqual(len(self.state()["facts"]["typed"]), 1)

    def test_without_the_file_of_the_values_nothing_goes_back(self):
        self.done(plans_fail=1)
        text = self.run_day("back", "B1", "--apply", code=1)
        self.assertIn("RP does not give the rows of its MVPs", text)
        self.assertEqual((self.changes(), self.world()["owner"]), (["typed-plans"], "rp"))
        self.set(plans_fail=0, absent=["plan_note"])
        self.assertIn("WARNING: this release of RP has no table plan_note", self.run_day("back", "B1", "--apply"))
        self.assertEqual(self.world()["owner"], "pages")

    def test_only_the_day_of_the_mvp_has_such_a_file(self):
        self.done(day="B5")
        self.run_day("back", "B5", "--apply")
        self.assertNotIn("typed-plans", self.changes())

    def test_a_way_back_that_came_to_its_end_without_its_answer_goes_on(self):
        self.done(dies_after=1)
        self.run_day("back", "B1", "--apply", code=1)
        self.assertIn("the program of the day came to its end before", self.run_day("back", "B1", "--apply"))
        self.assertEqual((self.state()["result"], (self.rp / "refresh-timer-off").exists()), ("done", False))

    def test_another_owner_day_keeps_the_jobs(self):
        self.done(owners={"mvp": "pages", "purchase": "rp"})
        self.assertIn("changes, jobs, timed stay on: another day needs them", self.run_day("back", "B1", "--apply"))

    def test_nothing_to_bring_back(self):
        text = self.run_day("back", "B1", "--apply", code=4)
        self.assertIn("This day does not own mvp. There is nothing to bring back.", text)
        self.assertIn("The way back does not start. Nothing was changed", text)
        self.assertEqual((self.changes(), (self.folder() / "state.json").exists()), ([], False))

    def test_the_steps_in_the_shell_of_odoo(self):
        self.done(day="B5", back=[HOLD, SERIES, RELEASE])
        self.run_day("back", "B5", "--apply")
        self.assertEqual([line for line in self.log() if line.startswith("app")], ["app back", "app series", "app back"])
        self.assertEqual(self.taken(), ['take back [{"series": "spn", "warehouse_id": null, "next": 5}]', "commit"])
        found = json.loads((self.rp / "reports/day-files/B5/B5.release.json").read_text())
        self.assertEqual(found, {"step": "B5.release", "applied": True, "digest": "d1"})

    def test_a_file_outside_the_reports_is_refused(self):
        for name in ("/etc/passwd", "/reports/../etc/passwd"):
            with self.subTest(name=name):
                self.set(**WORLD)
                shutil.rmtree(self.place, ignore_errors=True)
                self.done(day="B5", back=[{**HOLD, "text": HOLD["text"].replace("/reports/days/B5-back.json", name)}])
                self.assertIn(f"names the file {name}, which is not in /reports", self.run_day("back", "B5", "--apply", code=1))
                self.assertNotIn("app back", self.log())

    def test_the_way_back_of_the_last_day(self):
        self.done(day="B6")
        self.run_day("back", "B6", "--closed", "The sign-in is closed since 17:00", "--apply")
        self.assertEqual(self.changes()[:3], ["background off wom_people", "timer off refresh", "day back B6 --apply"])
        self.assertIn("timer on refresh", self.changes())
        self.assert_night_on()

    def test_one_page_goes_back_and_the_containers_stay(self):
        self.run_day("go", "A1", "--apply")
        self.set(owner="rp")
        self.run_day("back", "A1", "--page", "op-ncr", "--apply")
        self.assertEqual((self.changes(), self.words()["page"]), (["timer off refresh", "day back A1 --apply", "timer on refresh"], "op-ncr"))

    def test_a_way_back_that_fails_goes_on(self):
        self.done(back=[{"step": "commands", "fail": "stands"}])
        text = self.run_day("back", "B1", "--apply", code=1)
        self.assertIn(f"Correct the cause, then go on with sudo bash rp-day.sh back B1 --project {PROJECT} --apply", text)
        self.assertIn("The command back of", self.run_day("go", "B1", "--apply", code=1))
        self.run_day("back", "B1", "--apply")
        self.assertEqual(self.state()["result"], "done")
        self.assert_night_on()


class Abort(DayCase):
    def test_a_day_that_waits_goes_back(self):
        self.set(go=[DOOR])
        self.run_day("go", "B6", "--apply", code=5)
        text = self.run_day("abort", "B6")
        self.assertIn("DRY-RUN: abort would do these steps", text)
        self.assertEqual(self.changes(), [])
        self.run_day("abort", "B6", "--apply")
        self.assertEqual(self.changes(), ["day abort B6 --apply", "background off changes jobs timed", "timer on refresh"])
        self.assertEqual((self.state("B6")["command"], self.state("B6")["result"]), ("abort", "done"))
        self.assert_night_on()

    def test_rp_owns_the_data_already(self):
        self.set(go=[STANDS])
        self.run_day("go", "B1", "--sends", SENDS, "--apply", code=1)
        text = self.run_day("abort", "B1", "--apply", code=1)
        self.assertIn(f"Nothing went back. Go on with sudo bash rp-day.sh go B1 --project {PROJECT} --apply. When RP owns the domains already: sudo bash rp-day.sh back B1", text)
        self.assertEqual((self.state()["command"], self.state()["result"]), ("go", "failed"))
        self.assertNotIn("background off changes jobs timed", self.changes())
        self.run_day("back", "B1", "--apply")
        self.assertEqual((self.state()["command"], self.state()["result"]), ("back", "done"))
        self.assert_night_on()

    def test_a_day_that_is_done_in_rp_stays_when_a_later_step_failed(self):
        for day, steps in (("B1", ["background on changes jobs timed"]), ("B6", ["background on changes jobs timed", "background on wom_people"])):
            with self.subTest(day=day):
                self.set(**WORLD)
                self.set(backup_fails=1)
                self.run_day("go", day, "--sends", SENDS, "--apply", code=1)
                self.assertEqual([line for line in self.changes() if line.startswith("background")], steps)
                self.assertEqual(self.state(day)["steps"]["backup"]["state"], "failed")
                night = (self.rp / "refresh-timer-off").exists()
                for words in ((), ("--apply",)):
                    text = self.run_day("abort", day, *words, code=1)
                    self.assertIn(f"RP has the day {day} already, and abort cannot end it. Nothing was changed. Go on with sudo bash rp-day.sh go {day}", text)
                    self.assertEqual(self.changes(), [])
                self.assertEqual((self.state(day)["command"], self.state(day)["result"], (self.rp / "refresh-timer-off").exists()), ("go", "failed", night))
                self.set(backup_fails=0)
                self.run_day("go", day, "--apply")
                self.assertEqual(self.state(day)["result"], "done")

    def test_a_day_that_ended_while_this_script_was_away_stays(self):
        self.set(dies_after=1)
        self.run_day("go", "B1", "--sends", SENDS, "--apply", code=1)
        self.assertIn("RP has the day B1 already, and abort cannot end it", self.run_day("abort", "B1", "--apply", code=1))
        self.assertEqual((self.changes(), self.state()["command"]), ([], "go"))

    def test_pages_that_people_use_do_not_go_back_with_abort(self):
        self.set(go=[SHOWN])
        self.run_day("go", "A1", "--apply", code=1)
        text = self.run_day("abort", "A1", "--apply", code=1)
        self.assertIn("RP has the day A1 already: STOP: People can work on these pages already. Run back A1.", text)
        self.assertEqual((self.changes(), self.state("A1")["command"], self.state("A1")["result"]), (["day abort A1 --apply"], "go", "failed"))

    def test_no_day_is_open(self):
        self.assertIn("No day B1 is open. Nothing was changed", self.run_day("abort", "B1", "--apply", code=1))
        self.run_day("go", "B1", "--sends", SENDS, "--apply")
        self.assertIn("No day B1 is open. Nothing was changed", self.run_day("abort", "B1", "--apply", code=1))
        self.assertEqual(self.state()["facts"]["started"], ["changes", "jobs", "timed"])


class Reads(DayCase):
    def test_days_open_and_status(self):
        self.assertIn("B1   rp     Goods in. Domains: mvp, zones, goodsin.", self.run_day("days"))
        self.assertIn('"of_odoo": {"document": 2}', self.run_day("open", code=1))
        text = self.run_day("status", "B1")
        self.assertIn("no command ran yet", text)
        self.assertIn("Jobs:     off", text)
        self.assertIn("B1: no command ran yet", text)
        self.assertEqual(self.changes(), [])


class Shell(DayCase):
    def script(self, *words, **more):
        environment = {**os.environ, "PATH": f"{self.tmp}/bin:{os.environ['PATH']}", **more}
        return subprocess.run(["bash", SCRIPT, *words], env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def test_the_usage(self):
        found = self.script("--help")
        self.assertEqual((found.returncode, found.stdout.splitlines()[0]), (0, "Usage, on the App server:"))
        self.assertEqual(self.script().returncode, 2)
        self.assertEqual(self.script("days", KIT_NON_INTERACTIVE="yes").returncode, 2)

    @unittest.skipUnless(os.geteuid() == 0, "rp-day.sh runs as root")
    def test_the_program_gets_the_words(self):
        found = self.script("go", "B1", "B2", "--project", PROJECT, "--non-interactive")
        self.assertEqual(found.returncode, 2)
        self.assertIn("Only page days go together. An owner day goes alone", found.stderr)


if __name__ == "__main__":
    unittest.main()
