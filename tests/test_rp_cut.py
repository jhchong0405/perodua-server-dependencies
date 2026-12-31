import base64
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = SCRIPTS / "rp-cut.sh"
SOURCE = SCRIPTS / "rp-cut"
PROJECT = "perodua-rp"
SECOND = "perodua-rp-uat"
COMMIT = "a1" * 20
IMAGE = "registry.example/app:v1"
ADDRESS = "https://rp.example.com/rp"
DAY = "2026-12-15"
CHECK_TIME = f"{DAY}T17:00:00+08:00"
CUT_TIME = f"{DAY}T18:00:05+08:00"
CHANGES = {
    "timer off refresh", "timer on refresh", "timer on alarms", "tool guard on", "tool guard off", "app owner", "app number",
    "app guard_off", "app key", "gateway-key", "refresh", "backup", "api stop", "api start", "owner forecast odoo", "owner demand odoo", "stop", "docker stop", "events --apply",
}
CUT = ["timer off refresh", "tool guard on", "app owner", "refresh", "timer on refresh", "backup", "timer on alarms"]
UNDO = ["tool guard off", "app owner", "timer on refresh"]
KEY = ["app key", "gateway-key"]
BACK = ["timer off refresh", "api stop", "owner forecast odoo", "app number", "tool guard off", "app owner", "api start", "timer on refresh"]
SETTINGS = {
    "RP_HOST": "rp.example.com", "RP_PREFIX": "/rp", "RP_PORT": "18762", "RP_SOURCE_DATABASE": "demo", "RP_REFRESH_TIME": "02:30",
    "RP_REFRESH_LIMIT": "60", "RP_FREE_DISK": "1m", "RP_REFRESH_MEMORY": "64m", "RP_WORKER": "on",
}
PROOF = {"complete": True, "events": 28, "proved": 28, "missing": [], "wrong": [], "loads": 6, "days": 5}
FIRST_NIGHT = {**PROOF, "complete": False, "proved": 26, "missing": ["copies_iddi", "price"], "loads": 1, "days": 1}
DECISION = "The owner said on 27/12: go directly, do not wait"
ACCOUNT = {"login": "rp-forecast", "active": True, "consumer": True, "source": "RP", "kinds": "rp.forecast.rows,rp.forecast.decision"}
KEY_AGAIN = f"Run sudo bash rp-cut.sh key --domain forecast --project {PROJECT} again: it makes a new key on both sides, and nothing else is necessary"
TURN = ("2026-12-30", "2026-12-31", "2027-01-04")
WORLD = {
    "odoo": {"owner": None, "address": None, "since": None, "guard": False, "runs": 0, "demand_loads": 0, "rows": 5, "highest": 40, "number": 40,
             "signals": 1, "feed": None, "missing": [],
             "modules": {"perodua_forecast": ["installed", "19.0.1.118.0"], "perodua_demand_load": ["installed", "19.0.1.5.0"]}},
    "rp": {"owner": "odoo", "since": None, "number": 40, "runs": [], "requests": [], "waiting": [], "refused": 0, "up": True, "pages": True,
           "worker": "runs", "key": "there", "different": 0},
    "events": {"same": 3, "changed": [], "added": 0, "removed": []}, "account": ACCOUNT, "keys": {"odoo": "old", "rp": "old"}, "refuses": False,
    "roll": "grey-oracle.lock",
    "loads": [], "proof": PROOF, "started": "2026-12-13T09:00:00.123456789Z", "sends": True,
    "fail": {}, "fail_after": {}, "pause": {}, "pause_after": {}, "kill": {},
}
FAKE = r'''
import fcntl, hashlib, json, os, re, signal, stat, sys, time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLACE, RP, PROJECT = Path(os.environ["FAKE_PLACE"]), Path(os.environ["FAKE_RP"]), os.environ["FAKE_PROJECT"]
ROOT = PLACE / "fs"
NOW = datetime.fromisoformat(os.environ["TEST_NOW"])
name, args = Path(sys.argv[0]).name, sys.argv[1:]
with open(PLACE / "called", "a") as called:
    called.write(json.dumps({"name": name, "args": args, "env": dict(os.environ)}) + "\n")
ADAPTER = "The adapter 0.141.0 knows the key of RP and has the 6 approved queries. RP may write to: nothing."
WORKER = {"runs": "running since 2026-12-13T09:00:00Z", "restarts": "and its container does not run (restarting)", "missing": "and its container is missing"}


@contextmanager
def world():
    with open(PLACE / "world.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        found = json.loads((PLACE / "world.json").read_text())
        yield found
        (PLACE / "world.json").write_text(json.dumps(found))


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


def end(number):
    os.kill(int((ROOT / "run/lock" / f"perodua-rp-cut-{PROJECT}.lock").read_text()), number)


def fail(code):
    print("ERROR: made by the test", file=sys.stderr)
    sys.exit(code)


def step(key, work):
    note(key)
    with world() as found:
        code = (found["fail"].get(key) or [0]).pop(0)
        after = (found["fail_after"].get(key) or [0]).pop(0)
        pause, rest = found["pause"].pop(key, 0), found["pause_after"].pop(key, 0)
        kill = found["kill"].pop(key, "")
    if kill == "stop":
        end(signal.SIGTERM)
        time.sleep(60)
    if kill in ("before", "during"):
        end(signal.SIGKILL)
        time.sleep(1)
    if kill == "before":
        sys.exit(1)
    time.sleep(pause)
    if code:
        fail(code)
    with world() as found:
        answer = work(found)
    time.sleep(rest)
    if kill == "after":
        end(signal.SIGKILL)
    if after:
        fail(after)
    return answer


def seconds(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def report_of(since):
    return {"epoch": since.replace("+00:00", "Z"), "last_number": 1, "reported_at": "2026-12-15 10:10:00", "waiting": 0,
            "refused": 0, "oldest_waiting": None, "missing": 0}


def load(found):
    if "--dry-run" in args:
        steps = [{"step": "copy", "time": (NOW + timedelta(seconds=40)).isoformat(), "seconds": 40.0},
                 {"step": "check", "time": (NOW + timedelta(seconds=735)).isoformat(), "seconds": 120.0},
                 {"step": "keep", "time": (NOW + timedelta(seconds=735)).isoformat(), "seconds": None}]
        (RP / "reports/check.json").write_text(json.dumps({"state": "checked", "steps": steps}))
        return
    odoo, rp = found["odoo"], found["rp"]
    if "--no-calculate" not in args or "--with-roll-lock" not in args:
        wrong("the load has other options")
    for lock in ("grey-oracle.lock", "uat.lock"):
        if not held(ROOT / "root" / lock):
            wrong(f"nobody holds {lock} during the load")
    if odoo["owner"] != "rp" or not odoo["guard"]:
        wrong("the load runs without the owner rp or without the guard")
    if not (RP / "refresh-timer-off").exists():
        wrong("the nightly load is on during the load")
    rp.update(owner=odoo["owner"], since=odoo["since"].replace("+00:00", "Z"), number=max(odoo["highest"], odoo["number"]))
    odoo["feed"] = report_of(odoo["since"]) if found["sends"] else None


def back_up(found):
    if "--with-roll-lock" not in args:
        wrong("the backup has other options")
    (RP / "backups" / "new.tar.gz").write_text("the backup")
    (RP / "last-backup").write_text(f"RESULT=done\nGOOD={NOW:%Y-%m-%d %H:%M:%S %z}\nFILE=new.tar.gz\n")


def switch(found, action, timer):
    file = RP / {"refresh": "refresh-timer-off", "alarms": "alarms-timer-on"}[timer]
    if (action == "off") == (timer == "refresh"):
        file.write_text("")
    else:
        file.unlink(missing_ok=True)


def guard(found, action):
    if action != "state":
        found["odoo"]["guard"] = action == "on"
    print("on" if found["odoo"]["guard"] else "off")


def domain_of():
    return PLACE.joinpath("domain").read_text()


def give_back(found):
    if found["rp"]["pages"]:
        wrong("RP gives the domain back with open pages")
    if found["rp"].get("unseen"):
        wrong("a user could change the domain after its last comparison")
    if domain_of() == "demand":
        print("Its demand loads are saved in FILE. 1 of them are drafts.")
    found["rp"].update(owner="odoo", since="2026-12-15T11:00:00Z")


def turn(items):
    return items.pop(0) if items else 0


def ask(found, question):
    rp = found["rp"]
    print(json.dumps({
        "runs": lambda: {"open": turn(rp["runs"]), "names": []},
        "waiting": lambda: {"waiting": turn(rp["waiting"]), "rows": 0, "decisions": 0, "refused": rp["refused"], "codes": {}},
        "owner": lambda: {**rp.get("others", {}), domain_of(): {"owner": rp["owner"], "since": rp["since"]}},
        "demand": lambda: {"runs": turn(rp["runs"]), "requests": turn(rp["requests"]), "waiting": turn(rp["waiting"]), "refused": rp["refused"],
                           "codes": {}, "number": rp["number"]},
        "number": lambda: {"forecast": rp["number"]},
    }[question]()))


def given():
    if not stat.S_ISFIFO(os.fstat(0).st_mode):
        wrong("a key came through a file")
    return sys.stdin.read()


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def take_key(found, asked):
    secret, = re.findall(r"\ASECRET = '([0-9a-f]{64})'\n", SCRIPT)
    if not held(ROOT / "root" / found["roll"]):
        wrong(f"nobody holds {found['roll']} while Odoo takes the key")
    note(secret, "given")
    found["keys"]["odoo"] = digest(secret)
    return {"login": asked["login"]}


def save_key(found):
    login, _, secret = LINE.removesuffix("\n").partition(":")
    if login != "rp-forecast":
        wrong(f"the key is of {login}")
    found["keys"]["rp"], found["rp"]["key"] = digest(secret), "there"


def prove(found):
    keys = found["keys"]
    if "--dry-run" in args:
        return print("DRY-RUN: tool gateway would ask")
    if found["refuses"] or keys["odoo"] != keys["rp"]:
        print("ERROR: Odoo refuses the saved key of rp-forecast (HTTP 401).", file=sys.stderr)
        return 1
    print("Odoo takes the saved key of rp-forecast and refuses a wrong key.")


def compare(found):
    if (found["odoo"]["owner"], found["rp"]["owner"]) != ("rp", "rp"):
        print("There is no comparison. RP must own the forecasts in RP and in Odoo.")
        return 1
    different = found["rp"]["different"]
    rows = found["odoo"]["rows"]
    found["rp"]["unseen"] = found["rp"]["pages"]
    print("a line of the container")
    print(json.dumps({"different": different, "rows": {"rp": rows, "odoo": rows}, "on_the_way": 0, "refused_by_odoo": 0,
                      "alarms": {"DIFFERENT": "Forecast 7 is not the same."} if different else {}}, indent=2))
    return 4 if different else 0


def kit():
    global LINE
    words, rest, place = [], list(args), None
    while rest:
        word = rest.pop(0)
        if word in ("--project", "--dir", "--domain", "--wait"):
            value = rest.pop(0)
            place = value if word == "--dir" else place
            if word == "--domain" and value != domain_of():
                wrong(f"the command has the domain {value}")
        elif word == "--dry-run" or not word.startswith("--"):
            words.append(word)
    key = " ".join(words)
    if place != str(RP):
        wrong(f"the command {key} has the folder {place}")
    with world() as found:
        up = found["rp"]["up"]
    if not up and words[0] not in ("stop", "status", "timer"):
        note(key)
        fail(1)
    if words[:2] == ["tool", "guard"]:
        step(key, lambda found: guard(found, words[2]))
    elif words[:2] == ["tool", "sql"]:
        step(key, lambda found: ask(found, words[2]))
    elif words[:2] == ["tool", "proof"]:
        step(key, lambda found: print(json.dumps(found["proof"])))
    elif words[:2] == ["tool", "comparison"]:
        if ("--domain" in args) != (domain_of() == "demand"):
            wrong("the comparison is of another domain")
        sys.exit(step(key, compare))
    elif words[:2] == ["tool", "adapter"]:
        step(key, lambda found: print("DRY-RUN: tool adapter would ask" if "--dry-run" in args else ADAPTER))
    elif words[:2] == ["tool", "gateway"]:
        sys.exit(step(key, prove))
    elif words[0] == "gateway-key":
        LINE = given()
        step(key, save_key)
    elif words[0] == "refresh":
        step(key, load)
    elif words[0] == "backup":
        step(key, back_up)
    elif words[0] == "timer":
        step(key, lambda found: switch(found, *words[1:]))
    elif words[0] == "api":
        step(key, lambda found: found["rp"].update(pages=words[1] == "start"))
    elif words[0] == "owner":
        step(key, give_back)
    elif words[0] == "stop":
        step(key, lambda found: found["rp"].update(up=False))
    elif words[0] == "status":
        step(key, lambda found: print(f"Worker:   on, {WORKER[found['rp']['worker']]}\nGateway key: {found['rp']['key']}"))
    else:
        sys.exit(f"fake rp-service: {args}")


def change_owner(found, asked):
    odoo = found["odoo"]
    if asked["owner"] == "odoo" and odoo["guard"]:
        wrong("the owner is odoo while the guard is on")
    if asked.get("drop") and (found["rp"]["up"] or asked["domain"] != "demand"):
        wrong("Odoo drops the changes of a running RP")
    if asked["owner"] == "odoo" and asked["domain"] == "demand" and not asked.get("drop") and (odoo["feed"] or {}).get("waiting"):
        sys.exit("Odoo does not have all demand changes of RP. Send them first.")
    odoo.update(owner=asked["owner"], address=asked["address"], since=seconds(datetime.now(timezone.utc)) + "+00:00",
                signals=odoo["signals"] + 1)
    return {"owner": odoo["owner"], "address": odoo["address"], "since": odoo["since"]}


def number_above(found, asked):
    odoo = found["odoo"]
    before = odoo["number"]
    odoo["number"] = max(before, max(asked["floor"], odoo["highest"]) + asked["gap"])
    return {"before": before, "highest": odoo["highest"], "number": odoo["number"]}


def take_guard_off(found, asked):
    found["odoo"]["guard"] = False
    return {"removed": 4, "guards": 0}


def look(found, asked):
    odoo = found["odoo"]
    names = ("owner", "address", "since", "runs", "demand_loads", "rows", "highest", "number", "signals", "feed")
    owners = {**odoo.get("others", {}), **({asked["domain"]: {"owner": odoo["owner"], "since": odoo["since"]}} if odoo["owner"] else {})}
    if odoo["feed"] and asked["domain"] == "demand":
        odoo["feed"]["reported_at"] = f"{NOW.astimezone(timezone.utc) + timedelta(minutes=5):%Y-%m-%d %H:%M:%S}"
        if odoo.get("late"):
            odoo["feed"].update(odoo["late"].pop(0))
    return {**{name: odoo[name] for name in names}, "owners": owners, "missing_tables": odoo["missing"], "guards": 4 if odoo["guard"] else 0}


def app():
    global SCRIPT
    asked = json.loads(next(word for word in args if word.startswith("RP_CUT=")).partition("=")[2])
    SCRIPT, command = given(), args[args.index("odoo") + 1:]
    wanted = {"owner": ("_set_owner", "bash"), "key": ("account.password = secret", "bash")}.get(asked["action"], ("def take_off", "python3"))
    if wanted[0] not in SCRIPT or command[0] != wanted[1]:
        wrong(f"the App got another script for {asked['action']}")
    if asked["database"] != "demo":
        sys.exit("The App uses another database.")
    if asked["action"] in ("key", "account") and asked["account"] != "perodua_gateway.user_rp_forecast":
        wrong(f"the App got the account {asked['account']}")
    actions = {"look": look, "owner": change_owner, "number": number_above, "guard_off": take_guard_off, "key": take_key,
               "module": lambda found, asked: dict(zip(("state", "version"), found["odoo"]["modules"].get(asked["module"], (None, None)))),
               "account": lambda found, asked: found["account"], "end_sessions": lambda found, asked: {"ended": 0}}
    found = step(f"app {asked['action']}", lambda found: actions[asked["action"]](found, asked))
    print(" Container demo Created", file=sys.stderr)
    print("a line of the entry point")
    print("RP-CUT " + json.dumps(found))


def events():
    if "tools.odoo_exit.season_return" not in sys.stdin.read() or args[-3:-1] != ["--rp", "rp"] and args[-2:] != ["--rp", "rp"]:
        wrong("the return of the events has another script")
    if not held(ROOT / "run/lock" / f"{PROJECT}.lock"):
        wrong("nobody holds the lock of the RP service")
    apply = args[-1] == "--apply"

    def work(found):
        if found["odoo"]["owner"] != "rp":
            sys.exit("RP does not own the Season Events. Odoo has the right rows.")
        if apply:
            found["rp"].update(owner="odoo", since="2026-12-15T11:00:00Z")
        return {"state": "written" if apply else "read only", **found["events"]}

    print(json.dumps(step("events --apply" if apply else "events", work), indent=1))


def docker():
    with world() as found:
        rp, loads, started = found["rp"], found["loads"], found["started"]
    if args[0] == "compose":
        return events() if "refresh" in args else app()
    if args[0] == "ps":
        asked = " ".join(word for word in args if word.startswith("label="))
        if "working_dir" in asked:
            print("app1 demo-project")
        elif "service=refresh" in asked:
            print("\n".join(loads))
        elif "service=worker" in asked:
            print("worker1" if rp["up"] and rp["worker"] != "missing" else "")
        elif rp["up"]:
            print("api1" if "service=api" in asked else "db1\napi1")
    elif args[0] == "inspect":
        print(f"registry.example/app:v1 {started}" if "Image" in args[2] else started)
    elif args[0] == "info":
        print("/")
    elif args[0] == "stop":
        step("docker stop", lambda found: found.update(loads=[]) if loads else found["rp"].update(up=False))
    elif args[0] != "rm":
        sys.exit(f"fake docker: {args}")


def curl():
    with world() as found:
        print("401" if found["rp"]["up"] and found["rp"]["pages"] else "000", end="")


{"docker": docker, "curl": curl, "rp-service": kit, "systemctl": lambda: print("active")}[name]()
'''
DRIVER = r'''
import json, os, sys, time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.environ["TEST_SOURCE"])
import calls
import cut
import rules

calls.ROOT, calls.PAUSE, calls.GRACE = Path(os.environ["FAKE_PLACE"]) / "fs", 0.01, 5
base, begun = datetime.fromisoformat(os.environ["TEST_NOW"]), time.monotonic()
rules.now = lambda: base + timedelta(seconds=time.monotonic() - begun)
limits = json.loads(os.environ["TEST_LIMITS"])


def limited(make):
    return lambda job: [step._replace(seconds=limits.get(step.name, step.seconds)) for step in make(job)]


for name in ("cut_steps", "abort_steps", "back_steps", "lost_steps"):
    setattr(cut, name, limited(getattr(cut, name)))
sys.exit(cut.main(sys.argv[1:]))
'''


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Files(unittest.TestCase):
    def test_no_new_file_has_a_comment(self):
        for path in (SCRIPT, *SOURCE.glob("*.py")):
            with self.subTest(file=path.name):
                lines = path.read_text().splitlines()
                lines = lines[1:] if lines[0].startswith("#!") else lines
                self.assertEqual([line for line in lines if line.lstrip().startswith("#")], [])

    def test_each_option_of_the_program_is_in_the_usage(self):
        text, program = SCRIPT.read_text(), (SOURCE / "cut.py").read_text()
        for option in ("--domain", "--project", "--dir", "--rp-dir", "--config", "--backup", "--rights", "--at", "--owner-decision",
                       "--rp-lost", "--dry-run"):
            with self.subTest(option=option):
                self.assertIn(f'add_argument("{option}"', program)
                self.assertRegex(text.split("HELP")[1], rf"{option}\b")

    def test_no_file_changes_the_owner_with_sql(self):
        for path in SOURCE.glob("*.py"):
            with self.subTest(file=path.name):
                self.assertNotRegex(path.read_text(), r"(?i)(update|insert into)\s+(public\.)?perodua_domain_owner")


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_module("rules")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "file"
        self.at = self.time(f"{DAY}T18:00:00+08:00")

    def time(self, text):
        return self.rules.moment(text)

    def wrong(self, function, *arguments):
        with self.assertRaises(self.rules.Wrong) as caught:
            function(*arguments)
        return str(caught.exception)

    def test_the_turn_of_the_month(self):
        refused = {day for day in range(1, 32) if self.rules.turn_of_month(date(2026, 12, day))}
        self.assertEqual(refused, {1, 2, 3, 29, 30, 31})
        refused = {day for day in range(1, 32) if self.rules.turn_of_month(date(2026, 8, day))}
        self.assertEqual(refused, {1, 2, 3, 4, 5, 27, 28, 29, 30, 31})
        self.assertIn("in the first 3 working days", self.rules.turn_of_month(date(2026, 12, 3)))
        self.assertIn("in the last 3 working days", self.rules.turn_of_month(date(2026, 12, 29)))

    def test_a_time_near_a_nightly_load_is_refused(self):
        settings = {"RP_REFRESH_TIME": "23:30", "RP_BACKUP_TIME": "01:00"}
        times = list(self.rules.nightly(settings, PROJECT))
        self.assertEqual([clock.strftime("%H:%M") for _, clock, _ in times], ["23:30", "01:30", "01:00", "03:00"])
        for clock, refused in (("18:00", False), ("22:44", False), ("22:46", True), ("00:10", True), ("02:20", True), ("04:00", False)):
            with self.subTest(clock=clock):
                found = self.rules.taken_time(self.time(f"{DAY}T{clock}:00+08:00"), 45 * 60, times)
                self.assertEqual(bool(found), refused, found)
        self.assertIn("the nightly load of perodua-rp at 23:30", self.rules.taken_time(self.time(f"{DAY}T23:00:00+08:00"), 2700, times))

    def test_the_closed_time_has_a_reserve(self):
        self.assertEqual(self.rules.closed(735), (795, 20))
        self.assertEqual(self.rules.closed(625), (685, 15))
        self.assertEqual(self.rules.closed(0), (60, 5))

    def test_the_planned_start(self):
        now = self.time(f"{DAY}T17:02:30+08:00")
        shown = lambda text: self.rules.shown(self.rules.planned(text, now))
        self.assertEqual(shown(None), f"{DAY} 18:05:00 +0800")
        self.assertEqual(shown("18:00"), f"{DAY} 18:00:00 +0800")
        self.assertEqual(shown("16:00"), "2026-12-16 16:00:00 +0800")
        self.assertIn("needs a time", self.wrong(self.rules.planned, "6 pm", now))

    def test_times_of_the_other_programs(self):
        self.assertEqual(self.time("2026-12-15 18:00:00 +0800"), self.at)
        self.assertEqual(self.time("2026-12-15T10:00:00.123456789Z").microsecond, 123456)
        self.assertTrue(self.rules.same_second("2026-12-15T10:00:00Z", "2026-12-15T10:00:00+00:00"))
        self.assertFalse(self.rules.same_second("2026-12-15T10:00:01Z", "2026-12-15T10:00:00+00:00"))
        self.assertFalse(self.rules.same_second(None, None))
        self.wrong(self.time, "yesterday")

    def test_the_report_of_the_nightly_load(self):
        report = {"state": "swapped", "taken": f"{DAY}T00:00:00+00:00",
                  "pages": [{"page": "forecasts", "missing": 0, "changed": 0, "extra": 0},
                            {"page": "events", "owner": "rp", "missing": 0, "changed": 3, "extra": 0}],
                  "documents": {"closed_since_last_run": []}}
        self.assertIn("1 pages equal", self.rules.good_load(report, self.at))
        cases = [({"state": "failed"}, "has the state failed"), ({"taken": "2026-12-14T00:00:00+00:00"}, "Run a load first"),
                 ({"pages": [{"page": "forecasts", "missing": 0, "changed": 1, "extra": 0}]}, "differences on 1 pages: forecasts"),
                 ({"documents": {"closed_since_last_run": ["spd-mvp"]}}, "closed pages that were open before: spd-mvp")]
        for change, text in cases:
            with self.subTest(text=text):
                self.assertIn(text, self.wrong(self.rules.good_load, {**report, **change}, self.at))

    def test_a_page_that_the_release_closes_by_its_own_list_is_no_stop(self):
        def judge(reason="newer_rule", lost=("spd-mvp",), **more):
            closed = [{"page": page, "reason": reason} for page in lost]
            report = {"state": "swapped", "taken": f"{DAY}T00:00:00+00:00", "pages": [{"page": "forecasts", "missing": 0, "changed": 0, "extra": 0}],
                      "documents": {"closed_since_last_run": list(lost), "closed": closed, "pages": {}}, "rules": {"changed": {}}}
            for name, values in more.items():
                report[name].update(values)
            return report, self.at

        by_rule = {"rules": {"changed": {"mvp": {"pages": ["spd-mvp"]}}}}
        by_page = {"documents": {"pages": {"spd-mvp": {"door": "newer_rule", "expected": 3}}}}
        by_record_rule = {"rules": {"record_rules": {"closes": True, "changed": {"mvp_rule": {"state": "changed", "pages": ["spd-mvp"]}}}}}
        for more in (by_rule, by_page, by_record_rule):
            with self.subTest(more=more):
                text = self.rules.good_load(*judge(**more))
                self.assertIn("1 pages equal", text)
                self.assertIn("The release closes 1 pages itself, because Odoo has a newer rule: spd-mvp", text)
        cases = [
            (dict(), "spd-mvp"), (dict(reason="differs", **by_rule), "spd-mvp"), (dict(reason="unread", **by_rule), "spd-mvp"),
            (dict(documents={"pages": {"spd-mvp": {"door": "unread"}}}), "spd-mvp"),
            (dict(lost=("spd-mvp", "sp-suppliers"), **by_rule), "sp-suppliers"),
            (dict(documents={"closed": []}, rules=by_rule["rules"]), "spd-mvp"),
        ]
        for change, page in cases:
            with self.subTest(change=change):
                self.assertTrue(self.wrong(self.rules.good_load, *judge(**change)).endswith(f"closed pages that were open before: {page}"))

    def test_the_measured_load(self):
        steps = [{"step": "copy", "time": f"{DAY}T02:00:40+00:00", "seconds": 40.0}, {"step": "keep", "time": f"{DAY}T02:12:15+00:00", "seconds": None}]
        report, newest = {"state": "checked", "steps": steps}, self.time(f"{DAY}T09:00:00+08:00")
        self.assertEqual(self.rules.measured(report, date(2026, 12, 15), newest)[0], 735)
        self.assertIn("not of 16/12/2026", self.wrong(self.rules.measured, report, date(2026, 12, 16), newest))
        self.assertIn("started again", self.wrong(self.rules.measured, report, date(2026, 12, 15), self.time(f"{DAY}T10:05:00+08:00")))
        self.assertIn("has the state failed", self.wrong(self.rules.measured, {**report, "state": "failed"}, date(2026, 12, 15), newest))

    def test_the_proof(self):
        self.assertIn("28 of 28 events", self.rules.complete(PROOF))
        text = self.wrong(self.rules.complete, {**PROOF, "complete": False, "proved": 27, "missing": ["copies_iddi"]})
        self.assertIn("27 of 28 events", text)
        self.assertIn("Open: copies_iddi", text)
        early = {**PROOF, "complete": False, "days": 2, "loads": 5}
        self.assertIn("enough for the App of /dev", self.rules.complete(early, needs_days=False))
        for change in ({"loads": 4}, {"missing": ["copies_iddi"]}, {"wrong": ["bulk_approve"]}):
            with self.subTest(change=change):
                self.wrong(self.rules.complete, {**early, **change}, False)
        self.wrong(self.rules.complete, early)

    def test_the_proof_with_an_owner_decision(self):
        judge = lambda **change: ({**FIRST_NIGHT, **change}, True, DECISION)
        text = self.rules.complete(*judge())
        for part in ("26 of 28 events", "1 loads in a row on 1 working days", "Not proved: copies_iddi, price", f"Owner decision: {DECISION}"):
            self.assertIn(part, text)
        self.assertNotIn("Not proved", self.rules.complete(*judge(missing=[], proved=28)))
        self.assertNotIn(DECISION, self.rules.complete(PROOF, True, DECISION))
        self.assertIn("The proof is not complete", self.wrong(self.rules.complete, FIRST_NIGHT))
        cases = [(dict(wrong=["bulk_approve"], loads=6, days=5), "does not cover a wrong event: bulk_approve"), (dict(loads=0, days=0), "does not cover a proof without a good load"),
                 *((dict([(name, None)]), "The proof cannot be read") for name in ("events", "proved", "missing", "wrong", "loads", "days")),
                 (dict(complete=True, wrong=None), "The proof cannot be read")]
        for change, reason in cases:
            with self.subTest(change=change):
                self.assertIn(reason, self.wrong(self.rules.complete, *judge(**change)))

    def test_the_text_of_an_owner_decision(self):
        self.assertEqual(self.rules.decision(f"  {DECISION} "), DECISION)
        self.assertEqual(self.rules.decision("0123456789"), "0123456789")
        self.assertEqual(self.rules.decision("\u76f4\u63a5\u8fdb\u5c31\u884c\uff0c\u4e0d\u7528\u7b49\u3002"), "\u76f4\u63a5\u8fdb\u5c31\u884c\uff0c\u4e0d\u7528\u7b49\u3002")
        for text in ("", "012345678", f"{' ' * 12}yes", "the first line\nthe second", "the first line\u2028the second", "a bell \a in the text", "a wrong byte \udcff here"):
            with self.subTest(text=text):
                self.assertIn("10 characters or more", self.wrong(self.rules.decision, text))

    def test_the_rights(self):
        report = {"database": "demo", "domains": ["forecast"], "taken": f"{DAY}T08:00:00+00:00", "users": 12, "differences": [], "known": [{}]}
        judge = lambda **change: ({**report, **change}, "demo", "forecast", self.at)
        self.assertIn("0 differences for 12 users, 1 known ones", self.rules.rights(*judge()))
        cases = [(dict(database="other"), "database other"), (dict(domains=["seasons"]), "no page of Forecast"),
                 (dict(taken="2026-12-13T08:00:00+00:00"), "last 24 hours"), (dict(users=0), "compared no user"),
                 (dict(differences=None), "compared no user"), (dict(differences=[{"user": 7}, {"user": 7}]), "2 differences between RP and Odoo for 1 users")]
        for change, text in cases:
            with self.subTest(text=text):
                self.assertIn(text, self.wrong(self.rules.rights, *judge(**change)))

    def test_the_backup_of_odoo(self):
        def judge(name="/backups/demo-20261215T093000Z.dump", size="2720885635", taken=f"{DAY} 17:30:00 +0800"):
            self.file.write_text(f"NAME={name}\nSIZE={size}\nTIME={taken}\n")
            return self.file, "demo", self.at

        with mock.patch.object(self.rules, "now", lambda: self.at):
            self.assertEqual(self.rules.backup(*judge())["size"], 2720885635)
            self.assertEqual(self.rules.backup(*judge(taken=f"{DAY} 17:00:00 +0800"))["time"], f"{DAY} 17:00:00 +0800")
            cases = [(dict(taken=f"{DAY} 16:59:00 +0800"), "more than 60 minutes before the guard"), (dict(size="0"), "above 0"),
                     (dict(taken=f"{DAY} 18:30:00 +0800"), "is not over yet"), (dict(name="demo_copy-1.dump"), "does not start with the database demo"),
                     (dict(name="other.dump"), "does not start with the database demo"), (dict(size=""), "has no line SIZE=")]
            for change, text in cases:
                with self.subTest(text=text):
                    self.assertIn(text, self.wrong(self.rules.backup, *judge(**change)))
        self.assertIn("Cannot read", self.wrong(self.rules.backup, self.file.parent / "none", "demo", self.at))

    def test_the_comparison(self):
        report = {"different": 0, "rows": {"rp": 5, "odoo": 5}, "on_the_way": 2, "refused_by_odoo": 0, "alarms": {}}
        self.assertEqual(self.rules.judged(0, report), "0 different, 5 rows on both sides, 2 on their way")
        for code, change in ((4, {}), (0, {"different": 1}), (0, {"rows": {"rp": 5, "odoo": 6}})):
            with self.subTest(change=change):
                self.assertIn("RP and Odoo are not equal", self.wrong(self.rules.judged, code, {**report, **change}))

    def test_the_text_for_the_users(self):
        text = self.rules.before_text("forecast", self.at, 20)
        self.assertIn("Forecast is read only from 18:00 for about 20 minutes. Save your work before 18:00.", text)
        self.assertIn("Season Events", self.rules.before_text("seasons", self.at, 20))


class CutCase(unittest.TestCase):
    domain = "forecast"

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fs, self.rp, self.place = self.tmp / "fs", self.tmp / "opt" / PROJECT, self.tmp / "cut"
        for folder in (self.fs / "root", self.fs / "run/lock", self.fs / "proc", self.rp / "reports", self.rp / "backups", self.tmp / "bin"):
            folder.mkdir(parents=True)
        for name in ("docker", "curl", "systemctl", "rp-service"):
            file = self.tmp / "bin" / name
            file.write_text(f"#!{sys.executable} -B\n{FAKE}")
            file.chmod(0o755)
        (self.tmp / "driver.py").write_text(DRIVER)
        (self.rp / "rp-service.sh").write_text(f'exec "{self.tmp}/bin/rp-service" "$@"\n')
        (self.rp / "release.env").write_text(f"RP_COMMIT={COMMIT}\n")
        (self.rp / "beside.yml").write_text("services:\n  worker:\n    image: refresh\n")
        (self.fs / "proc/meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable:    8000000 kB\n")
        (self.tmp / "domain").write_text(self.domain)
        self.rights, self.made = self.tmp / "rights.json", self.tmp / "backup.txt"
        self.change(json.loads(json.dumps(WORLD)))
        self.settings()
        self.prepare(CHECK_TIME)

    def settings(self, folder=None, **changes):
        values = {**SETTINGS, "RP_APP_DIR": str(self.tmp / "app"), **changes}
        ((folder or self.rp) / "rp-service.env").write_text("".join(f"{key}={value}\n" for key, value in values.items() if value is not None))

    def prepare(self, text):
        now = datetime.fromisoformat(text)
        shown = lambda hours: (now - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S %z")
        utc = lambda hours: (now - timedelta(hours=hours)).astimezone(timezone.utc).isoformat()
        (self.rp / "backup-timer-on").write_text("")
        (self.rp / "last-backup").write_text(f"RESULT=done\nGOOD={shown(10)}\nFILE=old.tar.gz\n")
        self.report = {"state": "swapped", "taken": utc(12), "pages": [{"page": "forecasts", "missing": 0, "changed": 0, "extra": 0}],
                       "documents": {"closed_since_last_run": []}}
        self.right = {"database": "demo", "domains": ["forecast", "seasons"], "taken": utc(2), "users": 12, "differences": [], "known": []}
        self.save_reports()
        self.made.write_text(f"NAME=/backups/demo-before.dump\nSIZE=1000\nTIME={shown(-0.5)}\n")

    def save_reports(self):
        (self.rp / "reports/last.json").write_text(json.dumps(self.report))
        self.rights.write_text(json.dumps(self.right))

    def world(self):
        return json.loads((self.tmp / "world.json").read_text())

    def change(self, found):
        (self.tmp / "world.json").write_text(json.dumps(found))

    def set(self, place="", **values):
        found = self.world()
        (found[place] if place else found).update(values)
        self.change(found)

    def script(self, *words, now=CUT_TIME, limits=None, project=PROJECT):
        self.environment = dict(
            os.environ, PATH=f"{self.tmp}/bin:{os.environ['PATH']}", FAKE_PLACE=str(self.tmp), FAKE_RP=str(self.rp), FAKE_PROJECT=project,
            TEST_NOW=now, TEST_LIMITS=json.dumps(limits or {}), TEST_SOURCE=str(SOURCE))
        return [sys.executable, "-B", str(self.tmp / "driver.py"), *map(str, words), "--domain", self.domain, "--project", project,
                "--dir", str(self.place), "--rp-dir", str(self.rp)]

    def go(self, *words, code=0, **options):
        (self.tmp / "log").write_text("")
        command = self.script(*words, **options)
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
        return [line for line in self.log() if line in CHANGES]

    def folder(self):
        return self.place / PROJECT / self.domain

    def state(self):
        return json.loads((self.folder() / "state.json").read_text())

    def ready(self, **changes):
        self.folder().mkdir(parents=True, exist_ok=True)
        evidence = {"schema": "rp.cut-check/1", "result": "GO", "time": f"{DAY} 17:00:00 +0800", "at": f"{DAY} 18:00:00 +0800", "points": [],
                    "load_seconds": 735.0, "closed_minutes": 20, "commit": COMMIT, "image": IMAGE, **changes}
        (self.folder() / "check.json").write_text(json.dumps(evidence))

    def cut(self, code=0, **options):
        self.ready()
        return self.go("cut", "--backup", self.made, code=code, **options)

    def hold(self, path):
        file = open(path, "a")
        self.addCleanup(file.close)
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return file

    def assert_rp_owns(self):
        found = self.world()
        self.assertEqual((found["odoo"]["owner"], found["odoo"]["address"], found["rp"]["owner"], found["odoo"]["guard"]), ("rp", ADDRESS, "rp", True))
        self.assertEqual(found["rp"]["since"].rstrip("Z"), found["odoo"]["since"].removesuffix("+00:00"))
        self.assertFalse((self.rp / "refresh-timer-off").exists())

    def assert_odoo_owns(self):
        found = self.world()
        self.assertIn(found["odoo"]["owner"], (None, "odoo"))
        self.assertEqual((found["rp"]["owner"], found["odoo"]["guard"]), ("odoo", False))
        self.assertFalse((self.rp / "refresh-timer-off").exists())


class Check(CutCase):
    def check(self, *words, code=0, now=CHECK_TIME):
        return self.go("check", "--rights", self.rights, *words, code=code, now=now)

    def points(self, text):
        found = {}
        for line in text.splitlines():
            words = line.partition(": ")[2].split(None, 2)
            if words[:1] in (["GO"], ["STOP"]):
                found[words[1]] = (words[0], words[2])
        return found

    def test_all_points_are_go(self):
        before = self.world()
        text = self.check("--at", "18:00")
        self.assertEqual(list(self.points(text)), ["state", "service", "worker", "app", "owner", "runs", "guard", "load", "proof", "rights", "backups",
                                                   "disk", "memory", "month", "night", "roll", "trial"])
        self.assertEqual({result for result, _ in self.points(text).values()}, {"GO"})
        self.assertIn("Result: GO until 2026-12-16 05:00:", text)
        self.assertIn("13 min 15 s measured, 20 minutes with the reserve", text)
        self.assertIn("\nForecast is read only from 18:00 for about 20 minutes. Save your work before 18:00.\n", text)
        self.assertEqual((self.world(), self.changes()), (before, []))
        self.assertEqual(self.log().count("refresh --dry-run"), 1)
        self.assertEqual(self.points(text)["worker"][1], "the worker runs. Odoo takes the saved key of rp-forecast and refuses a wrong key.")
        self.assertEqual(self.log().count("tool gateway"), 1)
        self.check("--at", "18:30")
        self.assertNotIn("refresh --dry-run", self.log())
        self.set(started=f"{DAY}T10:00:00Z")
        self.check("--at", "18:30", now=f"{DAY}T18:10:00+08:00")
        self.assertEqual(self.log().count("refresh --dry-run"), 1)

    def test_the_check_and_then_the_cut(self):
        self.check("--at", "18:00")
        self.go("cut", "--backup", self.made)
        self.assert_rp_owns()

    def test_each_point_can_stop(self):
        pages = [{"page": "forecasts", "missing": 1, "changed": 0, "extra": 0}]
        cases = [
            ("service", lambda: self.set("rp", pages=False), "RP answers 000 in place of 401"),
            ("worker", lambda: self.settings(RP_WORKER=None), "RP_WORKER is off"),
            ("worker", lambda: self.set("rp", worker="missing"), "The container of the worker does not run"),
            ("worker", lambda: self.set("rp", worker="restarts"), "The container of the worker does not run"),
            ("worker", lambda: self.set("rp", key="missing"), "The key of the Gateway is missing. Run sudo bash rp-cut.sh key --domain forecast"),
            ("worker", lambda: self.set(refuses=True), "Odoo refuses the saved key of rp-forecast (HTTP 401). When Odoo refuses the saved key, run sudo bash rp-cut.sh key"),
            ("worker", lambda: self.set(fail={"tool gateway": [2]}), "is of an older kit"),
            ("app", lambda: self.set("odoo", missing=["perodua_rp_feed"]), "The App has no table perodua_rp_feed"),
            ("owner", lambda: self.set("odoo", owner="rp"), "The owner is rp in Odoo and odoo in RP"),
            ("runs", lambda: self.set("odoo", runs=2), "2 forecast runs are open in Odoo"),
            ("runs", lambda: self.set("odoo", demand_loads=1), "1 demand loads are open in Odoo"),
            ("guard", lambda: self.set("odoo", guard=True), "The guard is on"),
            ("load", lambda: self.report.update(pages=pages), "differences on 1 pages"),
            ("proof", lambda: self.set(proof={**PROOF, "complete": False, "missing": ["copies_iddi"]}), "The proof is not complete"),
            ("rights", lambda: self.right.update(differences=[{"user": 7}]), "1 differences between RP and Odoo"),
            ("backups", (self.rp / "backup-timer-on").unlink, "The daily backup of RP is off"),
            ("disk", lambda: self.settings(RP_FREE_DISK="9999999g"), "MB necessary"),
            ("memory", lambda: (self.fs / "proc/meminfo").write_text("MemAvailable: 1000 kB\n"), "MB necessary"),
        ]
        for name, make, reason in cases:
            with self.subTest(reason=reason):
                self.change(json.loads(json.dumps(WORLD)))
                self.settings()
                self.prepare(CHECK_TIME)
                (self.fs / "proc/meminfo").write_text("MemAvailable: 8000000 kB\n")
                make()
                self.save_reports()
                text = self.check(code=4)
                points = self.points(text)
                self.assertEqual({key for key, (result, _) in points.items() if result == "STOP"}, {name, "trial"})
                self.assertIn(reason, points[name][1])
                self.assertIn("not started", points["trial"][1])
                self.assertNotIn("refresh --dry-run", self.log())
                self.assertIn(f"These points are not ready: {name}, trial", text)

    def test_the_time_and_the_locks_can_stop(self):
        self.assertIn("STOP night", self.check("--at", "02:00", code=4))
        second = self.rp.parent / SECOND
        second.mkdir()
        self.settings(second, RP_REFRESH_TIME="18:20")
        self.assertIn("the nightly load of perodua-rp-uat at 18:20", self.check(code=4))
        shutil.rmtree(second)
        roll = self.hold(self.fs / "root/uat.lock")
        self.assertIn("A roll holds /root/uat.lock", self.check(code=4))
        roll.close()
        load = self.hold(self.fs / "run/lock/perodua-rp-loads.lock")
        self.assertIn("A load, a backup or another command", self.check(code=4))
        load.close()
        self.prepare("2026-12-29T17:00:00+08:00")
        self.assertIn("29/12/2026 is in the last 3 working days", self.check(code=4, now="2026-12-29T17:00:00+08:00"))

    def test_a_failed_dry_run_of_the_load_stops(self):
        self.set(fail={"refresh --dry-run": [1]})
        points = self.points(self.check(code=4))
        self.assertEqual([name for name, (result, _) in points.items() if result == "STOP"], ["trial"])
        self.assertEqual(json.loads((self.folder() / "check.json").read_text())["result"], "STOP")

    def test_the_rights_report_is_necessary(self):
        self.assertIn("Give the rights report with --rights FILE", self.go("check", code=4, now=CHECK_TIME))

    def test_a_dry_run_saves_nothing(self):
        text = self.check("--dry-run", code=4)
        self.assertEqual([name for name, (result, _) in self.points(text).items() if result == "STOP"], ["trial"])
        self.assertFalse((self.folder() / "check.json").exists())
        self.assertIn("The key has no proof yet: --dry-run makes no sign-in", self.points(text)["worker"][1])
        self.assertEqual([line for line in self.log() if line.startswith("tool gateway")], ["tool gateway --dry-run"])


class DecisionCase(CutCase):
    project = SECOND

    def folder(self):
        return self.place / self.project / self.domain

    def script(self, *words, **options):
        return super().script(*words, **{"project": self.project, **options})

    def check(self, day, *words, code=0):
        self.prepare(f"{day}T17:00:00+08:00")
        return self.go("check", "--rights", self.rights, "--at", "18:00", *words, code=code, now=f"{day}T17:00:00+08:00")

    def cut_on(self, day, *words, code=0):
        return self.go("cut", *words, code=code, now=f"{day}T18:00:05+08:00")

    def evidence(self):
        return json.loads((self.folder() / "check.json").read_text())

    def stops(self):
        return [point["name"] for point in self.evidence()["points"] if point["result"] == "STOP"]


class Decision(DecisionCase):
    def test_the_check_and_the_cut_at_the_turn_of_a_month(self):
        for project in (SECOND, PROJECT):
            for day in TURN:
                with self.subTest(project=project, day=day):
                    self.project = project
                    self.change(json.loads(json.dumps({**WORLD, "proof": FIRST_NIGHT})))
                    shutil.rmtree(self.place, ignore_errors=True)
                    self.check(day, code=4)
                    self.assertEqual(self.stops(), ["proof", "month", "trial"])
                    self.assertNotIn("owner_decision", self.evidence())
                    text = self.check(day, "--owner-decision", DECISION)
                    shown = datetime.fromisoformat(day).strftime("%d/%m/%Y")
                    self.assertRegex(text, rf"GO   month    {shown} is in the (first|last) 3 working days of the month\. Owner decision: {DECISION}")
                    self.assertIn("1 loads in a row on 1 working days. Not proved: copies_iddi, price. Owner decision: ", text)
                    self.assertEqual(self.evidence()["owner_decision"], DECISION)
                    text = self.cut_on(day, "--backup", self.made)
                    self.assertIn(f"cut forecast: Owner decision: {DECISION}\n", text)
                    self.assert_rp_owns()
                    self.assertEqual(self.state()["facts"]["owner_decision"], DECISION)
                    self.assertEqual((self.folder() / "log").read_text().count(f": Owner decision: {DECISION}\n"), 2)

    def test_the_cut_refuses_another_decision(self):
        self.check(DAY)
        self.assertIn("The check has no owner decision", self.cut_on(DAY, "--backup", self.made, "--owner-decision", DECISION, code=1))
        self.set(proof=FIRST_NIGHT)
        self.check(TURN[0], "--owner-decision", DECISION)
        text = self.cut_on(TURN[0], "--backup", self.made, "--owner-decision", "Another text of the owner", code=1)
        self.assertIn(f"The check has another owner decision: {DECISION}. Nothing was changed", text)
        self.assertEqual(self.changes(), [])
        self.assertFalse((self.folder() / "state.json").exists())
        self.cut_on(TURN[0], "--backup", self.made, "--owner-decision", DECISION)
        self.assert_rp_owns()

    def test_a_cut_that_goes_on_keeps_its_decision(self):
        self.check(TURN[0], "--owner-decision", DECISION)
        self.set(kill={"refresh": "stop"})
        self.cut_on(TURN[0], "--backup", self.made, code=143)
        self.assertIn("The cut has another owner decision", self.cut_on(TURN[0], "--owner-decision", "Another text of the owner", code=1))
        self.assertEqual((self.changes(), self.state()["result"]), ([], "stopped"))
        self.assertIn(f"Owner decision: {DECISION}", self.cut_on(TURN[0]))
        self.assert_rp_owns()

    def test_a_decision_is_for_one_cut_only(self):
        def way_back():
            self.cut_on(TURN[0], "--backup", self.made)
            self.go("back", now=f"{TURN[0]}T18:12:00+08:00")

        def failed_cut():
            self.set(fail={"refresh": [1, 1]})
            self.cut_on(TURN[0], "--backup", self.made, code=1)

        first_cut = rf"{TURN[0]} 18:00:\d\d \+0800"
        for first in (way_back, failed_cut):
            with self.subTest(first=first.__name__):
                self.change(json.loads(json.dumps({**WORLD, "proof": FIRST_NIGHT})))
                shutil.rmtree(self.place, ignore_errors=True)
                self.check(TURN[0], "--owner-decision", DECISION)
                self.cut_on(TURN[0], "--backup", self.made, "--dry-run")
                self.assertNotIn("used", self.go("status"))
                first()
                self.assert_odoo_owns()
                again = dict(code=1, now=f"{TURN[0]}T18:20:00+08:00")
                text = self.go("cut", "--backup", self.made, **again)
                self.assertRegex(text, rf"The owner decision is for one cut only\. The cut of {first_cut} used it")
                self.assertEqual(self.changes(), [])
                self.assert_odoo_owns()
                self.assertRegex(self.go("status"), rf"used by the cut of {first_cut}")
                self.set(fail={})
                self.check(TURN[0], "--owner-decision", DECISION)
                self.cut_on(TURN[0], "--backup", self.made)
                self.assert_rp_owns()

    def test_a_check_without_a_decision_is_as_before(self):
        self.check(DAY)
        self.set(fail={"refresh": [1, 1]})
        self.cut_on(DAY, "--backup", self.made, code=1)
        self.set(fail={})
        self.go("cut", "--backup", self.made, now=f"{DAY}T18:20:00+08:00")
        self.assert_rp_owns()

    def test_the_decision_covers_only_the_month_and_the_nights(self):
        cases = [
            ("proof", lambda: self.set(proof={**FIRST_NIGHT, "wrong": ["approve"]}), "does not cover a wrong event: approve"),
            ("proof", lambda: self.set(proof={**FIRST_NIGHT, "loads": 0, "days": 0}), "does not cover a proof without a good load"),
            ("proof", lambda: self.set(proof={}), "The proof cannot be read"),
            ("proof", lambda: self.set(fail={"tool proof show": [1]}), "rp-service.sh tool proof show ended with 1"),
            ("owner", lambda: self.set("odoo", owner="rp"), "Both must be odoo"),
            ("runs", lambda: self.set("odoo", runs=1), "1 forecast runs are open"),
            ("guard", lambda: self.set("odoo", guard=True), "The guard is on"),
        ]
        for name, make, reason in cases:
            with self.subTest(reason=reason):
                self.change(json.loads(json.dumps({**WORLD, "proof": FIRST_NIGHT})))
                make()
                self.assertIn(reason, self.check(TURN[0], "--owner-decision", DECISION, code=4))
                self.assertEqual(self.stops(), [name, "trial"])
                self.assertIn("says STOP", self.cut_on(TURN[0], "--backup", self.made, code=1))

    def test_the_status_shows_the_decision(self):
        self.check(TURN[0], "--owner-decision", DECISION)
        self.assertRegex(self.go("status"), rf"Check: GO, .*, owner decision: {DECISION}")
        self.cut_on(TURN[0], "--backup", self.made)
        self.assertIn(f"status forecast: Owner decision of the cut: {DECISION}\n", self.go("status"))

    def test_a_text_that_is_no_decision_is_wrong_usage(self):
        for text in ("too short", "the first line\nthe second line"):
            with self.subTest(text=text):
                self.assertIn("10 characters or more", self.go("check", "--owner-decision", text, code=2))
        self.assertFalse(self.place.exists())


class DecisionOfSeasons(DecisionCase):
    domain = "seasons"

    def test_the_check_and_the_cut_at_the_turn_of_a_month(self):
        self.settings(RP_WORKER=None)
        for day in TURN:
            with self.subTest(day=day):
                self.change(json.loads(json.dumps(WORLD)))
                shutil.rmtree(self.place, ignore_errors=True)
                self.check(day, code=4)
                self.assertEqual(self.stops(), ["month", "trial"])
                self.assertNotIn("proof", self.check(day, "--owner-decision", DECISION))
                self.cut_on(day, "--backup", self.made)
                self.assert_rp_owns()


class Cut(CutCase):
    def test_the_cut(self):
        text = self.cut()
        self.assertEqual(self.changes(), CUT)
        self.assert_rp_owns()
        state = self.state()
        self.assertEqual((state["command"], state["result"]), ("cut", "done"))
        self.assertEqual({step["state"] for step in state["steps"].values()}, {"done"})
        self.assertEqual(list(state["steps"]), ["timer-off", "guard", "owner", "load", "open", "timer-on", "feed", "backup", "compare", "alarms"])
        self.assertTrue((self.rp / "alarms-timer-on").exists())
        self.assertIn(f"The menu opens it in RP: {ADDRESS}/app/", (self.folder() / "text-for-users.txt").read_text())
        self.assertIn("closed time", text)
        for line in (self.folder() / "log").read_text().splitlines():
            self.assertRegex(line, r"^2026-12-15 18:0\d:\d\d \+0800 cut forecast: ")
        self.assertIn("The owner is rp in Odoo and rp in RP", self.cut(code=1))

    def test_the_cut_needs_a_new_check(self):
        cases = [
            (dict(result="STOP"), CUT_TIME, "says STOP"),
            (dict(commit="b2" * 20), CUT_TIME, "another release"),
            (dict(image="registry.example/app:v0"), CUT_TIME, "another release"),
            (dict(time=f"{DAY} 05:59:00 +0800"), CUT_TIME, "more than 12 hours ago"),
            ({}, f"{DAY}T18:31:00+08:00", "The users know the start time"),
        ]
        self.assertIn("There is no check", self.go("cut", "--backup", self.made, code=1))
        for change, now, reason in cases:
            with self.subTest(reason=reason):
                self.ready(**change)
                self.assertIn(reason, self.go("cut", "--backup", self.made, code=1, now=now))
                self.assertEqual(self.changes(), [])
                self.assertFalse((self.folder() / "state.json").exists())

    def test_the_cut_needs_a_backup_of_odoo(self):
        self.ready()
        self.assertIn("--backup FILE", self.go("cut", code=1))
        self.made.write_text(f"NAME=demo-1.dump\nSIZE=1000\nTIME={DAY} 16:59:00 +0800\n")
        self.assertIn("more than 60 minutes before the guard", self.go("cut", "--backup", self.made, code=1))
        self.assertEqual(self.changes(), [])

    def test_the_points_are_read_again_before_the_first_change(self):
        self.set("odoo", runs=1)
        self.assertIn("These points are not ready: runs. Nothing was changed", self.cut(code=1))
        self.assertEqual(self.changes(), [])

    def test_a_key_that_odoo_refuses_stops_the_cut_before_its_first_change(self):
        self.set(refuses=True)
        text = self.cut(code=1)
        self.assertIn("Odoo refuses the saved key of rp-forecast", text)
        self.assertIn("These points are not ready: worker. Nothing was changed", text)
        self.assertEqual(self.changes(), [])
        self.assert_odoo_owns()

    def test_the_cut_waits_for_the_time_that_the_users_know(self):
        text = self.cut(now=f"{DAY}T17:59:55+08:00")
        self.assertIn("The users know the start time 18:00. The cut waits for it", text)
        self.assertGreaterEqual(self.state()["steps"]["guard"]["started"], f"{DAY} 18:00:00")

    def test_a_failure_before_the_owner_changed_goes_back_by_itself(self):
        self.set(fail={"tool guard on": [1, 1, 1]})
        text = self.cut(code=1)
        self.assertEqual(self.changes(), ["timer off refresh", *["tool guard on"] * 3, "tool guard off", "timer on refresh"])
        self.assert_odoo_owns()
        self.assertEqual((self.state()["command"], self.state()["result"]), ("abort", "done"))
        self.assertIn("The cut did not take place: guard: ", text)
        self.assertIn("Forecast is open again in Odoo", (self.folder() / "text-for-users.txt").read_text())
        self.go("cut", "--backup", self.made)
        self.assert_rp_owns()

    def test_a_failure_at_the_owner_goes_back_by_itself(self):
        for place in ("fail", "fail_after"):
            with self.subTest(place=place):
                self.set(**{place: {"app owner": [1]}})
                self.cut(code=1)
                self.assert_odoo_owns()

    def test_a_load_that_fails_early_starts_one_more_time(self):
        self.set(fail={"refresh": [3, 1]})
        self.cut()
        self.assertEqual(self.changes(), [*CUT[:3], *["refresh"] * 3, *CUT[4:]])
        self.assert_rp_owns()

    def test_a_load_that_fails_two_times_goes_back(self):
        self.set(fail={"refresh": [1, 1]})
        self.assertIn("The cut did not take place: load: The load ended with 1", self.cut(code=1))
        self.assertEqual(self.changes(), [*CUT[:3], "refresh", "refresh", *UNDO])
        self.assert_odoo_owns()

    def test_no_second_load_when_the_time_does_not_permit_it(self):
        self.set(fail={"refresh": [1]})
        self.ready(closed_minutes=5)
        self.go("cut", "--backup", self.made, code=1)
        self.assertEqual(self.changes(), [*CUT[:3], "refresh", *UNDO])
        self.assert_odoo_owns()

    def test_a_load_that_is_too_long_is_stopped(self):
        self.set(pause={"refresh": 100})
        begun = time.monotonic()
        self.cut(code=1, limits={"load": 3})
        self.assertLess(time.monotonic() - begun, 90)
        self.assert_odoo_owns()

    def test_a_load_with_an_error_after_the_swap_is_a_good_load(self):
        for change, limits in ((dict(fail_after={"refresh": [1]}), {}), (dict(pause_after={"refresh": 100}), {"load": 12})):
            with self.subTest(change=change):
                self.change(json.loads(json.dumps(WORLD)))
                self.set(**change)
                self.cut(limits=limits)
                self.assertEqual(self.changes(), CUT)
                self.assert_rp_owns()

    def test_a_difference_after_the_swap_stops_and_names_the_commands(self):
        self.set("rp", different=1)
        text = self.cut(code=1)
        self.assert_rp_owns()
        self.assertIn("Forecast 7 is not the same.", text)
        self.assertIn(f"go on with sudo bash rp-cut.sh cut --domain forecast --project {PROJECT}", text)
        self.assertIn(f"The way back is sudo bash rp-cut.sh back --domain forecast --project {PROJECT}", text)
        self.assertEqual(self.state()["result"], "failed")
        self.assertIn("RP owns Forecast already", self.go("abort", code=1))
        self.assert_rp_owns()
        self.assertEqual((self.state()["command"], self.state()["result"]), ("cut", "failed"))
        self.set("rp", different=0)
        self.go("cut")
        self.assertEqual(self.changes(), ["timer on alarms"])
        self.assertEqual(self.state()["result"], "done")

    def test_no_report_of_rp_after_the_swap_stops(self):
        self.set(sends=False)
        self.assertIn("Odoo has no report of RP since the cut", self.cut(code=1, limits={"feed": 2}))
        self.assert_rp_owns()

    def test_an_unknown_owner_of_rp_changes_nothing_more(self):
        self.set(fail={"refresh": [1, 1], "tool sql owner": [0, 0, *[1] * 400]})
        self.ready(closed_minutes=5)
        driver = self.tmp / "driver.py"
        driver.write_text(DRIVER.replace("sys.exit(cut.main", "limit = calls.Runner.limit\ncalls.Runner.limit = lambda run, seconds: limit(run, min(seconds, 8))\nsys.exit(cut.main"))
        text = self.go("cut", "--backup", self.made, code=1)
        self.assertIn("RP does not say who owns Forecast", text)
        self.assertIn("--rp-lost", text)
        self.assertEqual(self.changes(), CUT[:4])
        self.assertTrue(self.world()["odoo"]["guard"])
        self.set(fail={})
        driver.write_text(DRIVER)
        self.go("cut")
        self.assertEqual(self.changes(), CUT[3:])
        self.assert_rp_owns()

    def test_a_killed_cut_goes_on_at_the_right_step(self):
        for key in (*CUT, "tool comparison"):
            for when in ("before", "after"):
                with self.subTest(key=key, when=when):
                    self.change(json.loads(json.dumps(WORLD)))
                    shutil.rmtree(self.place, ignore_errors=True)
                    (self.rp / "refresh-timer-off").unlink(missing_ok=True)
                    self.set(kill={key: when})
                    self.cut(code=-9)
                    first = self.changes()
                    self.assertEqual(self.state()["result"], "running")
                    self.go("cut")
                    self.assert_rp_owns()
                    self.assertEqual(self.state()["result"], "done")
                    for once in ("app owner", "refresh"):
                        self.assertEqual((first + self.changes()).count(once), 2 if (key, when) == (once, "before") else 1)

    def test_a_killed_cut_waits_for_its_load(self):
        self.set(kill={"refresh": "during"}, pause={"refresh": 2})
        self.cut(code=-9)
        self.go("cut")
        self.assertNotIn("refresh", self.changes())
        self.assert_rp_owns()

    def test_a_stop_signal_keeps_the_place(self):
        self.set(kill={"refresh": "stop"})
        text = self.cut(code=143)
        self.assertIn("it goes on at the right step", text)
        self.assertEqual((self.state()["result"], self.state()["steps"]["load"]["state"]), ("stopped", "stopped"))
        self.assertIn("The command cut of", self.go("check", "--rights", self.rights, code=4))
        self.go("cut")
        self.assertEqual(self.changes(), CUT[3:])
        self.assert_rp_owns()

    def test_a_roll_or_another_cut_stops_the_start(self):
        roll = self.hold(self.fs / "root/grey-oracle.lock")
        self.assertIn("BUSY: A roll holds /root/grey-oracle.lock", self.cut(code=3))
        roll.close()
        own = self.fs / f"run/lock/perodua-rp-cut-{PROJECT}.lock"
        own.write_text("4711\n")
        self.hold(own)
        self.assertIn("sudo kill -TERM 4711", self.cut(code=3))
        self.assertEqual(self.changes(), [])

    def test_a_dry_run_changes_nothing(self):
        before = self.world()
        text = self.cut_dry("cut", "--backup", self.made)
        self.assertIn("load      RP is the owner, with the rows of Odoo", text)
        self.assertEqual([line for line in self.log() if line.startswith("tool gateway")], ["tool gateway --dry-run"])
        self.assertEqual((self.world(), self.changes()), (before, []))
        self.assertFalse((self.folder() / "state.json").exists())
        self.assertFalse((self.folder() / "log").exists())
        self.assertIn("guard", self.cut_dry("abort"))
        self.cut()
        before = self.world()
        self.assertIn("Forecast goes back to Odoo", self.cut_dry("back"))
        self.assertEqual((self.world(), self.changes()), (before, []))

    def cut_dry(self, *words):
        self.ready()
        text = self.go(*words, "--dry-run")
        self.assertIn(f"DRY-RUN: {words[0]} would do these steps. Nothing was changed", text)
        return text


class Key(CutCase):
    def setUp(self):
        super().setUp()
        self.set(keys={"odoo": None, "rp": None})
        self.set("rp", key="missing")
        self.shown = []

    def key(self, *words, **options):
        self.shown.append(self.go("key", *words, **options))
        return self.shown[-1]

    def secrets(self):
        file = self.tmp / "given"
        return file.read_text().split() if file.exists() else []

    def is_equal(self):
        keys = self.world()["keys"]
        return bool(keys["odoo"]) and keys["odoo"] == keys["rp"]

    def assert_no_trace(self):
        files = {path: path.read_bytes() for path in self.tmp.rglob("*") if path.is_file() and path != self.tmp / "given"}
        self.assertIn(self.tmp / "called", files)
        self.assertIn(self.folder() / "log", files)
        self.assertTrue(self.secrets())
        for secret in self.secrets():
            for form in (secret, base64.b64encode(f"rp-forecast:{secret}".encode()).decode()):
                for text in self.shown:
                    self.assertNotIn(form, text)
                for path, data in files.items():
                    self.assertNotIn(form.encode(), data, path)

    def wait_for_the_last_program(self):
        with open(self.fs / "root/grey-oracle.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)

    def assert_a_new_run_is_enough(self):
        self.set(fail={}, fail_after={}, kill={}, refuses=False)
        self.assertIn("Odoo and RP have a new key", self.key())
        self.assertTrue(self.is_equal())
        self.assert_no_trace()

    def test_the_key_goes_into_both_sides_and_is_proved(self):
        text = self.key()
        self.assertEqual(self.log(), ["app look", "app account", "tool sql owner", "tool gateway --dry-run", *KEY, "tool gateway"])
        self.assertIn("Odoo and RP have a new key. Odoo takes the saved key of rp-forecast and refuses a wrong key.\n", text)
        self.assertTrue(self.is_equal())
        self.assertRegex(self.secrets()[0], r"^[0-9a-f]{64}$")
        self.assertFalse((self.folder() / "state.json").exists())
        self.assert_no_trace()

    def test_a_second_run_replaces_the_key(self):
        for _ in range(2):
            self.key()
            self.assertTrue(self.is_equal())
        first, second = self.secrets()
        self.assertNotEqual(first, second)
        self.assertEqual(self.world()["keys"]["rp"], hashlib.sha256(second.encode()).hexdigest())
        self.assert_no_trace()

    def test_the_check_goes_after_the_key(self):
        words = ("check", "--rights", self.rights, "--at", "18:00")
        self.assertIn("STOP worker", self.go(*words, code=4, now=CHECK_TIME))
        self.key(now=CHECK_TIME)
        self.assertIn("GO   worker", self.go(*words, now=CHECK_TIME))

    def test_each_stop_before_the_first_change(self):
        cases = [
            (lambda: self.set("odoo", missing=["perodua_rp_feed"]), "The App has no table perodua_rp_feed"),
            (lambda: self.set(account={}), "The App has no account rp-forecast for Forecast"),
            (lambda: self.set("account", login="somebody"), "The App has no account rp-forecast for Forecast"),
            (lambda: self.set("account", active=False), "The account rp-forecast is not active in Odoo"),
            (lambda: self.set("account", consumer=False), "The account rp-forecast cannot send Forecast"),
            (lambda: self.set("account", source="WOM"), "Odoo has the source WOM"),
            (lambda: self.set("account", kinds="rp.seasons.rows, rp.forecast.rows"), "and the kinds rp.seasons.rows, rp.forecast.rows for it"),
            (lambda: self.settings(RP_SOURCE_DATABASE="other"), "The App uses another database."),
            (lambda: self.set("odoo", owner="rp"), "The owner of Forecast is rp in Odoo and odoo in RP"),
            (lambda: self.set("rp", owner="rp"), "The owner of Forecast is odoo in Odoo and rp in RP"),
            (lambda: self.set(fail={"tool sql owner": [1]}), "rp-service.sh tool sql owner ended with 1"),
            (lambda: self.set(fail={"tool gateway --dry-run": [2]}), f"The RP service in {self.rp} is of an older kit"),
            (lambda: self.set(fail={"tool gateway --dry-run": [1]}), "rp-service.sh tool gateway --dry-run ended with 1"),
            (lambda: self.set("rp", up=False), "ended with 1"),
        ]
        for make, reason in cases:
            for more in ((), ("--dry-run",)):
                with self.subTest(reason=reason, more=more):
                    self.change(json.loads(json.dumps(WORLD)))
                    self.settings()
                    make()
                    text = self.key(*more, code=1)
                    self.assertIn(reason, text)
                    self.assertIn(". No key was made. Nothing was changed\n", text)
                    self.assertEqual((self.changes(), self.secrets()), ([], []))

    def test_no_new_key_while_rp_owns_the_domain(self):
        self.change(json.loads(json.dumps(WORLD)))
        self.cut()
        text = self.key(code=1)
        self.assertIn("a new key is a change of a running system", text)
        self.assertIn(f"run sudo bash rp-service.sh tool gateway --project {PROJECT}", text)
        self.assertIn(f"first bring the domain back with sudo bash rp-cut.sh back --domain forecast --project {PROJECT}", text)
        self.assertEqual((self.changes(), self.secrets()), ([], []))
        self.go("back")
        self.assert_a_new_run_is_enough()

    def test_no_new_key_in_the_middle_of_another_command(self):
        self.change(json.loads(json.dumps(WORLD)))
        self.set(kill={"refresh": "stop"})
        self.cut(code=143)
        before = self.state()
        text = self.key(code=1)
        self.assertIn(f"is not at its end. First run sudo bash rp-cut.sh cut --domain forecast --project {PROJECT}. No key was made", text)
        self.assertEqual((self.changes(), self.secrets(), self.state()), ([], [], before))

    def test_a_roll_or_another_command_stops_the_start(self):
        own = f"run/lock/perodua-rp-cut-{PROJECT}.lock"
        cases = [("root/grey-oracle.lock", "BUSY: A roll holds /root/grey-oracle.lock. No key was made. Nothing was changed"),
                 (f"run/lock/{PROJECT}.lock", "BUSY: Another command of rp-service.sh runs. No key was made. Nothing was changed"),
                 (own, "BUSY: another rp-cut.sh runs")]
        for name, reason in cases:
            with self.subTest(name=name):
                held = self.hold(self.fs / name)
                self.assertIn(reason, self.key(code=3))
                self.assertEqual((self.log(), self.secrets()), ([], []))
                held.close()
        self.hold(self.fs / "root/uat.lock")
        self.key()

    def test_a_service_that_moved_to_the_other_app_holds_the_lock_of_that_app(self):
        self.settings(RP_APP_DIR="/opt/perodua-app-uat")
        self.set(roll="uat.lock")
        roll = self.hold(self.fs / "root/uat.lock")
        self.assertIn("BUSY: A roll holds /root/uat.lock. No key was made. Nothing was changed", self.key(code=3))
        self.assertEqual((self.log(), self.secrets()), ([], []))
        roll.close()
        self.hold(self.fs / "root/grey-oracle.lock")
        self.key()
        self.assertTrue(self.is_equal())

    def test_a_release_without_a_worker_is_named(self):
        (self.rp / "beside.yml").write_text("services:\n  api:\n    image: service\n")
        for more in ((), ("--dry-run",)):
            with self.subTest(more=more):
                text = self.key(*more, code=1)
                self.assertIn(f"The RP service has the release {COMMIT[:12]}, which cannot own Forecast: it has no worker", text)
                self.assertIn(f"First run sudo bash rp-service.sh update --project {PROJECT} with a later release. No key was made. Nothing was changed", text)
                self.assertEqual((self.changes(), self.secrets()), ([], []))

    def test_odoo_that_does_not_take_the_key(self):
        for place in ("fail", "fail_after"):
            with self.subTest(place=place):
                self.set(**{place: {"app key": [1]}})
                text = self.key(code=1)
                self.assertIn("odoo: FAILED. The App gave no answer to key (exit 1): ERROR: made by the test. Odoo can have a new key now", text)
                self.assertIn(f"and RP has its old one. {KEY_AGAIN}\n", text)
                self.assertNotIn("Nothing was changed", text)
                self.assertEqual(self.changes(), KEY[:1])
                self.assert_a_new_run_is_enough()

    def test_a_failed_write_into_the_volume_needs_only_a_new_run(self):
        for place in ("fail", "fail_after"):
            with self.subTest(place=place):
                self.set(**{place: {"gateway-key": [1]}})
                text = self.key(code=1)
                self.assertIn("rp: FAILED. rp-service.sh gateway-key ended with 1: ERROR: made by the test", text)
                self.assertIn(f"Odoo has a new key, and RP can have its old one. {KEY_AGAIN}\n", text)
                self.assertEqual(self.changes(), KEY)
                self.assertNotIn("tool gateway", self.log())
                self.assert_a_new_run_is_enough()

    def test_a_busy_rp_service_gets_the_key_a_little_later(self):
        self.set(fail={"gateway-key": [3, 3]})
        self.key()
        self.assertEqual(self.changes(), [*KEY[:1], *["gateway-key"] * 3])
        self.assertTrue(self.is_equal())
        self.assert_no_trace()

    def test_a_key_that_odoo_refuses_is_an_error(self):
        self.set(refuses=True)
        text = self.key(code=1)
        self.assertIn("proof: FAILED. rp-service.sh tool gateway ended with 1: ERROR: Odoo refuses the saved key of rp-forecast (HTTP 401). Odoo and RP", text)
        self.assertIn(f"have the same new key, and it has no proof. {KEY_AGAIN}\n", text)
        self.assertNotIn("have a new key", text)
        self.assert_a_new_run_is_enough()

    def test_a_stop_says_what_changed(self):
        cases = [("app look", "Nothing was changed"), ("app key", "Odoo can have a new key now, and RP has its old one"),
                 ("gateway-key", "Odoo has a new key, and RP can have its old one"), ("tool gateway", "Odoo and RP have the same new key, and it has no proof")]
        for key, left in cases:
            with self.subTest(key=key):
                self.set(kill={key: "stop"})
                self.assertIn(f"Stopped by a signal. {left}", self.key(code=143))
                self.assert_a_new_run_is_enough()

    def test_a_killed_run_needs_only_a_new_run(self):
        for key in (*KEY, "tool gateway"):
            for when in ("before", "after"):
                with self.subTest(key=key, when=when):
                    self.set(kill={key: when})
                    self.key(code=-9)
                    self.wait_for_the_last_program()
                    self.assert_a_new_run_is_enough()

    def test_a_dry_run_makes_no_key(self):
        before = self.world()
        text = self.key("--dry-run")
        self.assertIn("DRY-RUN: key would do these steps. Nothing was changed", text)
        self.assertIn("odoo      a new key of rp-forecast in Odoo", text)
        self.assertEqual((self.world(), self.changes(), self.secrets()), (before, [], []))
        self.assertFalse((self.folder() / "log").exists())


class KeyOfSeasons(CutCase):
    domain = "seasons"

    def test_the_season_events_have_no_key(self):
        for more in ((), ("--dry-run",)):
            self.assertIn("Season Events need no key: RP sends no report of them to Odoo. Nothing was changed", self.go("key", *more, code=1))
            self.assertEqual(self.log(), [])


class Abort(CutCase):
    def stopped(self):
        self.set(kill={"refresh": "stop"})
        self.cut(code=143)

    def test_the_abort_of_a_stopped_cut(self):
        self.stopped()
        self.assertIn("The abort is done", self.go("abort"))
        self.assertEqual(self.changes(), UNDO)
        self.assert_odoo_owns()

    def test_the_abort_stops_a_load_that_is_left(self):
        self.stopped()
        self.set(loads=["load1"])
        self.go("abort")
        self.assertEqual(self.changes(), ["docker stop", *UNDO])
        self.assert_odoo_owns()

    def test_the_abort_without_a_cut(self):
        self.set("odoo", guard=True)
        self.go("abort")
        self.assertEqual(self.changes(), ["tool guard off"])
        self.assert_odoo_owns()

    def test_the_owner_is_never_odoo_while_the_guard_is_on(self):
        self.stopped()
        self.set(fail={"tool guard off": [1, 1], "app guard_off": [1]})
        self.assertIn("The abort stops at the step guard", self.go("abort", code=1))
        self.assertEqual((self.world()["odoo"]["owner"], self.world()["odoo"]["guard"]), ("rp", True))
        self.assertIn("Run sudo bash rp-cut.sh abort", self.go("cut", code=1))
        self.set(fail={"tool guard off": [1, 1]})
        self.go("abort")
        self.assertEqual(self.changes(), ["tool guard off", "tool guard off", "app guard_off", "app owner", "timer on refresh"])
        self.assert_odoo_owns()

    def test_a_killed_abort_goes_on(self):
        for key in UNDO:
            for when in ("before", "after"):
                with self.subTest(key=key, when=when):
                    self.change(json.loads(json.dumps(WORLD)))
                    shutil.rmtree(self.place, ignore_errors=True)
                    (self.rp / "refresh-timer-off").unlink(missing_ok=True)
                    self.stopped()
                    self.set(kill={key: when})
                    self.go("abort", code=-9)
                    self.go("abort")
                    self.assert_odoo_owns()

    def test_the_abort_after_a_complete_cut_changes_nothing(self):
        self.cut()
        self.assertIn("RP owns Forecast already", self.go("abort", code=1))
        self.assertEqual(self.changes(), [])
        self.assert_rp_owns()
        self.assertEqual((self.state()["command"], self.state()["result"]), ("cut", "done"))
        self.go("back")
        self.assert_odoo_owns()


class Back(CutCase):
    def setUp(self):
        super().setUp()
        self.cut()
        self.set("rp", number=90)
        self.set("odoo", highest=88)

    def test_the_way_back(self):
        self.set("rp", runs=[1, 0], waiting=[5, 2, 0])
        text = self.go("back", now="2027-01-04T10:00:00+08:00")
        self.assertEqual(self.changes(), BACK)
        self.assert_odoo_owns()
        self.assertEqual(self.world()["odoo"]["number"], 90)
        self.assertTrue(self.world()["rp"]["pages"])
        self.assertIn("Closed time for the users", text)
        self.assertEqual((self.state()["command"], self.state()["result"]), ("back", "done"))
        self.assertIn("There is nothing to bring back", self.go("back", code=1))

    def test_the_number_of_odoo_never_goes_down(self):
        self.set("odoo", number=120)
        self.go("back")
        self.assertEqual(self.world()["odoo"]["number"], 120)

    def test_a_failure_before_the_end_of_rp_opens_the_pages_again(self):
        cases = [
            (lambda: self.set("rp", different=2), "compare", ["timer off refresh", "api stop", "api start", "timer on refresh"]),
            (lambda: self.set("rp", refused=3), "sent", []),
            (lambda: self.set(fail={"owner forecast odoo": [1]}), "close", ["timer off refresh", "api stop", "owner forecast odoo", "api start", "timer on refresh"]),
        ]
        for make, step, changes in cases:
            with self.subTest(step=step):
                self.set("rp", different=0, refused=0)
                make()
                text = self.go("back", code=1)
                self.assertIn(f"{step}: FAILED", text)
                self.assertIn("RP is still the owner, and the users work in RP", text)
                self.assertEqual(self.changes(), changes)
                self.assert_rp_owns()
                self.assertTrue(self.world()["rp"]["pages"])
                self.assertEqual(self.state()["result"], "undone")

    def test_a_failure_after_the_end_of_rp_goes_on(self):
        self.set(fail={"app number": [1]})
        self.assertIn("The way back stops at the step series", self.go("back", code=1))
        self.assertIn("is not at its end", self.go("abort", code=1))
        self.go("back")
        self.assertEqual(self.changes(), BACK[3:])
        self.assert_odoo_owns()

    def test_a_killed_way_back_goes_on(self):
        for key in BACK:
            for when in ("before", "after"):
                with self.subTest(key=key, when=when):
                    self.change(json.loads(json.dumps(WORLD)))
                    shutil.rmtree(self.place, ignore_errors=True)
                    self.cut()
                    self.set(kill={key: when})
                    self.go("back", code=-9)
                    self.go("back")
                    self.assert_odoo_owns()
                    self.assertTrue(self.world()["rp"]["pages"])

    def test_rows_that_stay_do_not_go_on(self):
        self.set("rp", waiting=[4] * 5000)
        text = self.go("back", code=1, limits={"sent": 2})
        self.assertIn("4 rows of RP still wait for Odoo", text)
        self.assertEqual(self.changes(), [])
        self.assert_rp_owns()


class Lost(CutCase):
    def setUp(self):
        super().setUp()
        self.cut()
        self.set("odoo", highest=88)

    def lose(self):
        self.set("rp", up=False, owner="odoo")

    def test_rp_that_answers_is_not_lost(self):
        self.assertIn("RP answers, and its owner record says rp", self.go("back", "--rp-lost", code=1))
        self.assertEqual(self.changes(), [])

    def test_the_way_back_without_rp(self):
        self.lose()
        self.assertIn("add --rp-lost", self.go("back", code=1))
        text = self.go("back", "--rp-lost")
        self.assertEqual(self.changes(), ["stop", "app number", "app guard_off", "app owner"])
        self.assertIn("Odoo has the changes of RP up to batch 1", text)
        self.assert_odoo_owns()
        self.assertEqual(self.world()["odoo"]["number"], 1_000_088)

    def test_the_way_back_without_the_folder_of_rp(self):
        shutil.rmtree(self.rp)
        text = self.go("back", "--rp-lost", code=1)
        self.assertIn(f"first run sudo docker stop $(sudo docker ps --quiet --filter label=com.docker.compose.project={PROJECT})", text)
        self.assertEqual(self.changes(), [])
        self.set("rp", pages=False)
        text = self.go("back", "--rp-lost")
        self.assertIn("Docker stops the containers", text)
        self.assertEqual(self.changes(), ["docker stop", "app number", "app guard_off", "app owner"])
        self.set("rp", owner="odoo")
        self.assert_odoo_owns()

    def test_a_killed_way_back_without_rp_goes_on(self):
        self.lose()
        self.set(kill={"app guard_off": "after"})
        self.go("back", "--rp-lost", code=-9)
        self.assertIn("--rp-lost", self.go("back", code=1))
        self.go("back", "--rp-lost")
        self.assertEqual(self.changes(), ["stop", "app guard_off", "app owner"])
        self.assert_odoo_owns()

    def test_a_way_back_that_lost_rp_in_the_middle(self):
        self.set(fail={"app number": [1]})
        self.go("back", code=1)
        self.lose()
        self.go("back", "--rp-lost")
        self.assertEqual(self.changes(), ["stop", "app number", "app guard_off", "app owner", "timer on refresh"])
        self.assert_odoo_owns()


class Seasons(CutCase):
    domain = "seasons"

    def test_the_points_of_the_pilot(self):
        self.settings(RP_WORKER=None)
        text = self.go("check", "--rights", self.rights, "--at", "18:00", now=CHECK_TIME)
        for name in ("worker", "runs", "proof"):
            self.assertNotRegex(text, rf"GO   {name} ")
        self.assertIn("Season Events is read only from 18:00", text)

    def test_the_cut_and_the_way_back(self):
        self.settings(RP_WORKER=None)
        self.cut()
        self.assertEqual(self.changes(), CUT[:-1])
        self.assertEqual(self.log().count("events"), 1)
        self.assert_rp_owns()
        self.set(events={"same": 2, "changed": [4], "added": 1, "removed": []})
        text = self.go("back")
        self.assertIn("written: 1 changed, 1 new, 0 removed", text)
        self.assertEqual(self.changes(), ["timer off refresh", "events --apply", "tool guard off", "app owner", "timer on refresh"])
        self.assert_odoo_owns()

    def test_rows_that_are_not_equal_after_the_cut_stop(self):
        self.set(events={"same": 2, "changed": [4], "added": 0, "removed": []})
        self.assertIn("The Season Events of RP and Odoo are not equal", self.cut(code=1))
        self.assert_rp_owns()

    def test_rp_without_a_good_load_keeps_the_rows_of_odoo(self):
        self.cut()
        self.set(events={"same": 0, "changed": [1], "added": 0, "removed": [], "refused": "The rows differ. Load RP again before a return."})
        self.assertIn("Load RP again before a return", self.go("back", code=1))
        self.assertNotIn("events --apply", self.log())
        self.assert_rp_owns()

    def test_the_way_back_without_rp_names_the_loss(self):
        self.cut()
        self.set("rp", up=False, owner="odoo")
        self.assertIn("Later changes are lost", self.go("back", "--rp-lost"))
        self.assertEqual(self.changes(), ["stop", "app guard_off", "app owner"])
        self.assert_odoo_owns()


class Status(CutCase):
    def test_the_status_shows_the_place_and_the_next_command(self):
        self.assertIn("no command ran yet", self.go("status"))
        self.set("rp", different=1)
        self.cut(code=1)
        held = self.hold(self.fs / f"run/lock/perodua-rp-cut-{PROJECT}.lock")
        self.assertIn("The command runs now", self.go("status"))
        held.close()
        before = (self.folder() / "log").read_text()
        text = self.go("status")
        for part in ("compare   failed", "Odoo: owner rp since", "guard on, 4 triggers", "RP: owner rp since", "Check: GO", "is not at its end. Run"):
            self.assertIn(part, text)
        self.assertEqual((self.folder() / "log").read_text(), before)
        self.set("rp", up=False)
        self.assertIn("RP: rp-service.sh tool sql owner ended with 1", self.go("status"))

    def test_the_status_beside_a_running_cut_disturbs_nothing(self):
        self.ready()
        self.set(pause={"refresh": 3})
        command = self.script("cut", "--backup", self.made)
        running = subprocess.Popen(command, env=self.environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(running.kill)
        output = []
        reader = threading.Thread(target=lambda: output.append(running.stdout.read()))
        reader.start()
        end = time.monotonic() + 60
        while "refresh" not in ((self.tmp / "log").read_text().splitlines() if (self.tmp / "log").exists() else []) and time.monotonic() < end:
            time.sleep(0.05)
        result = subprocess.run(self.script("status"), env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertIn("The command runs now", result.stdout)
        self.assertEqual(running.wait(120), 0)
        reader.join(10)
        running.stdout.close()
        self.assertIn("The cut is done", output[0])
        self.assert_rp_owns()


class Twice(CutCase):
    def begin(self, *words, **options):
        command = self.script(*words, **options)
        begun = subprocess.Popen(command, env=self.environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(begun.stdout.close)
        self.addCleanup(begun.kill)
        return begun

    def test_of_copies_that_start_at_the_same_time_one_works(self):
        self.ready()
        begun = [self.begin("cut", "--backup", self.made) for _ in range(4)]
        found = {copy.communicate(timeout=180)[0]: copy.returncode for copy in begun}
        self.assertEqual(sorted(copy.returncode for copy in begun), [0, 3, 3, 3], found)
        self.assertEqual(self.changes(), CUT)
        self.assertFalse((self.tmp / "violations").exists())
        self.assert_rp_owns()

    def test_no_other_command_runs_beside_a_cut(self):
        self.ready()
        shutil.copytree(self.folder(), self.place / SECOND / self.domain)
        self.set(pause={"refresh": 25})
        running = self.begin("cut", "--backup", self.made)
        end = time.monotonic() + 90
        while "refresh" not in ((self.tmp / "log").read_text().splitlines() if (self.tmp / "log").exists() else []) and time.monotonic() < end:
            time.sleep(0.05)
        cases = [(["cut", "--backup", self.made], PROJECT, "another rp-cut.sh runs"), (["abort"], PROJECT, "another rp-cut.sh runs"),
                 (["back"], PROJECT, "another rp-cut.sh runs"), (["back", "--rp-lost"], PROJECT, "another rp-cut.sh runs"),
                 (["check"], PROJECT, "another rp-cut.sh runs"), (["cut", "--backup", self.made], SECOND, "A roll holds /root/grey-oracle.lock")]
        for words, project, reason in cases:
            with self.subTest(words=words[0], project=project):
                other = self.begin(*words, project=project)
                self.assertIn(reason, other.communicate(timeout=60)[0])
                self.assertEqual(other.returncode, 3)
        self.assertIsNone(running.poll())
        text = running.communicate(timeout=180)[0]
        self.assertEqual(running.returncode, 0, text)
        self.assertEqual(self.changes(), CUT)
        self.assertFalse((self.tmp / "violations").exists())
        self.assert_rp_owns()


def new_bash():
    found = subprocess.run(["bash", "-c", "echo $((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1]))"], capture_output=True, text=True)
    return found.returncode == 0 and int(found.stdout) >= 404


@unittest.skipUnless(new_bash(), "needs Bash 4.4 or later")
class Usage(unittest.TestCase):
    def run_script(self, *words, **env):
        return subprocess.run(["bash", str(SCRIPT), *words], env=dict(os.environ, **env), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def test_wrong_calls(self):
        good = ["--domain", "forecast", "--project", PROJECT]
        cases = [([], "Usage"), (["go", *good], "Unknown command: go"), (["cut"], "Give --domain"), (["cut", "--domain", "orders"], "Give --domain"),
                 (["cut", "--domain", "forecast"], "Give --project"), (["cut", *good, "--rp-lost"], "--rp-lost does not belong to cut"),
                 (["check", *good, "--backup", "x"], "--backup does not belong to check"), (["key", *good, "--rights", "x"], "--rights does not belong to key"), (["status", *good, "--dry-run"], "--dry-run does not belong to status"),
                 (["back", *good, "--at"], "Missing value for --at"), (["back", *good, "now"], "Unknown argument: now"),
                 (["back", *good, "--owner-decision", DECISION], "--owner-decision does not belong to back"),
                 (["check", *good, "--owner-decision", ""], "Empty value for --owner-decision")]
        for words, text in cases:
            with self.subTest(words=words):
                result = self.run_script(*words)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(text, result.stderr)
        self.assertIn("KIT_NON_INTERACTIVE must be 1", self.run_script("status", *good, KIT_NON_INTERACTIVE="yes").stderr)
        self.assertEqual(self.run_script("--help").returncode, 0)

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0, "needs root")
    def test_the_program_gets_the_options(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("docker", "curl"):
                (Path(folder) / name).write_text("#!/bin/sh\n")
                (Path(folder) / name).chmod(0o755)
            words = ["cut", "--non-interactive", "--domain", "forecast", "--project", PROJECT, "--dir", f"{folder}/cut", "--rp-dir", f"{folder}/rp", "--backup", "x"]
            result = self.run_script(*words, PATH=f"{folder}:{os.environ['PATH']}")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"There are no settings of the RP service in {folder}/rp", result.stderr)


@unittest.skipUnless(new_bash(), "needs Bash 4.4 or later")
class RightsReport(unittest.TestCase):
    def report(self, block, accounts=None):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            (place / "bin").mkdir()
            (place / f"opt/{SECOND}/reports").mkdir(parents=True)
            (place / "run/lock").mkdir(parents=True)
            for name in ("docker", "chown", "flock"):
                (place / "bin" / name).write_text(f'#!/bin/sh\nprintf "%s\\n" "{name} $*" >> {place}/calls\n[ "$1" != ps ] || echo app\n')
                (place / "bin" / name).chmod(0o755)
            block = block.replace("/opt/", f"{place}/opt/").replace("/run/lock/", f"{place}/run/lock/")
            if accounts:
                self.assertEqual(block.count("E=()\n"), 1)
                block = block.replace("E=()\n", accounts)
            result = subprocess.run(["bash", "-c", block], env=dict(os.environ, PATH=f"{place}/bin:{os.environ['PATH']}"),
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            return (place / "calls").read_text().splitlines()

    def test_the_commands_of_the_guide_with_and_without_named_accounts(self):
        guide = (SCRIPTS.parent / "docs/rp-cut.md").read_text().partition("### The rights report")[2].partition("## 2. Check")[0]
        blocks = [part.partition("```")[0] for part in guide.split("```bash\n")[1:]]
        self.assertEqual(len(blocks), 2, "the guide names no accounts without a role")
        for accounts, end in ((None, ""), (blocks[1], " --no-forecast 101 --no-forecast 102 --not-signed-in-since 2026-12-01")):
            with self.subTest(accounts=accounts):
                calls = self.report(blocks[0], accounts)
                self.assertEqual(sum("odoo shell -c" in line for line in calls), 1)
                last = calls[-1]
                self.assertRegex(last, rf"-m tools\.odoo_exit\.cut_rights --domain forecast --odoo /reports/rights-odoo-\S+ --report /reports/rights-\S+{end}$")


@unittest.skipUnless(os.environ.get("RP_CUT_PG") and importlib.util.find_spec("psycopg2"), "needs RP_CUT_PG and psycopg2")
class Tables(unittest.TestCase):
    MADE = """
        DROP SCHEMA IF EXISTS rp_exit CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE SCHEMA rp_exit;
        CREATE TABLE perodua_domain_owner(domain text, owner text, address text, since timestamp);
        CREATE TABLE perodua_forecast(id serial PRIMARY KEY, rm_value float);
        CREATE TABLE product_template(id serial PRIMARY KEY, boost float);
        CREATE TABLE perodua_season_event(id serial PRIMARY KEY, name text);
        CREATE TABLE perodua_forecast_generation_run(id serial PRIMARY KEY, state text);
        CREATE TABLE perodua_demand_load(id serial PRIMARY KEY, state text);
        CREATE TABLE perodua_rp_decision(id serial PRIMARY KEY);
        CREATE TABLE perodua_rp_feed(domain text, epoch text, last_number int, missing_numbers jsonb, reported_at timestamp, waiting_count int,
            refused_count int, oldest_waiting timestamp);
        CREATE TABLE orm_signaling_stable(id serial PRIMARY KEY);
        CREATE TABLE ir_model_data(module text, name text, model text, res_id int);
        CREATE TABLE ir_module_module(name text, state text, latest_version text);
        INSERT INTO ir_module_module VALUES ('perodua_forecast', 'installed', '19.0.1.118.0'), ('perodua_demand_load', 'uninstalled', NULL);
        CREATE TABLE res_partner(id int, perodua_gateway_consumer bool, perodua_gateway_source text, perodua_gateway_kinds text);
        CREATE TABLE res_users(id int, login text, active bool, partner_id int);
        INSERT INTO ir_model_data VALUES ('perodua_gateway', 'user_rp_forecast', 'res.users', 7), ('perodua_gateway', 'user_rp_forecast', 'res.partner', 8);
        INSERT INTO res_users VALUES (7, 'rp-forecast', true, 70), (8, 'somebody', true, 80);
        INSERT INTO res_partner VALUES (70, true, 'RP', 'rp.forecast.rows,rp.forecast.decision'), (80, NULL, NULL, NULL);
        INSERT INTO perodua_forecast(rm_value) SELECT 1 FROM generate_series(1, 5);
        INSERT INTO perodua_forecast(id, rm_value) VALUES (50, 1);
        INSERT INTO perodua_forecast_generation_run(state) VALUES ('queued'), ('completed');
        INSERT INTO perodua_demand_load(state) VALUES ('done'), ('failed'), ('running'), ('uploaded');
        INSERT INTO perodua_domain_owner VALUES ('forecast', 'rp', 'https://rp.example.com/rp', '2026-12-15 10:00:05');
        INSERT INTO perodua_rp_feed VALUES ('forecast', '2026-12-15T10:00:05Z', 7, NULL, '2026-12-15 10:01:00', 2, 0, NULL);
        INSERT INTO orm_signaling_stable DEFAULT VALUES;
        CREATE FUNCTION rp_exit.domain_guard() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RAISE EXCEPTION ''guarded''; END';
        CREATE TRIGGER rp_domain_owner BEFORE INSERT OR UPDATE OR DELETE ON perodua_forecast FOR EACH ROW EXECUTE FUNCTION rp_exit.domain_guard('forecast', 'rm_value');
        CREATE TRIGGER rp_domain_owner_truncate BEFORE TRUNCATE ON perodua_forecast FOR EACH STATEMENT EXECUTE FUNCTION rp_exit.domain_guard('forecast');
        CREATE TRIGGER rp_domain_owner BEFORE UPDATE OF boost ON product_template FOR EACH ROW EXECUTE FUNCTION rp_exit.domain_guard('forecast');
        CREATE TRIGGER rp_domain_owner BEFORE INSERT OR UPDATE OR DELETE ON perodua_season_event FOR EACH ROW EXECUTE FUNCTION rp_exit.domain_guard('seasons');
    """

    MARK = "A throwaway database of the rp-cut tests"

    def setUp(self):
        import psycopg2

        self.connect = lambda name="test": psycopg2.connect(os.environ["RP_CUT_PG"], application_name=name)
        self.tables = load_module("odoo_tables")
        self.conn = self.connect()
        self.addCleanup(self.conn.close)
        with self.conn, self.conn.cursor() as cursor:
            self.take_only_an_empty_database(cursor)
            cursor.execute(self.MADE)

    def take_only_an_empty_database(self, cursor):
        cursor.execute("""SELECT d.datname, shobj_description(d.oid, 'pg_database'), (SELECT count(*) FROM pg_class c JOIN pg_namespace n
            ON n.oid = c.relnamespace WHERE n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema')
            FROM pg_database d WHERE d.datname = current_database()""")
        name, mark, count = cursor.fetchone()
        if count and mark != self.MARK:
            raise RuntimeError(f"RP_CUT_PG names {name} with {count} tables and indexes. These tests delete all tables: give an empty database")
        self.mark(cursor, name, self.MARK)

    def mark(self, cursor, name, text):
        from psycopg2 import sql

        cursor.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(name), sql.Literal(text)))

    def test_a_database_with_other_tables_is_refused(self):
        def name_it(text):
            with self.conn, self.conn.cursor() as cursor:
                self.mark(cursor, self.conn.info.dbname, text)

        name_it(None)
        self.addCleanup(name_it, self.MARK)
        other = Tables("test_look")
        self.addCleanup(other.doCleanups)
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("CREATE TABLE kept(id int)")
        with self.assertRaisesRegex(RuntimeError, "These tests delete all tables"):
            other.setUp()
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.kept') IS NOT NULL")
            self.assertTrue(cursor.fetchone()[0])

    def ask(self, action, domain="forecast", **more):
        with self.conn, self.conn.cursor() as cursor:
            return self.tables.ACTIONS[action](cursor, {"domain": domain, **more})

    def test_look(self):
        found = self.ask("look")
        self.assertEqual((found["owner"], found["since"], found["guards"], found["runs"]), ("rp", "2026-12-15T10:00:05+00:00", 3, 1))
        self.assertEqual(found["demand_loads"], 2)
        self.assertEqual(found["owners"], {"forecast": {"owner": "rp", "since": "2026-12-15T10:00:05+00:00"}})
        self.assertEqual((found["rows"], found["highest"], found["number"], found["signals"], found["missing_tables"]), (6, 50, 5, 1, []))
        self.assertEqual({key: found["feed"][key] for key in ("epoch", "last_number", "waiting", "missing")},
                         {"epoch": "2026-12-15T10:00:05Z", "last_number": 7, "waiting": 2, "missing": 0})
        found = self.ask("look", "seasons")
        self.assertEqual((found["owner"], found["guards"], found["rows"], found["runs"]), (None, 1, 0, 0))
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("DROP TABLE perodua_rp_feed, perodua_domain_owner")
        found = self.ask("look")
        self.assertEqual((found["missing_tables"], found["owner"], found["feed"]), (["perodua_domain_owner", "perodua_rp_feed"], None, None))

    def test_the_account_of_rp(self):
        self.assertEqual(self.ask("account", account="perodua_gateway.user_rp_forecast"), ACCOUNT)
        self.assertEqual(self.ask("account", account="perodua_gateway.user_rp_orders"), {})

    def test_the_state_of_a_module(self):
        for name, state, version in (("perodua_forecast", "installed", "19.0.1.118.0"), ("perodua_demand_load", "uninstalled", None), ("other", None, None)):
            with self.subTest(name=name):
                self.assertEqual(self.ask("module", module=name), {"state": state, "version": version})

    def test_the_next_forecast_is_above_each_number(self):
        for floor, gap, wanted in ((0, 0, 50), (90, 0, 90), (10, 0, 90), (90, 1000, 1090), (90, 1000, 1090)):
            with self.subTest(floor=floor, gap=gap):
                self.assertEqual(self.ask("number", floor=floor, gap=gap)["number"], wanted)
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("SELECT nextval('perodua_forecast_id_seq')")
            self.assertEqual(cursor.fetchone()[0], 1091)

    def test_the_guard_of_one_domain_goes_beside_a_reader(self):
        other = self.connect()
        self.addCleanup(other.close)
        other.cursor().execute("SELECT count(*) FROM perodua_forecast")
        timer = threading.Timer(3, other.rollback)
        timer.start()
        self.assertEqual(self.tables.guard_off(self.conn, {"domain": "forecast", "wait": 30}), {"removed": 3, "guards": 0})
        timer.join()
        self.assertEqual(self.ask("look", "seasons")["guards"], 1)
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("UPDATE perodua_forecast SET rm_value = 2")

    def test_only_the_sessions_of_a_load_end(self):
        import psycopg2

        left, kept = self.connect("rp refresh"), self.connect("rp worker")
        self.addCleanup(left.close)
        self.addCleanup(kept.close)
        self.assertEqual(self.ask("end_sessions"), {"ended": 1})
        kept.cursor().execute("SELECT 1")
        with self.assertRaises(psycopg2.Error):
            left.cursor().execute("SELECT 1")

    def test_the_owner_script_refuses_odoo_beside_the_guard(self):
        conn, script = self.conn, (SOURCE / "odoo_owner.py").read_text()

        class Cursor:
            dbname = conn.info.dbname
            real = conn.cursor()

            def __getattr__(self, name):
                return getattr(self.real, name)

            commit = staticmethod(conn.commit)

        class Owners:
            def _set_owner(self, domain, owner, address):
                conn.cursor().execute("UPDATE perodua_domain_owner SET owner = %s, address = %s WHERE domain = %s", (owner, address, domain))

        class Shell(dict):
            cr = Cursor()

        def run(owner):
            asked = {"database": Cursor.dbname, "domain": "forecast", "owner": owner, "address": ADDRESS}
            with mock.patch.dict(os.environ, RP_CUT=json.dumps(asked)):
                exec(script, {"env": Shell({"perodua.domain.owner": Owners()})})

        with self.assertRaisesRegex(SystemExit, "The guard is on"):
            run("odoo")
        self.conn.rollback()
        run("rp")
        self.tables.guard_off(self.conn, {"domain": "forecast", "wait": 5})
        run("odoo")
        self.assertEqual(self.ask("look")["owner"], "odoo")


if __name__ == "__main__":
    unittest.main()
