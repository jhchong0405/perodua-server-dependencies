import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import test_rp_service as kit
import test_rp_service_background as background
import test_rp_service_days as days

FOLDERS = [str(kit.SCRIPTS / name) for name in ("rp-cut", "rp-day")]
sys.path[:0] = FOLDERS
try:
    import calls
    import day
    import rules
finally:
    for folder in FOLDERS:
        sys.path.remove(folder)


class Calls:
    def start(self):
        environment = mock.patch.dict(os.environ, self.env)
        environment.start()
        self.addCleanup(environment.stop)
        self.runner = calls.Runner(self.tmp / "calls")
        self.service = calls.Service(self.runner, self.dir, kit.PROJECT)

    def job(self, *names, **changes):
        settings = {"RP_WORKER": "off", **rules.read_pairs(self.dir / "rp-service.env"), **changes}
        return SimpleNamespace(settings=settings, service=self.service, names=list(names), is_owner=names[0].startswith("B"), is_last=names == (day.LAST_DAY,), domain="+".join(names),
                               options=SimpleNamespace(rp_dir=self.dir), kit=lambda words: f"sudo bash rp-service.sh {words}")


class Program(Calls, days.DayCase):
    def setUp(self):
        super().setUp()
        self.with_worker()
        self.start()

    def answered(self, code, text):
        self.set_state(tool_code=code, tool_out=text)

    def test_the_words_the_exit_code_and_the_last_line_pass(self):
        words = ["check", "A1", "A3", f"--address={days.ADDRESS}", "--sends=He said: yes -- send"]
        for code in (0, 1, 4, 5):
            with self.subTest(code=code):
                self.log.unlink(missing_ok=True)
                self.answered(code, "GO   release  2 pages\nbackup: Make a backup. Then run the same command with --backups FILE\n")
                found = self.service.day(words, 60)
                self.assertEqual((found.code, self.ran()), (code, [["day", *words]]))
                self.assertEqual(day.last_line(found), "backup: Make a backup. Then run the same command with --backups FILE")

    @unittest.skipUnless(kit.IN_CONTAINER, "makes the roll locks in /root of a container")
    def test_a_day_that_writes_runs_under_the_locks_of_rp_day(self):
        self.ok("refresh")
        for name in calls.ROLL_LOCKS:
            self.addCleanup((calls.ROOT / name).unlink, missing_ok=True)
            handle = calls.take(calls.ROOT / name)
            self.addCleanup(os.close, handle)
            self.runner.held.append(handle)
        self.answered(0, "go B1 is done. Closed time: 9 s\n")
        found = self.service.day(["go", "B1", "--apply"], 60, held=True)
        self.assertEqual((found.code, day.last_line(found)), (0, "go B1 is done. Closed time: 9 s"))
        self.service.backup(60)

    def test_files_go_to_the_program(self):
        given = self.tmp / "given.csv"
        given.write_text("a key\n")
        job = self.job("A1", "A3")
        self.assertEqual(day.Day.lend(job, given, "chosen.csv"), "/reports/day-files/A1+A3/chosen.csv")
        self.assertEqual(day.Day.lend(job, given, "B5.release.json"), "/reports/day-files/A1+A3/B5.release.json")
        self.answered(4, "Differences: 1\n")
        given.write_text("{}")
        answer = self.service.good("rights", "tool", "rights", given, fine=(0, calls.DIFFERENT))
        self.assertEqual(answer.code, calls.DIFFERENT)

    def test_the_open_documents(self):
        self.answered(1, json.dumps({"day": "B1", "of_rp": {"document": 2, "other": 1}}) + "\nOpen documents of Odoo: 2.\n")
        job = self.job("B1")
        job.program = lambda command, is_shown, names: self.service.day([command, *names], 60)
        self.assertEqual((day.of_rp(job), self.ran()), (3, [["day", "open"]]))

    def test_the_file_of_the_typed_values(self):
        tables = dict.fromkeys(kit.load_checks().TYPED_PLANS, ()) | {"mvp_line": ['{"id":"a"}']}
        self.set_state(plans=tables)
        job, texts = self.job("B1"), []
        job.say = texts.append
        job.state = SimpleNamespace(facts={}, note=lambda **facts: job.state.facts.update(facts))
        text = day.plans_kept(job)
        file, = (self.dir / "reports/day-files").glob("typed-plans-*")
        self.assertEqual(text, f"{file} has the 1 rows of the MVPs of RP, and each of them was read again")
        self.assertEqual((day.plans_kept(job), texts), (f"no value changed after the file {file}", []))
        self.assertEqual(job.state.facts["typed"], [str(file)])


class Services(Calls, background.BackgroundCase):
    def setUp(self):
        super().setUp()
        self.with_wom()
        self.start()

    def test_the_containers_of_a_day(self):
        self.assertIn("would switch these containers on: changes jobs timed", day.point_services(self.job("B1")))
        self.service.background("on", *day.SERVICES[True])
        self.service.background("on", day.PEOPLE)
        self.assertEqual({name for name in (*day.SERVICES[True], day.PEOPLE) if day.is_on(self.job("B1"), name)}, {*day.SERVICES[True], day.PEOPLE})
        self.assertIn("are on already", day.point_services(self.job("B1")))
        shown = [found[1] for found in day.SHOWN.finditer(self.service.status())]
        self.assertEqual(shown, ["Worker", "Changes", "Jobs", "Timed", "People", "WOM", "WOM key", "Numbers"])
        self.service.background("off", *day.SERVICES[True], day.PEOPLE)
        self.assertFalse(any(day.is_on(self.job("B1"), name) for name in (*day.SERVICES[True], day.PEOPLE)))

    def test_the_last_day_asks_for_the_users_of_wom_before_it_starts(self):
        last = self.job("B6")
        self.assertIn("would switch these containers on: changes jobs timed wom_people", day.point_services(last))
        self.service.background("on", *day.SERVICES[True])
        self.set_state(free_memory=100)
        with self.assertRaisesRegex(rules.Wrong, "the containers wom_people need 256 MB more"):
            day.point_services(last)
        self.set_state(free_memory=8 * kit.GB)
        self.wom_file().unlink()
        for name in ("B5", "B6"):
            with self.assertRaisesRegex(rules.Wrong, "the key of WOM is missing"):
                day.point_services(self.job(name))

    def test_a_day_without_the_address_of_wom_stops(self):
        with self.assertRaisesRegex(rules.Wrong, "RP_WOM_ENDPOINT is empty"):
            day.point_services(self.job("B1", RP_WOM_ENDPOINT=""))
        self.assertIn("changes", day.point_services(self.job("A1", RP_WOM_ENDPOINT="")))


class Targets(Calls, days.TargetCase):
    def setUp(self):
        super().setUp()
        self.start()

    def test_the_point_of_the_targets(self):
        self.server.targets = days.TARGETS.split(",")
        self.assertIn("RP may write to: ", day.point_targets(self.job("B1")))
        self.server.targets = []
        with self.assertRaisesRegex(rules.Wrong, "does not let RP write to: .* Write the list with: sudo bash rp-service.sh tool targets B1"):
            day.point_targets(self.job("B1"))


if __name__ == "__main__":
    unittest.main()
