import errno
import fcntl
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from collections import namedtuple
from contextlib import redirect_stderr, redirect_stdout, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "rp-cut"
sys.path.insert(0, str(SOURCE))
try:
    import calls
    import cut
    import rules
    import state
finally:
    sys.path.remove(str(SOURCE))

PROJECT = "perodua-rp"
ADDRESS = "https://rp.example.com/rp"
IMAGE = "registry.example/app:v1"
COMMIT = "a1" * 20
START = datetime.fromisoformat("2026-12-15T18:00:05+08:00")
LOAD_SECONDS = 735
ROLL_LOCKS = ("root/grey-oracle.lock", "root/uat.lock")
SETTINGS = {
    "RP_HOST": "rp.example.com", "RP_PREFIX": "/rp", "RP_PORT": "18762", "RP_SOURCE_DATABASE": "demo", "RP_REFRESH_TIME": "02:30",
    "RP_REFRESH_LIMIT": "60", "RP_FREE_DISK": "1m", "RP_REFRESH_MEMORY": "64m", "RP_WORKER": "on",
}
NEXT = re.compile(r"sudo bash rp-cut\.sh (cut|abort|back) --domain \w+ --project [\w-]+( --rp-lost)?")
KEY_AGAIN = f"Run sudo bash rp-cut.sh key --domain forecast --project {PROJECT} again: it makes a new key on both sides"
SECRET = re.compile(r"\ASECRET = '([0-9a-f]{64})'\n")
OPEN_PAGES = re.compile(r"sudo bash rp-service\.sh api start")

Call = namedtuple("Call", "key changes takes work")


class Killed(BaseException):
    pass


class World:
    def __init__(self, folder, domain):
        self.tmp, self.domain = folder, domain
        self.fs, self.rp_dir, self.place = folder / "fs", folder / "opt" / PROJECT, folder / "cut"
        for place in (self.fs / "root", self.fs / "run/lock", self.fs / "proc", self.rp_dir / "reports", self.rp_dir / "backups"):
            place.mkdir(parents=True)
        (self.rp_dir / "rp-service.sh").write_text("")
        (self.rp_dir / "rp-service.env").write_text("".join(f"{key}={value}\n" for key, value in {**SETTINGS, "RP_APP_DIR": folder / "app"}.items()))
        (self.rp_dir / "release.env").write_text(f"RP_COMMIT={COMMIT}\n")
        (self.rp_dir / "beside.yml").write_text("services:\n  worker:\n    image: refresh\n")
        (self.fs / "proc/meminfo").write_text("MemAvailable: 8000000 kB\n")
        self.made = folder / "backup.txt"
        self.made.write_text("NAME=/backups/demo-before.dump\nSIZE=1000\nTIME=2026-12-15 17:30:00 +0800\n")
        self.start, self.time = START, 0.0
        self.odoo = {"owner": None, "address": None, "since": None, "guard": False, "rows": 5, "highest": 40, "number": 40, "signals": 1, "feed": None}
        self.rp = {"owner": "odoo", "since": None, "number": 40, "up": True, "pages": True}
        self.dead, self.wrongs, self.log = set(), [], []
        self.plan, self.write_plan = {}, {}
        self.calls = self.writes = 0
        self.left_load, self.locks, self.is_of_the_cut, self.loads = None, [], True, 0
        self.is_loading = False
        self.guard_since = None
        self.closed = 0.0
        self.keys, self.secrets, self.words, self.given = {"odoo": "old", "rp": "old"}, [], [], ""

    def now(self):
        return self.start + timedelta(seconds=self.time)

    def utc(self):
        return self.now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    def sleep(self, seconds):
        self.time += max(seconds, 0)
        if self.left_load is not None and self.time >= self.left_load:
            if "rp" not in self.dead:
                self.load() if self.is_of_the_cut else self.take_rows()
            self.end_left_load()

    def end_left_load(self):
        self.left_load = None
        for handle in self.locks:
            handle.close()
        self.locks = []

    def keep_loading(self, seconds=400, names=ROLL_LOCKS):
        self.left_load, self.is_of_the_cut = self.time + seconds, names == ROLL_LOCKS
        for name in (*names, f"run/lock/{PROJECT}.lock"):
            handle = open(self.fs / name, "a")
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.locks.append(handle)

    def is_held(self, name):
        with open(self.fs / name, "a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
        return False

    def is_night_off(self):
        return (self.rp_dir / "refresh-timer-off").exists()

    def wrong(self, text):
        self.wrongs.append(text)

    def load(self):
        for name in ROLL_LOCKS:
            if not self.is_held(name):
                self.wrong(f"nobody holds {name} during the load")
        if self.odoo["owner"] != "rp" or not self.odoo["guard"]:
            self.wrong("a load runs without the owner rp or without the guard")
        if not self.is_night_off():
            self.wrong("the nightly load is on during the load")
        return self.take_rows()

    def take_rows(self):
        self.loads += 1
        since = self.odoo["since"]
        self.rp.update(owner=self.odoo["owner"] or "odoo", since=since and since.replace("+00:00", "Z"), number=max(self.odoo["highest"], self.odoo["number"]))
        if self.rp["owner"] == "rp":
            self.odoo["feed"] = {
                "epoch": self.rp["since"], "last_number": 1, "reported_at": "2026-12-15 10:10:00", "waiting": 0, "refused": 0, "oldest_waiting": None,
                "missing": 0,
            }
        return ""

    def guard(self, action):
        if action == "on" and not self.odoo["guard"]:
            self.guard_since = self.time
        if action == "off" and self.odoo["guard"]:
            self.closed = max(self.closed, self.time - self.guard_since)
        if action != "state":
            self.odoo["guard"] = action == "on"
        return "on" if self.odoo["guard"] else "off"

    def timer(self, action, name):
        file = self.rp_dir / {"refresh": "refresh-timer-off", "alarms": "alarms-timer-on"}[name]
        if (action == "off") == (name == "refresh"):
            file.write_text("")
        else:
            file.unlink(missing_ok=True)
        return "The timer changed"

    def back_up(self):
        (self.rp_dir / "backups/new.tar.gz").write_text("the backup")
        (self.rp_dir / "last-backup").write_text("RESULT=done\nGOOD=2026-12-15 18:20:00 +0800\nFILE=new.tar.gz\n")
        return "The backup is there"

    def give_back(self):
        self.rp.update(owner="odoo", since="2026-12-15T11:00:00Z")
        return "The owner is odoo now"

    def take_key(self, asked):
        if not self.is_held(ROLL_LOCKS[0]):
            self.wrong("nobody holds the lock of the rolls while Odoo takes the key")
        self.keys["odoo"] = SECRET.match(self.given)[1]
        self.secrets.append(self.keys["odoo"])
        return {"login": asked["login"]}

    def save_key(self):
        self.keys["rp"] = self.given.removeprefix("rp-forecast:").removesuffix("\n")
        return "The key is saved"

    def change(self, place, **values):
        getattr(self, place).update(values)
        return "done"

    def kit(self, words):
        key = " ".join(word for word in words if not word.startswith("--"))
        if words[:2] == ["tool", "guard"]:
            return Call(f"guard {words[2]}", words[2] != "state", 5, lambda: self.guard(words[2]))
        answers = {
            "tool sql runs": lambda: json.dumps({"open": 0, "names": []}),
            "tool sql waiting": lambda: json.dumps({"waiting": 0, "rows": 0, "decisions": 0, "refused": 0, "codes": {}}),
            "tool sql owner": lambda: json.dumps({self.domain: {"owner": self.rp["owner"], "since": self.rp["since"]}}),
            "tool sql number": lambda: json.dumps({"forecast": self.rp["number"]}),
            "tool comparison": lambda: json.dumps({"different": 0, "rows": {"rp": 5, "odoo": 5}, "on_the_way": 0, "refused_by_odoo": 0, "alarms": {}}),
            "status": lambda: "Worker:   on, running since 2026-12-13T09:00:00Z\nGateway key: there",
            "tool gateway": lambda: "Odoo takes the saved key of rp-forecast and refuses a wrong key.",
        }
        if key in answers:
            return Call(key, False, 1, answers[key])
        changes = {
            "refresh": (LOAD_SECONDS, self.load),
            "backup": (30, self.back_up),
            "api stop": (3, lambda: self.change("rp", pages=False)),
            "api start": (5, lambda: self.change("rp", pages=True)),
            "owner forecast odoo": (1, self.give_back),
            "stop": (20, lambda: self.change("rp", up=False)),
            "gateway-key": (2, self.save_key),
            **{f"timer {action} {name}": (1, lambda action=action, name=name: self.timer(action, name)) for action in ("on", "off") for name in ("refresh", "alarms")},
        }
        takes, work = changes[key]
        return Call(key, True, takes, work)

    def look(self, asked):
        names = ("owner", "address", "since", "rows", "highest", "number", "signals", "feed")
        return {**{name: self.odoo[name] for name in names}, "runs": 0, "demand_loads": 0, "owners": {self.domain: {"owner": self.odoo["owner"], "since": self.odoo["since"]}} if self.odoo["owner"] else {}, "missing_tables": [], "guards": 4 if self.odoo["guard"] else 0}

    def change_owner(self, asked):
        if asked["owner"] == "odoo" and self.odoo["guard"]:
            self.wrong("the owner is odoo while the guard is on")
        since = self.odoo["since"] if self.odoo["owner"] == asked["owner"] else self.utc() + "+00:00"
        self.odoo.update(owner=asked["owner"], address=asked["address"], since=since, signals=self.odoo["signals"] + 1)
        return {name: self.odoo[name] for name in ("owner", "address", "since")}

    def number_above(self, asked):
        before = self.odoo["number"]
        self.odoo["number"] = max(before, max(asked["floor"], self.odoo["highest"]) + asked["gap"])
        return {"before": before, "highest": self.odoo["highest"], "number": self.odoo["number"]}

    def app(self, words):
        asked = json.loads(next(word for word in words if word.startswith("RP_CUT=")).partition("=")[2])
        action = asked["action"]
        work = {
            "look": lambda: self.look(asked), "owner": lambda: self.change_owner(asked), "number": lambda: self.number_above(asked),
            "guard_off": lambda: {"removed": 4, "guards": 0, "state": self.guard("off")}, "end_sessions": lambda: {"ended": 0},
            "key": lambda: self.take_key(asked),
            "module": lambda: {"state": "installed", "version": "19.0.1.118.0"},
            "account": lambda: {"login": "rp-forecast", "active": True, "consumer": True, "source": "RP", "kinds": "rp.forecast.rows,rp.forecast.decision"},
        }[action]
        return Call(f"app {action}", action not in ("look", "account", "module"), 9, lambda: "a line of the entry point\nRP-CUT " + json.dumps(work()))

    def events(self, apply):
        def work():
            if not self.is_held(f"run/lock/{PROJECT}.lock"):
                self.wrong("nobody holds the lock of the RP service")
            if apply:
                self.rp.update(owner="odoo", since="2026-12-15T11:00:00Z")
            return json.dumps({"state": "written" if apply else "read only", "same": 3, "changed": [], "added": 0, "removed": []})

        return Call("events --apply" if apply else "events", apply, 4, work)

    def halt(self):
        if self.left_load is None:
            return self.change("rp", up=False)
        self.end_left_load()
        return "load1"

    def docker(self, words):
        if words[1] == "compose":
            return self.events(words[-1] == "--apply") if "refresh" in words else self.app(words)
        if words[1] == "ps":
            asked = " ".join(words)
            if "working_dir" in asked:
                found = "app1 demo-project"
            elif "service=refresh" in asked:
                found = "" if self.left_load is None else "load1"
            elif not self.rp["up"] or "rp" in self.dead:
                found = ""
            else:
                found = "worker1" if "service=worker" in asked else "api1" if "service=api" in asked else "db1\napi1"
            return Call(f"docker ps {found.split()[0] if found else 'nothing'}", False, 1, lambda: found)
        started = "2026-12-13T09:00:00.123456789Z"
        if words[1] == "inspect":
            return Call("docker inspect", False, 1, lambda: f"{IMAGE} {started}" if "Image" in words[3] else started)
        if words[1] == "stop":
            return Call("docker stop", True, 10, self.halt) if words[-1] in ("load1", "api1") else Call("docker stop nothing", False, 1, None)
        return Call(f"docker {words[1]}", False, 1, lambda: "/")

    def known(self, words):
        if words[0] == "bash":
            return self.kit(words[2 : words.index("--project")])
        if words[0] == "docker":
            return self.docker(words)
        if words[0] == "curl":
            is_up = self.rp["up"] and self.rp["pages"] and "rp" not in self.dead
            return Call("curl", False, 1, lambda: "401" if is_up else "000")
        return Call(words[0], False, 1, lambda: "active")

    def refuses(self, call, words):
        if "docker" in self.dead:
            return words[0] != "curl"
        if "app" in self.dead and call.key.startswith("app "):
            return True
        if call.key == "owner forecast odoo" and self.rp["pages"]:
            return True
        if call.key == "tool gateway" and "--dry-run" not in words and self.keys["odoo"] != self.keys["rp"]:
            return True
        if call.key == "tool comparison" and not self.is_moved() or call.key.startswith("events") and self.odoo["owner"] != "rp":
            return True
        needs_rp = words[0] == "bash" and call.key not in ("stop", "status") and not call.key.startswith("timer ") or call.key.startswith("events")
        return needs_rp and ("rp" in self.dead or not self.rp["up"])

    def call(self, runner, name, words, seconds, text=""):
        words, self.given = [str(word) for word in words], text
        self.words.append(words)
        seconds, call = runner.left(seconds), self.known(words)
        self.calls += 1
        self.log.append(call.key)
        fault = self.plan.get(self.calls, "")
        if fault in ("rp dies", "app dies", "docker dies"):
            self.dead.add(fault.split()[0])
        if fault == "killed" or fault == "stopped":
            self.interrupt(runner, fault)
        if fault == "load goes on":
            self.is_loading = call.key == "refresh"
            raise Killed(fault)
        if fault == "no disk":
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        if self.refuses(call, words) or fault == "refused" or call.work is None:
            self.sleep(1)
            return calls.Answer(1, "", "ERROR: made by the test\n")
        if fault == "busy":
            return calls.Answer(3, "", "BUSY: made by the test\n")
        if fault == "strange":
            return calls.Answer(0, 'a strange text\n{"strange": 1}\n', "")
        if fault == "late":
            self.sleep(seconds + calls.GRACE)
            return calls.Answer(calls.LATE, "", "The limit is over\n")
        self.sleep(min(call.takes, seconds))
        out = call.work()
        if fault == "killed after" or fault == "stopped after":
            self.interrupt(runner, fault)
        if fault == "late after":
            self.sleep(seconds + calls.GRACE)
            return calls.Answer(calls.LATE, "", "The limit is over\n")
        if fault == "broken after":
            return calls.Answer(1, "", "ERROR: made by the test after the change\n")
        if fault == "mute after":
            return calls.Answer(0, "", "")
        return calls.Answer(0, f"{out}\n", " Container demo Created\n")

    def interrupt(self, runner, fault):
        if fault.startswith("killed"):
            raise Killed(fault)
        runner.ending = True
        raise calls.Stopped(15)

    def write(self, real, path, value):
        self.writes += 1
        fault = self.write_plan.get(self.writes, "")
        if fault == "no room":
            self.dead.add("disk")
        if fault == "killed":
            raise Killed(fault)
        if "disk" in self.dead:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real(path, value)
        if fault == "killed after":
            raise Killed(fault)

    def is_moved(self):
        return self.rp["owner"] == "rp" and self.odoo["owner"] == "rp" and self.rp["since"].rstrip("Z") == self.odoo["since"].removesuffix("+00:00")

    def do_both_take_changes(self):
        is_open = self.rp["up"] and self.rp["pages"] and "rp" not in self.dead
        return is_open and self.rp["owner"] == "rp" and self.odoo["owner"] != "rp" and not self.odoo["guard"]

    def owner(self):
        if self.odoo["owner"] != "rp" and not self.odoo["guard"]:
            return "odoo"
        if self.odoo["guard"] and self.is_moved() and self.rp["pages"]:
            return "rp"
        return None

    def place_text(self):
        return f"Odoo says {self.odoo['owner']}, guard {self.odoo['guard']}, RP says {self.rp['owner']}, pages {self.rp['pages']}, night off {self.is_night_off()}"


class Stage(unittest.TestCase):
    def setUp(self):
        self.folder = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.number = 0
        self.world = None
        real = state.write
        changes = {
            "os.fsync": lambda handle: None,
            "calls.Runner.listen": lambda runner: None,
            "calls.Runner.start": lambda runner, *words: self.world.call(runner, *words),
            "calls.sleep": lambda seconds: self.world.sleep(seconds),
            "calls.monotonic": lambda: self.world.time,
            "cut.monotonic": lambda: self.world.time,
            "cut.shutil.disk_usage": lambda place: mock.Mock(free=10**12),
            "rules.now": lambda: self.world.now(),
            "state.write": lambda path, value: self.world.write(real, path, value),
        }
        modules = {"calls": calls, "cut": cut, "rules": rules, "state": state, "os": os}
        for name, value in changes.items():
            place, _, rest = name.partition(".")
            target = modules[place]
            *way, last = rest.split(".")
            for part in way:
                target = getattr(target, part)
            patch = mock.patch.object(target, last, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: self.world and self.world.end_left_load())

    def new_world(self, domain="forecast", **check):
        if self.world:
            self.world.end_left_load()
            shutil.rmtree(self.world.tmp, ignore_errors=True)
        self.number += 1
        folder = self.folder / str(self.number)
        self.world = World(folder, domain)
        evidence = {
            "schema": "rp.cut-check/1", "result": "GO", "time": "2026-12-15 17:00:00 +0800", "at": "2026-12-15 18:00:00 +0800", "points": [],
            "load_seconds": float(LOAD_SECONDS), "closed_minutes": 20, "commit": COMMIT, "image": IMAGE, **check,
        }
        place = self.world.place / PROJECT / domain
        place.mkdir(parents=True)
        (place / "check.json").write_text(json.dumps(evidence))
        return self.world

    def go(self, command, *more):
        world, out = self.world, io.StringIO()
        words = [command, "--domain", world.domain, "--project", PROJECT, "--dir", str(world.place), "--rp-dir", str(world.rp_dir), *more]
        if command == "cut":
            words += ["--backup", str(world.made)]
        with mock.patch.object(calls, "ROOT", world.fs), redirect_stdout(out), redirect_stderr(out):
            try:
                code = cut.main(words)
            except Killed:
                code = None
            finally:
                os.closerange(calls.HIGH, calls.HIGH + 60)
        if world.is_loading:
            world.is_loading = False
            world.keep_loading()
        world.plan, world.write_plan = {}, {}
        return code, out.getvalue()

    def state(self):
        path = self.world.place / PROJECT / self.world.domain / "state.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def is_open(self):
        return self.state().get("result") in state.OPEN

    def named(self, text):
        return [(command, bool(lost)) for command, lost in NEXT.findall(text)]

    def stop_a_cut(self, key="refresh"):
        world = self.world
        real = world.known

        def known(words):
            call = real(words)
            if call.key == key:
                world.plan = {world.calls + 1: "stopped"}
            return call

        with mock.patch.object(world, "known", known):
            self.assertEqual(self.go("cut")[0], 143)

    def do_a_cut(self):
        code, text = self.go("cut")
        self.assertEqual(code, 0, text)

    def lose_rp(self):
        self.do_a_cut()
        self.world.rp.update(up=False)

    def follow(self, code, text):
        world, history = self.world, [text]
        for _ in range(6):
            if world.owner() and (not self.is_open() or "rp" in world.dead):
                return history
            found = self.named(text)
            shown = self.go("status")[1]
            history.append(shown)
            if self.is_open():
                self.assertTrue(self.named(shown), f"status names no command: {world.place_text()}\n" + "\n".join(history))
            found = found or self.named(shown)
            self.assertTrue(found, f"no line says what to do: {world.place_text()}\n" + "\n".join(history))
            if OPEN_PAGES.search(text) and "rp" not in world.dead:
                world.rp["pages"] = True
            lost = [entry for entry in found if entry[1]]
            command, is_lost = lost[0] if lost and "rp" in world.dead else found[0]
            code, text = self.go(command, *(["--rp-lost"] if is_lost else []))
            history.append(f"--- {command} {'--rp-lost' if is_lost else ''} ended with {code}\n{text}")
        self.fail(f"the commands do not end: {world.place_text()}\n" + "\n".join(history))


class Faults(Stage):
    CALL_FAULTS = ("refused", "strange", "busy", "late", "killed", "stopped", "no disk", "rp dies", "app dies", "docker dies")
    AFTER_FAULTS = ("broken after", "mute after", "late after", "killed after", "stopped after")

    def judge(self, code, text, stays=()):
        world = self.world
        self.assertEqual(world.wrongs, [], text)
        self.assertNotIn("Traceback", text)
        if code == 0:
            self.assertEqual(self.is_open(), "disk" in world.dead, text)
            self.assertIsNotNone(world.owner(), text)
        elif code is not None and world.owner() is None:
            self.assertTrue(self.named(text), f"no line says what to do: {world.place_text()}\n{text}")
        world.dead &= set(stays)
        history = "\n".join(self.follow(code, text))
        self.assertEqual(world.wrongs, [], history)
        self.assertIsNotNone(world.owner(), history)
        self.assertFalse(world.do_both_take_changes(), history)
        if "rp" not in world.dead and world.rp["up"]:
            self.assertFalse(world.is_night_off(), f"the nightly load stays off\n{history}")
            self.assertTrue(world.rp["pages"], f"the pages of RP stay away\n{history}")

    def every(self, prepare, command, *more, domain="forecast"):
        def begin():
            world = self.new_world(domain)
            prepare()
            world.log.clear()
            world.calls = world.writes = 0
            return world

        world = begin()
        code, text = self.go(command, *more)
        self.assertEqual(code, 0, text)
        keys, writes = list(world.log), world.writes
        self.judge(code, text)
        count = 0
        for number, key in enumerate(keys, 1):
            changes = key.startswith(("app ", "guard ", "events", "timer ", "api ", "owner ", "docker stop")) or key in ("refresh", "backup", "stop")
            faults = [*self.CALL_FAULTS, *(self.AFTER_FAULTS if changes else ()), *(["load goes on"] if key == "refresh" else [])]
            for fault in faults:
                if fault == "strange" and key.startswith("timer "):
                    continue
                for stays in ((), ("rp",)) if fault == "rp dies" else ((),):
                    with self.subTest(call=number, key=key, fault=fault, stays=stays):
                        world = begin()
                        world.plan = {number: fault}
                        code, text = self.go(command, *more)
                        self.judge(code, text, stays)
                    count += 1
        for number in range(1, writes + 1):
            for fault in ("killed", "killed after", "no room"):
                with self.subTest(write=number, fault=fault):
                    world = begin()
                    world.write_plan = {number: fault}
                    code, text = self.go(command, *more)
                    self.judge(code, text)
                count += 1
        return count

    def test_the_cut_of_the_forecast(self):
        self.assertGreater(self.every(lambda: None, "cut"), 300)

    def test_the_cut_of_the_season_events(self):
        self.assertGreater(self.every(lambda: None, "cut", domain="seasons"), 300)

    def test_the_abort_of_a_stopped_load(self):
        self.assertGreater(self.every(self.stop_a_cut, "abort"), 100)

    def test_the_way_back_of_the_forecast(self):
        self.assertGreater(self.every(self.do_a_cut, "back"), 200)

    def test_the_way_back_of_the_season_events(self):
        self.assertGreater(self.every(self.do_a_cut, "back", domain="seasons"), 100)

    def test_the_way_back_without_rp(self):
        for domain in ("forecast", "seasons"):
            self.assertGreater(self.every(self.lose_rp, "back", "--rp-lost", domain=domain), 80)


class KeyFaults(Stage):
    def look_for_the_key(self, text):
        world = self.world
        files = {path: path.read_bytes() for path in world.tmp.rglob("*") if path.is_file()}
        shown = [text, *(word for words in world.words for word in words)]
        for secret in world.secrets:
            self.assertFalse([word for word in shown if secret in word])
            self.assertEqual([path for path, data in files.items() if secret.encode() in data], [])

    def judge(self, code, text):
        world = self.world
        is_new = {name: held != "old" for name, held in world.keys.items()}
        self.assertEqual(world.wrongs, [], text)
        self.assertNotIn("Traceback", text)
        self.look_for_the_key(text)
        if code == 0:
            self.assertEqual((is_new["odoo"], world.keys["rp"]), (True, world.keys["odoo"]), text)
        elif code is not None and "Nothing was changed" in text:
            self.assertEqual(is_new, {"odoo": False, "rp": False}, text)
        elif code is not None:
            self.assertIn(KEY_AGAIN, text)

    def test_after_each_fault_the_same_command_is_enough(self):
        world = self.new_world()
        code, text = self.go("key")
        self.assertEqual(code, 0, text)
        self.judge(code, text)
        keys, count = list(world.log), 0
        self.assertEqual((keys.count("app key"), keys.count("gateway-key"), keys.count("tool gateway"), world.writes), (1, 1, 2, 0))
        for number, key in enumerate(keys, 1):
            for fault in (*Faults.CALL_FAULTS, *(Faults.AFTER_FAULTS if key in ("app key", "gateway-key") else ())):
                with self.subTest(call=number, key=key, fault=fault):
                    world = self.new_world()
                    world.plan = {number: fault}
                    self.judge(*self.go("key"))
                    world.dead.clear()
                    code, text = self.go("key")
                    self.assertEqual(code, 0, text)
                    self.judge(code, text)
                count += 1
        self.assertGreater(count, 80)

    def test_a_key_that_only_odoo_has_is_no_go_for_a_check(self):
        world = self.new_world()
        with mock.patch.object(world, "save_key", lambda: "nothing was saved"):
            code, text = self.go("key")
        self.assertEqual((code, world.keys["rp"]), (1, "old"))
        self.assertIn("proof: FAILED", text)
        self.assertEqual(self.go("cut")[0], 1)
        self.assertNotIn("guard on", world.log)
        self.assertEqual(world.owner(), "odoo")


class OdooKey(unittest.TestCase):
    KEY = "ab" * 32

    def run_script(self, database="demo", login="rp-forecast", active=True, exists=True, error=None):
        written, steps = [], []

        class Account:
            _name = "res.users"

            def __init__(self):
                self.login, self.active = login, active

            def __setattr__(self, name, value):
                if name == "password":
                    if error:
                        raise error
                    written.append(value)
                object.__setattr__(self, name, value)

        shell = mock.Mock()
        shell.cr.dbname = database
        shell.cr.commit = lambda: steps.append("commit")
        shell.ref = lambda name, raise_if_not_found: Account() if exists and name == "perodua_gateway.user_rp_forecast" else None
        asked = {"database": "demo", "action": "key", "account": "perodua_gateway.user_rp_forecast", "login": "rp-forecast"}
        text, out, problem = f"SECRET = {self.KEY!r}\n" + (SOURCE / "odoo_key.py").read_text(), io.StringIO(), None
        with mock.patch.dict(os.environ, RP_CUT=json.dumps(asked)), redirect_stdout(out):
            try:
                exec(text, {"env": shell, "__name__": "__main__"})
            except SystemExit as end:
                problem = str(end)
        self.assertNotIn(self.KEY, out.getvalue() + str(problem))
        return written, steps, out.getvalue(), problem

    def test_odoo_takes_the_key(self):
        self.assertEqual(self.run_script(), ([self.KEY], ["commit"], 'RP-CUT {"login": "rp-forecast"}\n', None))

    def test_a_stop_writes_nothing_and_does_not_show_the_key(self):
        cases = [(dict(database="other"), "The App uses another database."), (dict(exists=False), "The App has no active account rp-forecast."),
                 (dict(active=False), "The App has no active account rp-forecast."), (dict(login="somebody"), "The App has no active account rp-forecast."),
                 (dict(error=ValueError(f"the value {self.KEY} is wrong")), "The App did not take the key (ValueError).")]
        for change, reason in cases:
            with self.subTest(change=change):
                self.assertEqual(self.run_script(**change), ([], [], "", reason))


class Cases(Stage):
    def fail_at(self, key, fault="refused"):
        world, real = self.world, self.world.known

        def known(words):
            call = real(words)
            if call.key == key:
                world.plan = {world.calls + 1: fault}
            return call

        return mock.patch.object(world, "known", known)

    def test_a_way_back_from_an_open_cut_puts_the_nightly_load_on(self):
        for fault in ("refused", "late"):
            with self.subTest(fault=fault):
                world = self.new_world()
                with self.fail_at("tool sql number", fault):
                    self.assertEqual(self.go("cut")[0], 1)
                self.assertEqual((world.owner(), world.is_night_off(), self.state()["result"]), ("rp", True, "failed"))
                code, text = self.go("back")
                self.assertEqual((code, world.owner(), world.is_night_off()), (0, "odoo", False), text)

    def test_the_choice_of_a_person_for_the_nightly_load_stays(self):
        world = self.new_world()
        world.timer("off", "refresh")
        for command in ("cut", "back"):
            code, text = self.go(command)
            self.assertEqual((code, world.is_night_off()), (0, True), text)

    def test_a_cut_goes_on_after_a_way_back_that_did_not_take_place(self):
        world = self.new_world()
        with self.fail_at("tool comparison"):
            self.assertEqual(self.go("cut")[0], 1)
            code, text = self.go("back")
        self.assertEqual((code, world.owner(), world.is_night_off()), (1, "rp", False), text)
        self.assertIn("Go on with sudo bash rp-cut.sh cut --domain forecast", text)
        self.assertEqual((self.state()["command"], self.state()["result"]), ("cut", "failed"))
        code, text = self.go("cut")
        self.assertEqual((code, self.state()["result"]), (0, "done"), text)
        self.assertTrue((world.rp_dir / "alarms-timer-on").exists())

    def test_the_way_back_names_the_abort_when_only_the_guard_is_on(self):
        for lost in ((), ("--rp-lost",)):
            with self.subTest(lost=lost):
                world = self.new_world()
                self.stop_a_cut("app owner")
                world.rp["up"] = not lost
                code, text = self.go("back", *lost)
                self.assertEqual((code, world.odoo["guard"], world.odoo["owner"]), (1, True, None))
                self.assertIn("Run sudo bash rp-cut.sh abort", text)
                code, text = self.go("abort")
                self.assertEqual((code, world.owner(), world.is_night_off()), (0, "odoo", False), text)

    def test_the_owner_stays_rp_when_a_person_puts_the_guard_on_again(self):
        world = self.new_world()
        self.stop_a_cut()
        with self.fail_at("app owner", "stopped"):
            self.assertEqual(self.go("abort")[0], 143)
        world.odoo["guard"] = True
        code, text = self.go("abort")
        self.assertEqual((code, world.odoo["owner"], world.wrongs), (1, "rp", []), text)
        self.assertIn("sudo bash rp-service.sh tool guard off --domain forecast --project perodua-rp", text)
        world.odoo["guard"] = False
        code, text = self.go("abort")
        self.assertEqual((code, world.owner(), world.is_night_off()), (0, "odoo", False), text)

    def test_the_abort_ends_the_load_that_a_killed_cut_left(self):
        world = self.new_world()
        with self.fail_at("refresh", "load goes on"):
            self.assertIsNone(self.go("cut")[0])
        self.assertIsNotNone(world.left_load)
        code, text = self.go("abort")
        self.assertIn("docker stop", world.log)
        world.sleep(3600)
        self.assertEqual((code, world.owner(), world.rp["owner"]), (0, "odoo", "odoo"), text)

    def test_no_load_starts_when_the_guard_or_the_owner_changed_in_between(self):
        cases = [({"guard": False}, "The guard is off"), ({"owner": "odoo", "guard": False}, "The guard is off"),
                 ({"owner": "odoo"}, "The owner in Odoo is odoo"), ({"since": "2026-12-15T10:10:00+00:00"}, "not that of this cut")]
        for change, reason in cases:
            with self.subTest(change=change):
                world = self.new_world()
                self.stop_a_cut()
                world.odoo.update(change)
                world.log.clear()
                code, text = self.go("cut")
                self.assertIn(reason, text)
                self.assertNotIn("refresh", world.log)
                self.assertEqual((code, world.owner(), world.wrongs), (1, "odoo", []), text)

    def test_the_script_soon_says_what_to_do_when_rp_stays_away(self):
        world = self.new_world()
        with self.fail_at("app owner", "rp dies"):
            code, text = self.go("cut")
        self.assertEqual(code, 1, text)
        self.assertIn("When RP stays away, run sudo bash rp-cut.sh back --domain forecast --project perodua-rp --rp-lost", text)
        self.assertLess(world.time - world.guard_since, 10 * 60, text)
        code, text = self.go("back", "--rp-lost")
        self.assertEqual((code, world.owner()), (0, "odoo"), text)

    def test_another_release_during_the_wait_stops_the_cut(self):
        world = self.new_world(at="2026-12-15 18:10:00 +0800")
        real = world.sleep

        def sleep(seconds):
            real(seconds)
            (world.rp_dir / "release.env").write_text(f"RP_COMMIT={'b2' * 20}\n")

        with mock.patch.object(world, "sleep", sleep):
            code, text = self.go("cut")
        self.assertIn("The cut waits for it", text)
        self.assertIn("another release than at the check", text)
        self.assertEqual((code, world.owner(), self.state()), (1, "odoo", {}))

    def test_a_cut_that_goes_on_with_an_old_backup_goes_back(self):
        world = self.new_world()
        self.stop_a_cut("guard on")
        world.sleep(2 * 3600)
        code, text = self.go("cut")
        self.assertIn("more than 60 minutes ago", text)
        self.assertNotIn("guard on", world.log[world.log.index("guard on") + 1 :])
        self.assertEqual((code, world.owner(), world.is_night_off()), (1, "odoo", False), text)

    def test_the_turn_of_the_month_stops_the_cut_after_a_good_check(self):
        for day, code in (("2026-12-28", 0), ("2026-12-29", 1), ("2026-12-31", 1), ("2027-01-01", 1), ("2027-01-05", 1), ("2027-01-06", 0)):
            with self.subTest(day=day):
                world = self.new_world(time=f"{day} 17:00:00 +0800", at=f"{day} 18:00:00 +0800")
                world.start = datetime.fromisoformat(f"{day}T18:00:05+08:00")
                world.made.write_text(f"NAME=demo.dump\nSIZE=1000\nTIME={day} 17:30:00 +0800\n")
                found, text = self.go("cut")
                self.assertEqual((found, world.owner()), (code, "odoo" if code else "rp"), text)
                self.assertEqual("working days of the month" in text, bool(code), text)

    def test_a_full_disk_changes_nothing(self):
        for number in (1, 2, 3, 4):
            with self.subTest(write=number):
                world = self.new_world()
                world.write_plan = {number: "no room"}
                code, text = self.go("cut")
                self.assertEqual((code, world.owner(), world.is_night_off(), world.odoo["guard"]), (1, "odoo", False, False), text)
                self.assertNotIn("guard on", world.log)

    def test_the_way_back_after_weeks_waits_for_a_run_and_for_the_rows(self):
        world = self.new_world()
        self.do_a_cut()
        world.sleep(21 * 24 * 3600)
        open_runs, waiting = [2, 1, 0], [9, 3, 0]
        real = world.kit

        def kit(words):
            call = real(words)
            if call.key == "tool sql runs":
                return call._replace(work=lambda: json.dumps({"open": open_runs.pop(0) if open_runs else 0, "names": []}))
            if call.key == "tool sql waiting":
                return call._replace(work=lambda: json.dumps({"waiting": waiting.pop(0) if waiting else 0, "refused": 0}))
            return call

        with mock.patch.object(world, "kit", kit):
            code, text = self.go("back")
        self.assertEqual((code, world.owner(), open_runs, waiting), (0, "odoo", [], []), text)

    def test_the_abort_keeps_odoo_closed_while_an_older_copy_of_rp_takes_changes(self):
        for key, owner, more in (("refresh", "rp", ("back", "--rp-lost")), ("app owner", None, ("abort",))):
            with self.subTest(key=key):
                world = self.new_world()
                self.stop_a_cut(key)
                world.rp.update(owner="rp", since="2026-12-01T10:00:00Z")
                code, text = self.go("abort")
                self.assertEqual((code, world.odoo["owner"], world.odoo["guard"], world.do_both_take_changes()), (1, owner, True, False), text)
                self.assertIn("sudo bash rp-service.sh stop --project perodua-rp", text)
                self.assertIn((more[0], len(more) > 1), self.named(text))
                world.rp["up"] = False
                code, text = self.go(*more)
                self.assertEqual((code, world.owner()), (0, "odoo"), text)

    def test_a_load_in_the_middle_of_a_way_back_starts_it_again(self):
        for domain, reads in (("forecast", "tool comparison"), ("seasons", "events")):
            for key in ("guard off", "app owner"):
                with self.subTest(domain=domain, key=key):
                    world = self.new_world(domain)
                    self.do_a_cut()
                    with self.fail_at(key, "stopped"):
                        self.assertEqual(self.go("back")[0], 143)
                    world.take_rows()
                    world.rp["pages"] = True
                    world.log.clear()
                    code, text = self.go("back")
                    self.assertEqual((code, world.owner(), world.rp["owner"], world.do_both_take_changes()), (0, "odoo", "odoo", False), text)
                    self.assertIn(reads, world.log)
                    self.assertEqual((world.is_night_off(), world.rp["pages"], world.wrongs), (False, True, []), text)

    def test_a_load_in_the_middle_of_an_abort_makes_rp_the_owner(self):
        for key in ("guard off", "app owner"):
            with self.subTest(key=key):
                world = self.new_world()
                self.stop_a_cut()
                with self.fail_at(key, "stopped"):
                    self.assertEqual(self.go("abort")[0], 143)
                world.take_rows()
                code, text = self.go("abort")
                self.assertEqual((code, world.owner(), world.do_both_take_changes()), (1, "rp", False), text)
                self.assertIn("RP owns Forecast already", text)
                code, text = self.go("cut")
                self.assertEqual((code, world.owner(), self.state()["result"], world.is_night_off()), (0, "rp", "done", False), text)

    def test_a_way_back_without_rp_stops_an_rp_that_came_again(self):
        for key in ("app guard_off", "app owner"):
            with self.subTest(key=key):
                world = self.new_world()
                self.lose_rp()
                with self.fail_at(key, "stopped"):
                    self.assertEqual(self.go("back", "--rp-lost")[0], 143)
                world.rp["up"] = True
                code, text = self.go("back", "--rp-lost")
                self.assertEqual((code, world.owner(), world.rp["up"], world.do_both_take_changes()), (0, "odoo", False, False), text)

    def test_the_abort_does_not_end_a_load_that_no_cut_started(self):
        night = ("run/lock/perodua-rp-loads.lock",)
        for prepare, seconds, wanted in ((lambda: None, 400, 0), (lambda: None, 2000, 1), (lambda: self.stop_a_cut("guard on"), 400, 0)):
            with self.subTest(seconds=seconds, wanted=wanted):
                world = self.new_world()
                prepare()
                world.keep_loading(seconds, night)
                code, text = self.go("abort")
                world.sleep(3600)
                self.assertNotIn("docker stop", world.log)
                self.assertEqual((code, world.loads, world.owner()), (wanted, 1, "odoo"), text)
                self.assertEqual("no cut started" in text, bool(wanted), text)

    def test_rp_that_still_answers_its_users_is_not_lost(self):
        world = self.new_world()
        self.do_a_cut()
        real, script = world.refuses, world.rp_dir / "rp-service.sh"
        with mock.patch.object(world, "refuses", lambda call, words: call.key == "tool sql owner" or real(call, words)):
            code, text = self.go("back", "--rp-lost")
        self.assertEqual((code, world.owner(), world.rp["up"]), (1, "rp", True), text)
        self.assertIn("RP still answers its users", text)
        self.assertIn("sudo bash rp-service.sh stop --project perodua-rp", text)
        script.unlink()
        code, text = self.go("back", "--rp-lost")
        self.assertEqual((code, world.owner(), world.rp["up"]), (1, "rp", True), text)
        self.assertIn("sudo docker stop $(sudo docker ps --quiet --filter label=com.docker.compose.project=perodua-rp)", text)
        world.rp["up"] = False
        code, text = self.go("back", "--rp-lost")
        self.assertEqual((code, world.owner()), (0, "odoo"), text)

    def test_settings_of_another_app_are_refused(self):
        def config(path, **changes):
            path.parent.mkdir(parents=True, exist_ok=True)
            values = {**SETTINGS, "RP_APP_DIR": self.world.tmp / "app", **changes}
            path.write_text("".join(f"{key}={value}\n" for key, value in values.items()))
            return str(path)

        for is_saved in (True, False):
            with self.subTest(is_saved=is_saved):
                world = self.new_world()
                self.do_a_cut()
                (world.rp_dir / "rp-service.env").unlink()
                world.rp["up"] = False
                other = dict(RP_APP_DIR="/opt/perodua-app-uat", RP_SOURCE_DATABASE="uat")
                if not is_saved:
                    (world.place / PROJECT / "forecast" / "settings.json").unlink()
                    config(world.rp_dir.parent / "perodua-rp-uat" / "rp-service.env", **other)
                world.log.clear()
                code, text = self.go("back", "--rp-lost", "--config", config(world.tmp / "uat.env", **other))
                self.assertEqual((code, world.log, world.odoo["owner"]), (1, [], "rp"), text)
                self.assertIn("/opt/perodua-app-uat", text)
                code, text = self.go("back", "--rp-lost", "--config", config(world.tmp / "dev.env"))
                self.assertEqual((code, world.owner()), (0, "odoo"), text)

    def test_the_numbers_after_a_second_loss_are_above_those_of_rp(self):
        world = self.new_world()
        for given in (90, 1_000_120):
            world.start = START - timedelta(seconds=world.time)
            world.rp.update(up=True, pages=True, owner="odoo")
            self.do_a_cut()
            self.assertLess(world.rp["number"], given)
            world.rp.update(up=False, number=given)
            code, text = self.go("back", "--rp-lost")
            self.assertEqual((code, world.owner()), (0, "odoo"), text)
            self.assertGreater(world.odoo["number"], given)

    def test_no_step_starts_when_the_state_cannot_be_saved(self):
        cases = [("cut", "guard", "guard on", "odoo"), ("cut", "load", "refresh", "odoo"), ("cut", "backup", "backup", "rp"), ("back", "close", "owner forecast odoo", "rp")]
        for command, step, key, owner in cases:
            with self.subTest(command=command, step=step):
                world = self.new_world()
                if command == "back":
                    self.do_a_cut()
                    world.log.clear()
                real = world.write

                def write(save, path, value, world=world, real=real, step=step, command=command):
                    if step in value.get("steps", {}) and value["command"] == command:
                        world.dead.add("disk")
                    real(save, path, value)

                with mock.patch.object(world, "write", write):
                    code, text = self.go(command)
                self.assertEqual((code, world.owner(), world.is_night_off()), (1, owner, False), text)
                self.assertNotIn(key, world.log)
                self.assertIn("No space left on device", text)
                world.dead.clear()
                history = "\n".join(self.follow(code, text))
                self.assertFalse(self.is_open(), history)

    def test_rp_starts_again_after_a_loss_without_open_pages(self):
        world = self.new_world()
        self.lose_rp()
        code, text = self.go("back", "--rp-lost")
        self.assertEqual((code, world.owner(), world.rp["owner"]), (0, "odoo", "rp"), text)
        guide = (SOURCE.parents[1] / "docs/rp-cut.md").read_text()
        part = guide.partition("RP still has its old owner record")[2].partition("## 8.")[0]
        commands = part.partition("```bash\n")[2].partition("```")[0].replace("\\\n", " ").splitlines()
        changes = {
            "rp-service.sh update": dict(up=True, pages=True), "rp-service.sh api stop": dict(pages=False), "rp-service.sh api start": dict(pages=True),
            "up --detach --no-deps db": dict(up=True, pages=False),
        }
        for command in commands:
            if "rp-service.sh refresh" in command:
                self.assertTrue(world.rp["up"], command)
                world.take_rows()
            else:
                world.rp.update(next(change for words, change in changes.items() if words in command))
            self.assertFalse(world.do_both_take_changes(), command)
        self.assertEqual((world.rp["up"], world.rp["pages"], world.rp["owner"]), (True, True, "odoo"))


class Children(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.run = calls.Runner(self.folder / "calls")

    def test_a_program_that_does_not_end_is_killed(self):
        words = ["bash", "-c", "trap '' TERM; echo first; (trap '' TERM; sleep 60) & wait; sleep 60"]
        with mock.patch.object(calls, "GRACE", 1):
            begun = calls.monotonic()
            answer = self.run("long", words, 1)
        self.assertLess(calls.monotonic() - begun, 20)
        self.assertEqual((answer.code, answer.out), (calls.LATE, "first\n"))
        self.assertIn("The limit of 1 seconds is over", answer.last())

    def test_the_input_of_a_program_comes_through_a_pipe(self):
        code = "import os, stat, sys; print(stat.S_ISFIFO(os.fstat(0).st_mode), sys.stdin.read())"
        for text in ("the input", ""):
            self.assertEqual(self.run("pipe", [sys.executable, "-c", code], 30, text).out, f"True {text}\n")
        self.assertEqual(self.run("deaf", ["true"], 30, "x" * 10**6).code, 0)
        self.assertEqual(self.run("slow", ["sleep", "60"], 1, "x" * 10**6).code, calls.LATE)

    def test_a_call_that_cannot_run_is_an_error_with_a_text(self):
        with self.assertRaisesRegex(rules.Wrong, "no-such-program does not run: No such file"):
            self.run("none", ["no-such-program"], 5)
        (self.folder / "file").write_text("")
        run = calls.Runner(self.folder / "file" / "calls")
        with self.assertRaisesRegex(rules.Wrong, "docker does not run: "):
            run("none", ["docker", "ps"], 5)

    def test_a_child_keeps_the_lock_of_a_roll_and_no_other_lock(self):
        roll, own = self.folder / "roll.lock", self.folder / "own.lock"
        self.run.held.append(calls.take(roll))
        mine = calls.take(own)
        self.addCleanup(lambda: [os.close(handle) for handle in (*self.run.held, mine)])
        code = "import fcntl, os, sys\nfor fd in sys.argv[1:]:\n    try:\n        os.fstat(int(fd)); print('held')\n    except OSError:\n        print('gone')"
        answer = self.run("child", [sys.executable, "-c", code, self.run.held[0], mine], 30)
        self.assertEqual(answer.out.split(), ["held", "gone"])


if __name__ == "__main__":
    unittest.main()
