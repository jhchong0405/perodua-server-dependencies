import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_rp_service as kit

SOURCE = kit.SCRIPTS / "rp-cut"
sys.path.insert(0, str(SOURCE))
try:
    import calls
    import cut
    import rules
finally:
    sys.path.remove(str(SOURCE))

EQUAL = {"different": 0, "rows": {"rp": 5, "odoo": 5}, "on_the_way": 1, "refused_by_odoo": 0, "alarms": {}}
PROOF = {"events": 28, "proved": 26, "missing": ["price", "copies_iddi"], "wrong": [], "loads": 1, "days": 1, "complete": False}
DECISION = "The owner said on 27/12: go directly, do not wait"


@unittest.skipUnless(kit.IN_CONTAINER, "makes the roll locks in /root of a container")
class Join(kit.WorkerCase):
    def setUp(self):
        super().setUp()
        self.with_worker()
        environment = mock.patch.dict(os.environ, self.env)
        environment.start()
        self.addCleanup(environment.stop)
        self.runner = calls.Runner(self.tmp / "calls")
        self.service = calls.Service(self.runner, self.dir, kit.PROJECT)

    def gateway(self, **answers):
        server = kit.start_gateway(self, **answers)
        self.set_state(gateway=server.address)
        return server

    def job(self, dry_run=False, **changes):
        settings = {"RP_WORKER": "off", **rules.read_pairs(self.dir / "rp-service.env"), **changes}
        return SimpleNamespace(settings=settings, service=self.service, run=self.runner, project=kit.PROJECT, decision=DECISION,
                               options=SimpleNamespace(rp_dir=self.dir, dry_run=dry_run), domain="forecast", at=rules.now(), address="https://rp.example.com/rp",
                               kit=lambda words: f"sudo bash rp-service.sh {words}", how=lambda words: f"sudo bash rp-cut.sh {words}")

    def answer(self, found, code=0):
        self.set_state(tool_code=code, tool_out=f"a line of the container\n{json.dumps(found, indent=2)}\n")

    def wrong(self, function, *arguments):
        with self.assertRaises(rules.Wrong) as caught:
            function(*arguments)
        return str(caught.exception)

    def hold_the_rolls(self):
        for name in calls.ROLL_LOCKS:
            self.addCleanup((calls.ROOT / name).unlink, missing_ok=True)
            handle = calls.take(calls.ROOT / name)
            self.addCleanup(os.close, handle)
            self.runner.held.append(handle)

    def test_the_check_reads_the_state_of_the_worker(self):
        server = self.gateway()
        self.assertEqual(cut.point_worker(self.job()), f"the worker runs. {kit.PROVED}")
        asked = list(server.asked)
        self.assertIn("The key has no proof yet", cut.point_worker(self.job(dry_run=True)))
        self.assertEqual(server.asked, asked)
        cut.release_with_worker(self.job())
        server.key = "rp-feed@example.com:another"
        text = self.wrong(cut.point_worker, self.job())
        self.assertIn("rp-service.sh tool gateway ended with 1: ERROR: Odoo refuses the saved key of rp-feed@example.com (HTTP 401)", text)
        self.assertIn("When Odoo refuses the saved key, run sudo bash rp-cut.sh key", text)
        for life in ("restarting", "paused", "exited", "created"):
            with self.subTest(life=life):
                self.set_state(worker_status=life)
                self.assertIn(f"does not run: on, and its container does not run ({life})", self.wrong(cut.point_worker, self.job()))
        self.set_state(worker_status="running", running=["db1", "api1", "web1"])
        self.assertIn("does not run: on, and its container is missing", self.wrong(cut.point_worker, self.job()))
        self.set_state(running=["db1", "api1", "web1", "worker1"])
        (self.volume() / "key").unlink()
        self.assertIn("The key of the Gateway is missing. Run sudo bash rp-cut.sh key", self.wrong(cut.point_worker, self.job()))
        self.on(RP_WORKER="off")
        self.deploy("update")
        self.assertIn("RP_WORKER is off", self.wrong(cut.point_worker, self.job()))
        self.assertIn("does not run: off", self.wrong(cut.point_worker, self.job(RP_WORKER="on")))

    def test_a_new_key_goes_through_the_real_script(self):
        secret = "ab" * 32
        self.gateway(key=f"rp-forecast:{secret}")
        self.assertIn("DRY-RUN: tool gateway would ask", self.service.prove_key("--dry-run"))
        self.log.unlink(missing_ok=True)
        self.service.save_key("rp-forecast", secret)
        self.assertEqual((self.volume() / "key").read_text(), f"rp-forecast:{secret}\n")
        self.assertEqual(self.service.prove_key(), "Odoo takes the saved key of rp-forecast and refuses a wrong key.")
        self.assertNotIn(secret, self.log.read_text())
        for path in (self.tmp / "calls").iterdir():
            self.assertNotIn(secret, path.read_text())
        with self.service.alone():
            self.assertIn("Another rp-service.sh command runs now", self.wrong(self.service.save_key, "rp-forecast", secret))
        (self.dir / "rp-service.sh").write_text("exit 2\n")
        self.assertIn("is of an older kit", self.wrong(self.service.prove_key))

    def test_the_comparison(self):
        self.answer(EQUAL)
        self.assertEqual(self.service.comparison(60), "0 different, 5 rows on both sides, 1 on their way")
        for change in ({"different": 2, "alarms": {"DIFFERENT": "Forecast 7 is not the same."}}, {"refused_by_odoo": 3}):
            with self.subTest(change=change):
                self.answer({**EQUAL, **change}, code=2)
                self.assertEqual(self.service.call("comparison", "tool", "comparison").code, calls.DIFFERENT)
                text = self.wrong(self.service.comparison, 60)
                self.assertIn("RP and Odoo are not equal", text)
                self.assertIn(f"{change.get('different', 0)} different, 5 rows in RP and 5 in Odoo, {change.get('refused_by_odoo', 0)} refused", text)
        self.set_state(tool_code=1, tool_out="There is no comparison. RP must own the forecasts in RP and in Odoo.\n")
        self.assertIn("rp-service.sh tool comparison ended with 1", self.wrong(self.service.comparison, 60))

    def test_the_proof_and_the_owner_decision(self):
        self.answer(PROOF)
        self.assertIn("There is no proof of the forecasts yet", self.wrong(cut.point_proof, self.job()))
        (self.dir / "reports" / "forecast-proof.json").write_text("{}")
        self.assertIn(f"26 of 28 events, 1 loads in a row on 1 working days. Not proved: price, copies_iddi. Owner decision: {DECISION}",
                      cut.point_proof(self.job()))
        self.answer({**PROOF, "wrong": ["approve"]})
        self.assertIn("does not cover a wrong event: approve", self.wrong(cut.point_proof, self.job()))
        self.answer(PROOF, code=1)
        self.assertIn("tool proof show ended with 1", self.wrong(cut.point_proof, self.job()))

    def test_the_guard(self):
        for action in ("on", "off", "state"):
            for domain in cut.DOMAINS:
                with self.subTest(action=action, domain=domain):
                    self.set_state(tool_code=0, tool_out="off\n" if action == "off" else "on\n")
                    self.assertEqual(self.service.guard(action, domain), "off" if action == "off" else "on")
        self.set_state(tool_code=1, tool_out="ValueError: Wait for the open forecast runs.\n")
        self.assertIn("rp-service.sh tool guard on --domain forecast --wait 30 ended with 1", self.wrong(self.service.guard, "on", "forecast"))

    def test_the_questions(self):
        self.set_state(answers={
            "runs": '{"open": 2, "names": ["one", "two"]}\n', "number": '{"forecast": 41}\n',
            "waiting": '{"rows": 3, "codes": {}, "refused": 1, "waiting": 4, "decisions": 1}\n',
            "owner": '{"forecast": {"owner": "rp", "since": "2026-12-27T05:00:00Z"}}\n'})
        self.assertEqual((self.service.open_runs(), self.service.waiting(), self.service.highest()), (2, (4, 1), 41))
        self.assertEqual(self.service.owner("forecast"), {"owner": "rp", "since": "2026-12-27T05:00:00Z"})
        self.assertEqual(self.service.owner("seasons"), {"owner": None, "since": None})

    def test_the_load_and_the_backup_beside_the_locks_of_the_cut(self):
        self.service.trial(60)
        self.assertEqual(self.service.refresh(60).code, 1)
        self.hold_the_rolls()
        found = self.service.refresh(60)
        self.assertEqual(found.code, 0, found.err)
        self.service.backup(60)
        self.assertTrue((self.dir / "backups" / rules.read_pairs(self.dir / "last-backup")["FILE"]).is_file())
        with self.service.alone():
            self.assertEqual(self.service.refresh(60).code, calls.BUSY)

    def test_the_timers_and_the_records(self):
        self.systemd()
        units = [Path("/etc/systemd/system") / f"{kit.PROJECT}-{name}" for name in ("backup.service", "backup.timer", "alarms.service", "alarms.timer")]
        for unit in units:
            self.addCleanup(unit.unlink, missing_ok=True)
        choice = self.dir / "refresh-timer-off"
        self.service.timer("off", "refresh")
        self.assertTrue(choice.exists())
        self.service.timer("on", "refresh")
        self.assertFalse(choice.exists())
        self.service.timer("on", "alarms")
        self.assertIn("The daily backup of RP is off", self.wrong(cut.point_backups, self.job()))
        self.service.timer("on", "backup")
        self.assertIn("The last good backup of RP is of never", self.wrong(cut.point_backups, self.job()))
        self.ok("refresh")
        self.ok("backup")
        self.assertIn("the timer runs, the last good backup is of ", cut.point_backups(self.job()))
        self.assertIn(f"commit {kit.COMMIT[:12]}", cut.point_service(self.job()))

    def test_the_pages_and_the_owner(self):
        settings = self.job().settings
        self.assertIn("The pages of RP are open", self.wrong(self.service.close, "forecast"))
        self.service.api("stop")
        self.service.close("forecast")
        self.assertEqual(self.service.answers(settings), "502")
        self.service.api("start")
        self.assertEqual(self.service.answers(settings), "401")


if __name__ == "__main__":
    unittest.main()
