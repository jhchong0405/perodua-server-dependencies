import gzip
import json
import re
import stat
import subprocess
import unittest

import test_rp_service as kit
import test_rp_service_adapter as adapter


ADDRESS = "https://rp.example.com/rp"
TARGETS = "svcpart_mvp,svcpart_mvp_lines,power_receipt_flag"
IMAGE = "registry.example/adapter:v1"
CONFIG = "/run/rp-adapter/oracle.env"
MODULES = {
    "tools/odoo_exit/day_plan.py": """from collections import namedtuple

RP = "rp"
Day = namedtuple("Day", "name owner jobs")
DAYS = {day.name: day for day in (
    Day("A1", "pages", ("mvp_job",)), Day("B1", RP, ("mvp_job", "receipts", "reads_only")), Day("B2", RP, ("receipts", "orders_job")))}
""",
    "tools/odoo_exit/day_checks.py": "def jobs_of(day):\n    return list(day.jobs)\n",
    "rp/interfaces/oracle/door.py": """TARGETS = {"mvp_job": ("svcpart_mvp", "svcpart_mvp_lines"), "receipts": ("power_receipt_flag",), "orders_job": ("ebs_po",)}


def targets(jobs):
    return tuple(dict.fromkeys(name for code in jobs for name in TARGETS[code]))
""",
    "iss_oracle_adapter/__init__.py": "",
    "iss_oracle_adapter/errors.py": "class ConfigError(Exception):\n    pass\n",
    "iss_oracle_adapter/serve.py": """from types import SimpleNamespace


def load_serve_config(place):
    assert place == "/run/rp-adapter/oracle.env", place
    return SimpleNamespace(api_key="the key of Odoo")
""",
    "iss_oracle_adapter/callers.py": """import os
from types import SimpleNamespace

from .errors import ConfigError


def load_rp_caller(key, place):
    if not os.environ.get("ISS_SERVE_RP_API_KEY_FILE"):
        return None
    names = os.environ["ISS_SERVE_RP_TARGETS"].split(",")
    if "svcpart_mvp" in names and "svcpart_mvp_lines" not in names:
        raise ConfigError("ISS_SERVE_RP_TARGETS names svcpart_mvp without svcpart_mvp_lines")
    return SimpleNamespace(targets=tuple(names))
""",
    "iss_oracle_adapter/writer.py": """import os
from types import SimpleNamespace


def load_write_config(place):
    return SimpleNamespace(enabled=os.environ.get("ISS_WRITES_ENABLED", "true") == "true", targets=tuple(os.environ["ISS_WRITES_TARGETS"].split(",")))
""",
}


class DayCase(adapter.AdapterCase):
    def setUp(self):
        super().setUp()
        for name, text in MODULES.items():
            path = self.tmp / "modules" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def run_script(self, *args, script=None, **env):
        if "--" not in args:
            return super().run_script(*args, script=script, **env)
        self.log.unlink(missing_ok=True)
        place = args.index("--")
        words = [*args[:place], *self.project, "--dir", self.dir, "--unit-dir", self.units, *args[place:]]
        result = subprocess.run(["bash", str(script or self.script), *map(str, words)], env=dict(self.env, **env), stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60)
        self.outputs.append(result.stdout + result.stderr)
        return result

    def day(self, *words, code=0, out="", before=(), **env):
        self.set_state(tool_code=code, tool_out=out)
        return self.run_script("tool", "day", *before, "--", *words, **env)

    def ran(self):
        return [call["action"][4:] for call in self.actions("run")]


class Days(DayCase):
    def test_the_program_gets_its_words_and_its_exit_code_comes_back(self):
        self.with_worker()
        words = ("check", "B1", f"--address={ADDRESS}", "--sends=He said: yes, send")
        for code in (0, 1, 4, 5):
            with self.subTest(code=code):
                result = self.day(*words, code=code, out="GO   release  18 pages\n")
                self.assertEqual((result.returncode, result.stdout), (code, "GO   release  18 pages\n"))
                self.assertEqual(self.ran(), [["day", *words]])
                run, = self.actions("run")
                self.assertEqual((run["lock"], run["loads"]), ("held", "free"))
        self.assertFalse((self.dir / "last-day").exists())

    def test_a_day_that_writes_holds_the_loads_and_needs_all_page_sets(self):
        self.with_worker()
        self.assertEqual(self.day("go", "B1", "--apply").returncode, 0)
        self.assertEqual({(call["lock"], call["loads"]) for call in self.actions("run")}, {("held", "held")})
        self.assertIn("DROP DATABASE", self.actions("exec")[0]["sql"])
        self.set_state(free={"/": 1024})
        self.assertIn("The day did not start. Free some space", self.day("go", "B1", "--apply").stderr)
        self.assertEqual(self.ran(), [])
        self.assertEqual(self.day("abort", "B1", "--apply").returncode, 0)
        self.set_state(free={"/": 40 * kit.GB})
        self.change_setting("RP_REFRESH_WITHOUT=stock export")
        result = self.day("go", "B1", "--apply")
        self.assertEqual((result.returncode, self.ran()), (1, []))
        self.assertIn("RP_REFRESH_WITHOUT=stock export leaves page sets out, and a day needs all of them. Put RP_REFRESH_WITHOUT= into a file", result.stderr)
        for command in ("back", "abort"):
            with self.subTest(command=command):
                self.assertEqual(self.day(command, "B1", "--apply").returncode, 0)
                self.assertEqual(self.ran(), [["day", command, "B1", "--apply"]])
        self.assertEqual(self.day("check", "B1").returncode, 0)

    def test_only_the_option_makes_a_day_write(self):
        self.with_worker()
        for words, loads in ((("check", "B1", "--sends=wait before --apply now"), "free"), (("go", "B1", "--sends", "--apply it"), "free"), (("go", "B1", "--app"), "held")):
            with self.subTest(words=words):
                self.day(*words)
                self.assertEqual(({call["loads"] for call in self.actions("run")}, bool(self.actions("exec"))), ({loads}, loads == "held"))

    @unittest.skipUnless(kit.IN_CONTAINER, "makes the roll locks in /root of a container")
    def test_the_locks_of_the_rolls(self):
        self.with_worker()
        self.assertIn("--with-roll-lock needs a caller that holds the lock of the rolls", self.day("go", "B1", "--apply", before=("--with-roll-lock",)).stderr)
        path = kit.ROLL_LOCKS[1]
        self.addCleanup(path.unlink, missing_ok=True)
        self.hold(path)
        result = self.day("go", "B1", "--apply")
        self.assertEqual((result.returncode, self.ran()), (3, []))
        self.assertIn(f"A roll holds {path}. The day did not start.", result.stderr)
        self.assertEqual(self.day("go", "B1", "--apply", before=("--with-roll-lock",)).returncode, 0)
        self.assertEqual(self.day("status", "B1").returncode, 0)

    def test_a_running_command_and_a_running_load_are_not_disturbed(self):
        self.with_worker()
        held = self.hold(self.lock)
        self.assertEqual((self.day("status", "B1").returncode, self.actions("run")), (3, []))
        held.close()
        self.hold(kit.lock_path(kit.LOADS))
        result = self.day("go", "B1", "--apply")
        self.assertEqual((result.returncode, self.actions("run")), (3, []))
        self.assertIn("A refresh, a backup or a restore of the other RP service runs. The day did not start.", result.stderr)

    def test_a_day_needs_the_worker_and_the_key(self):
        self.deploy()
        self.assertIn("RP_WORKER is off, and a day needs the Gateway of the App", self.day("check", "A1").stderr)
        self.key()
        self.on()
        self.deploy("update")
        (self.volume() / "key").unlink()
        self.assertIn(f"The key of the Gateway is missing. {kit.MAKE_KEY}{kit.PROJECT}", self.day("check", "A1").stderr)
        self.assertEqual(self.actions("run"), [])

    def test_a_day_that_does_not_end_is_stopped(self):
        self.with_worker()
        self.change_setting("RP_REFRESH_LIMIT=5")
        result = self.day("check", "B1", code="runs", PERODUA_RP_MINUTE="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("The day ran longer than 5 minutes and was stopped. The same command goes on", result.stderr)
        self.assertEqual(json.loads(self.state.read_text())["once"], [])

    def test_a_file_for_the_program(self):
        self.with_worker()
        given = self.tmp / "given"
        given.write_text("PAGE=WORDS\n")
        for name in ("looked.txt", "receipts/one.json"):
            with self.subTest(name=name):
                self.assertEqual(self.ok("tool", "day-file", name, given), f"/reports/day-files/{name}\n")
                file = self.dir / "reports" / "day-files" / name
                found = file.stat()
                self.assertEqual((file.read_text(), stat.S_IMODE(found.st_mode), found.st_uid), ("PAGE=WORDS\n", 0o400, 10001))
                self.assertEqual((stat.S_IMODE(file.parent.stat().st_mode), file.parent.stat().st_uid), (0o700, 10001))
        self.assertIn("Cannot read", self.refused(1, "tool", "day-file", "looked.txt", self.tmp / "none"))
        receipts = self.tmp / "receipts"
        receipts.mkdir()
        self.assertIn("has no JSON file", self.refused(1, "tool", "day-file", "A1+A3/receipts", receipts))
        for name in ("one.json", "two.json", "notes.txt"):
            (receipts / name).write_text("{}\n")
        self.assertEqual(self.ok("tool", "day-file", "A1+A3/receipts", receipts), "/reports/day-files/A1+A3/receipts\n")
        (receipts / "one.json").unlink()
        self.ok("tool", "day-file", "A1+A3/receipts", receipts)
        self.assertEqual([path.name for path in (self.dir / "reports/day-files/A1+A3/receipts").iterdir()], ["two.json"])
        for name in ("../x", ".x", "a/b/c", "a b", ""):
            with self.subTest(name=name):
                self.refused(2, "tool", "day-file", name, given)

    def test_the_rights(self):
        self.with_worker()
        given = self.tmp / "rights-odoo.json"
        given.write_text('{"users": []}')
        for code, wanted in ((0, 0), (4, 4), (1, 1)):
            with self.subTest(code=code):
                result = self.tool("rights", given, code=code, out="Differences: 0\n")
                self.assertEqual((result.returncode, result.stdout), (wanted, "Differences: 0\n"))
                self.assertEqual(self.started(), [["page-rights", "--odoo", "/reports/.rights-odoo.json", "--report", "/reports/day-files/rights.json"]])
                self.assertEqual(self.actions("run")[0]["given"], ['{"users": []}', "0o400", 10001])
                self.assertFalse((self.dir / "reports" / ".rights-odoo.json").exists())

    def test_usage(self):
        self.with_worker()
        for args in (("tool", "day"), ("tool", "day", "--"), ("tool", "day", "--", "restore"), ("tool", "day", "now", "--", "days"), ("tool", "day", "--dry-run", "--", "days"),
                     ("tool", "guard", "state", "--domain", "forecast", "--", "x"), ("status", "--", "x"), ("tool", "rights"), ("tool", "day-file", "one"),
                     ("tool", "targets"), ("tool", "targets", "b1"), ("tool", "targets", "B1", "now"), ("tool", "targets", "B1", "check", "--dry-run")):
            with self.subTest(args=args):
                self.assertEqual(self.run_script(*args).returncode, 2, self.outputs[-1])


class TypedPlans(DayCase):
    def setUp(self):
        super().setUp()
        self.with_worker()
        self.tables = dict.fromkeys(kit.load_checks().TYPED_PLANS, ()) | {"mvp_line": ['{"id":"a","adjustment":5}', '{"id":"b","adjustment":0.10}'], "plan_note": ['{"own":["one\\ntwo"]}']}
        self.set_state(plans=self.tables)

    def files(self):
        return sorted((self.dir / "reports" / "day-files").glob("*"))

    def test_the_file_has_each_row(self):
        found = json.loads(self.ok("tool", "typed-plans"))
        file, = self.files()
        self.assertEqual((found["file"], found["rows"], found["absent"], found["tables"]["mvp_line"]), (f"/reports/day-files/{file.name}", 3, [], 2))
        self.assertRegex(file.name, r"^typed-plans-\d{8}-\d{6}-\d{3}\.jsonl\.gz$")
        with gzip.open(file, "rt") as text:
            self.assertEqual(text.read().splitlines(), [f"{table} {row}" for table, rows in self.tables.items() for row in rows])
        self.assertEqual(stat.S_IMODE(file.parent.stat().st_mode), 0o700)

    def test_the_same_rows_make_no_second_file(self):
        digest = json.loads(self.ok("tool", "typed-plans"))["digest"]
        kept, = self.files()
        kept.rename(kept.with_name("first"))
        self.set_state(plans={**self.tables, "mvp_line": self.tables["mvp_line"][::-1]})
        self.assertIsNone(json.loads(self.ok("tool", "typed-plans", digest))["file"])
        self.assertEqual([path.name for path in self.files()], ["first"])
        self.set_state(plans={**self.tables, "mvp_line": self.tables["mvp_line"][:1]})
        found = json.loads(self.ok("tool", "typed-plans", digest))
        self.assertEqual((found["rows"], len(self.files())), (2, 2))

    def test_no_half_file_stays(self):
        self.set_state(plans={**self.tables, "plan_note": "gone"})
        message = self.refused(1, "tool", "typed-plans")
        self.assertIn("RP does not give the rows of its MVPs: the server closed the connection", message)
        self.assertIn("The values that users typed in the MVPs of RP are in no file", message)
        self.assertEqual(self.files(), [])
        del self.tables["plan_note"]
        self.set_state(plans=self.tables)
        self.assertEqual(json.loads(self.ok("tool", "typed-plans"))["absent"], ["plan_note"])

    def test_usage(self):
        for args in (("tool", "typed-plans", "FILE"), ("tool", "typed-plans", "ab", "cd"), ("tool", "typed-plans", "--dry-run")):
            self.refused(2, *args)


class TargetCase(DayCase):
    def setUp(self):
        super().setUp()
        self.with_adapter()
        self.writes("svcpart_mvp,svcpart_mvp_lines,power_receipt_flag,ebs_po")
        self.list = self.place_of_adapter / "rp_api.targets"

    def writes(self, names, **changes):
        found = self.adapter(image=IMAGE, args=["db", "serve", "--config", CONFIG], **changes)
        found["env"] = [*found["env"], f"ISS_WRITES_TARGETS={names}", "ISS_SERVE_RP_TARGETS=an_older_one", "PATH=/usr/bin"]
        self.set_state(adapters={adapter.HOST: found})


class Targets(TargetCase):
    def test_the_list_of_a_day_is_proved_and_written(self):
        text = self.ok("tool", "targets", "B1", "--dry-run")
        self.assertIn(f"The adapter takes the list: {TARGETS.replace(',', ', ')}. This proof has no network and no login.", text)
        self.assertIn(f"DRY-RUN: tool targets would write this line into {self.list}. Nothing was changed.\nISS_SERVE_RP_TARGETS={TARGETS}\n", text)
        self.assertFalse(self.list.exists())
        text = self.ok("tool", "targets", "B1")
        self.assertEqual((self.list.read_text(), stat.S_IMODE(self.list.stat().st_mode)), (f"ISS_SERVE_RP_TARGETS={TARGETS}\n", 0o644))
        self.assertIn(f"make the container {adapter.HOST} again with one option more, --env-file {self.list}, and then run: sudo bash rp-service.sh tool targets B1 check", text)
        proof, = (call for call in self.calls() if "targets-try" in call.get("args", ()))
        words = proof["args"]
        self.assertEqual((words[words.index("--network") + 1], words[words.index("--volumes-from") + 1], words[words.index("-") - 1]), ("none", f"{adapter.HOST}:ro", IMAGE))
        self.assertNotIn("--user", words)
        self.assertEqual({line.partition("=")[0] for line in proof["adapter_env"].splitlines()},
                         {"ISS_SERVE_API_KEY_FILE", "ISS_SERVE_RP_API_KEY_FILE", "ISS_SERVE_HOST", "ISS_WRITES_TARGETS"})
        self.assertEqual(self.server.asked[-1:], ["/v1/version"])
        self.assertEqual(sorted(path.name for path in self.place_of_adapter.iterdir()), ["rp_api.key", "rp_api.targets", "serve_api.key"])

    def test_a_later_day_has_the_tables_of_the_days_before_it(self):
        self.ok("tool", "targets", "B2")
        self.assertEqual(self.list.read_text(), f"ISS_SERVE_RP_TARGETS={TARGETS},ebs_po\n")

    def test_a_list_that_the_adapter_refuses_is_not_written(self):
        self.list.write_text("ISS_SERVE_RP_TARGETS=\n")
        cases = [
            (lambda: self.writes("svcpart_mvp,svcpart_mvp_lines"), "B1", "The setting ISS_WRITES_TARGETS of the adapter does not have: power_receipt_flag."),
            (lambda: self.writes(TARGETS, env=[*self.adapter()["env"], "ISS_WRITES_ENABLED=false"]), "B1", "its setting ISS_WRITES_ENABLED is off"),
            (lambda: self.writes(TARGETS), "A1", "This release has no owner day A1. Its owner days are: B1 B2."),
            (lambda: (self.tmp / "modules/rp/interfaces/oracle/door.py").write_text(MODULES["rp/interfaces/oracle/door.py"].replace('"svcpart_mvp", "svcpart_mvp_lines"', '"svcpart_mvp",')), "B1",
             "ISS_SERVE_RP_TARGETS names svcpart_mvp without svcpart_mvp_lines"),
        ]
        for make, day, message in cases:
            with self.subTest(message=message):
                make()
                self.assertIn(message, self.refused(1, "tool", "targets", day))
                self.assertEqual(self.list.read_text(), "ISS_SERVE_RP_TARGETS=\n")

    def test_the_running_adapter_is_asked(self):
        self.server.targets = ["svcpart_mvp", "svcpart_mvp_lines"]
        message = self.refused(4, "tool", "targets", "B1", "check")
        self.assertRegex(message, r"The adapter 0\.141\.0 at http://\S+ does not let RP write to: power_receipt_flag\.")
        self.assertIn("Write the list with: sudo bash rp-service.sh tool targets B1. Then start the adapter with it.", message)
        self.server.targets = [*TARGETS.split(","), "ebs_po"]
        self.assertEqual(self.ok("tool", "targets", "B1", "check"),
                         f"RP may write to: {TARGETS.replace(',', ', ')}. The adapter also has, for a later day: ebs_po.\n")
        self.assertEqual(set(self.server.asked), {"/v1/version"})
        self.server.callers.clear()
        self.assertIn("refuses the key that RP has (HTTP 401)", self.refused(1, "tool", "targets", "B1", "check"))

    def test_a_key_that_an_update_held_back_is_no_go(self):
        self.server.targets = [*TARGETS.split(",")]
        self.key_file().rename(self.key_file().with_name(adapter.HELD))
        asked = len(self.server.asked)
        message = self.refused(1, "tool", "targets", "B1", "check")
        self.assertIn("RP does not use its key of the Oracle adapter now, because an update held it back. Run: sudo bash rp-service.sh adapter-key", message)
        self.assertEqual(len(self.server.asked), asked)

    def test_the_list_has_one_writer_and_the_check_waits_for_nobody(self):
        self.server.targets = [*TARGETS.split(",")]
        held = self.hold(self.lock)
        for more in ((), ("--dry-run",)):
            self.assertIn("Another rp-service.sh command runs now", self.refused(3, "tool", "targets", "B1", *more))
        self.ok("tool", "targets", "B1", "check")
        self.assertFalse(self.list.exists())
        held.close()
        self.ok("tool", "targets", "B1")
        proof, = (call for call in self.calls() if "targets-try" in call.get("args", ()))
        self.assertEqual(proof["lock"], "held")

    def test_nothing_shows_a_key(self):
        for args in (("tool", "targets", "B1"), ("tool", "targets", "B1", "--dry-run")):
            self.ok(*args)
        for text in self.outputs + self.logs:
            for key in (adapter.OWN, adapter.ODOO):
                self.assertNotIn(key, text)
        self.assertTrue(re.fullmatch(r"ISS_SERVE_RP_TARGETS=[a-z_,]+\n", self.list.read_text()))


if __name__ == "__main__":
    unittest.main()
