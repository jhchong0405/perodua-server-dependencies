import io
import json
import os
import re
import shutil
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

import test_rp_cut as kit
import test_rp_service as service

GIVEN = "2026-12-01T08:12:00"
FORECAST_AT_RP = {"forecast": {"owner": "rp", "since": GIVEN + "Z"}}
APPLY = {"load": 1, "rows_of_rp": 7206, "rows_of_odoo": 7206, "different": 0, "two_times": 0}
HISTORY = {
    "schema": "rp.demand-history/2", "equal": True, "not_explained": 0, "two_times": 0, "differences": {},
    "loads": [{"load": 1, "apply": APPLY}, {"load": 2}], "transfers": [{"change": 7}],
}
ROWS = {"demand": 65000, "fact": 41000, "line": 240000, "forecasts": 234152, "no history": 5848}
MONTH = {
    "schema": "rp.demand-month/2", "equal": True, "taken_over": True, "whole": True,
    "different": {"demand": 0, "fact": 0, "line": 0, "totals": 0, "demand_groups_of_odoo": 0},
    "before": {"owner": "odoo", "month": "2027-01-01"}, "after": {"owner": "rp", "made_at": "2026-12-15T06:00:00+00:00"},
    "compared": ROWS, "compared_after": ROWS,
}
BACK = ["timer off refresh", "api stop", "owner demand odoo", "api start", "app number", "tool guard off", "app owner", "timer on refresh"]
POINTS = ["state", "service", "worker", "adapter", "app", "owner", "feed", "loads", "guard", "load", "equal", "rights", "backups", "disk", "memory", "month",
          "night", "roll", "trial"]


class DemandCase(kit.CutCase):
    domain = "demand"

    def setUp(self):
        super().setUp()
        self.settings(RP_ADAPTER_URL="http://adapter:8793")
        self.set("odoo", others={"forecast": {"owner": "rp", "since": GIVEN + "+00:00"}})
        self.set("rp", others=FORECAST_AT_RP)
        self.set(account={**kit.ACCOUNT, "kinds": "rp.forecast.rows,rp.forecast.decision,rp.demand.rows"})
        self.right = {name: value for name, value in self.right.items() if name != "domains"} | {"pages": 92}
        self.save_reports()
        self.history, self.month = self.tmp / "history.json", self.tmp / "month.json"
        self.given()
        self.first = self.world()

    def given(self, history=None, month=None):
        self.history.write_text(json.dumps({**HISTORY, **(history or {})}))
        self.month.write_text(json.dumps({**MONTH, **(month or {})}))

    def check(self, *words, code=0):
        files = ("--history", self.history, "--month", self.month)
        return self.go("check", "--rights", self.rights, *files, *words, code=code, now=kit.CHECK_TIME)

    def stopped(self, point, *words):
        text = self.check("--at", "18:00", *words, code=4)
        line, = [line for line in text.splitlines() if re.search(rf": STOP +{point} ", line)]
        return line


class Check(DemandCase):
    def test_all_points_are_go_and_nothing_changes(self):
        before = self.world()
        text = self.check("--at", "18:00")
        points = [line.partition(": ")[2].split() for line in text.splitlines()]
        self.assertEqual([words[1] for words in points if words[:1] == ["GO"]], POINTS)
        self.assertIn("2 loads, 1 of them applied, and 1 transfers of Odoo made again, 7206 rows in RP and 7206 in Odoo", text)
        self.assertIn("the 234152 forecasts of 2027-01 are equal with the demand of Odoo and of RP, 65000 demand rows on both sides", text)
        self.assertIn("The pages are: Demand Loads and Transfer Demand History.", text)
        self.assertIn("In this time Forecast in RP takes no change, and Approve and Generate IDDI wait.", text)
        self.assertEqual((self.world(), self.changes()), (before, []))

    def test_no_decision_passes_a_difference_on_real_rows(self):
        self.given(history={"equal": False, "not_explained": 3})
        self.assertIn("The report of --history says NOT EQUAL: 3", self.stopped("equal", "--owner-decision", kit.DECISION))
        self.given(month={"equal": False, "different": {"forecasts": 8}})
        self.assertIn("The report of --month says NOT EQUAL: {'forecasts': 8}", self.stopped("equal", "--owner-decision", kit.DECISION))

    def test_a_report_that_proves_nothing_stops(self):
        nothing = "made no applied demand load of Odoo again and compared no row of one"
        for changes, message in (
            ({"history": {"loads": []}}, nothing),
            ({"history": {"loads": [{"load": 2}]}}, nothing),
            ({"history": {"loads": [{"load": 1, "apply": {**APPLY, "rows_of_rp": 0}}]}}, nothing),
            ({"history": {"schema": "rp.cut-check/1"}}, "is not a report of the demand"),
            ({"history": {"schema": "rp.demand-history/1"}}, "its schema is rp.demand-history/1, not rp.demand-history/2"),
            ({"month": {"schema": "rp.demand-month/1"}}, "its schema is rp.demand-month/1, not rp.demand-month/2"),
            ({"history": {"two_times": 3}}, "The report of --history says NOT EQUAL: {'two_times': 3}"),
            ({"history": {"two_times": None}}, "The report of --history says NOT EQUAL: {'two_times': None}"),
            ({"month": {"different": {}}}, "The report of --month says NOT EQUAL: no number"),
            ({"month": {"different": {"line": 0, "totals": 2}}}, "The report of --month says NOT EQUAL: {'line': 0, 'totals': 2}"),
            ({"month": {"compared_after": {**ROWS, "demand": 64999}}}, "does not have the same rows on both sides, or none"),
            ({"month": {"compared": {}, "compared_after": {}}}, "does not have the same rows on both sides, or none"),
            ({"month": {"compared": {**ROWS, "forecasts": 0}, "compared_after": {**ROWS, "forecasts": 0}}}, "does not have the same rows on both sides, or none"),
            ({"month": {"before": {"owner": "rp", "month": "2027-01-01"}}}, "does not compare the whole month"),
            ({"month": {"whole": False}}, "does not compare the whole month"),
            ({"month": {"taken_over": False}}, "does not compare the whole month"),
            ({"month": {"after": {"owner": "rp", "made_at": "2026-12-13T06:00:00+00:00"}}}, "It must be of the last 48 hours"),
        ):
            with self.subTest(changes=changes):
                self.given(**changes)
                self.assertIn(message, self.stopped("equal"))
        text = self.go("check", "--rights", self.rights, "--history", self.history, code=4, now=kit.CHECK_TIME)
        self.assertIn("Give the report of tools.odoo_exit.demand_month with --month FILE", text)

    def test_rp_must_own_the_forecasts_on_both_sides(self):
        self.set("rp", others={"forecast": {"owner": "odoo", "since": None}})
        self.assertIn("Owner of the forecasts: rp in Odoo, odoo in RP", self.stopped("owner"))
        self.set("rp", others=FORECAST_AT_RP)
        self.set("odoo", others={})
        self.assertIn("Owner of the forecasts: odoo in Odoo, rp in RP", self.stopped("owner"))

    def test_an_older_copy_of_rp_does_not_get_the_demand(self):
        self.set("rp", others={"forecast": {"owner": "rp", "since": "2026-11-20T08:12:00Z"}})
        line = self.stopped("owner")
        self.assertIn(f"RP says that it owns the forecasts since 2026-11-20T08:12:00Z, and Odoo gave them at {GIVEN}+00:00. This is an older copy of RP", line)
        self.assertIn("First do docs/rp-cut.md, section 7, for the domain forecast", line)

    def test_an_open_demand_load_of_odoo_stops(self):
        self.set("odoo", demand_loads=1)
        self.assertIn("1 demand loads are open in Odoo. A Draft counts too", self.stopped("loads"))

    def test_rp_must_reach_oracle_and_may_send_the_demand(self):
        self.settings()
        self.assertIn("RP_ADAPTER_URL is empty, and only RP loads the demand after the cut", self.stopped("adapter"))
        self.settings(RP_ADAPTER_URL="http://adapter:8793")
        self.set(fail={"tool adapter": [1]})
        self.assertIn("tool adapter ended with 1", self.stopped("adapter"))
        self.set(fail={}, account=kit.ACCOUNT)
        self.assertIn("The account rp-forecast cannot send Demand History", self.stopped("feed"))

    def test_the_rights_come_from_the_report_of_all_pages(self):
        self.right = {**self.right, "pages": 0, "domains": ["demand"]}
        self.save_reports()
        self.assertIn("give the report of tools.odoo_exit.page_rights", self.stopped("rights"))

    def test_the_demand_has_no_key_of_its_own(self):
        text = self.go("key", code=1)
        self.assertIn("Demand History uses the key of the domain forecast. Nothing was changed", text)
        self.assertEqual(self.changes(), [])


class Cut(DemandCase):
    def test_the_cut_gives_the_demand_to_rp(self):
        text = self.cut()
        self.assertEqual(self.changes(), kit.CUT)
        self.assert_rp_owns()
        self.assertIn("compare: done", text)
        self.assertIn("Demand History is open again. The menu opens it in RP", text)
        self.assertTrue(self.world()["rp"]["pages"])

    def test_a_load_that_fails_brings_everything_back(self):
        self.set(fail={"refresh": [9, 9]})
        text = self.cut(code=1)
        self.assert_odoo_owns()
        self.assertIn("The cut did not take place", text)
        self.assertEqual(self.world()["rp"]["others"], FORECAST_AT_RP)

    def test_a_difference_after_the_cut_stops_and_names_the_way_back(self):
        self.set("rp", different=2)
        text = self.cut(code=1)
        self.assertIn("RP and Odoo are not equal: 2 different", text)
        self.assertIn("The way back is sudo bash rp-cut.sh back --domain demand --project perodua-rp", text)
        self.assert_rp_owns()


class Back(DemandCase):
    looks = 1

    def setUp(self):
        super().setUp()
        self.cut()

    def test_the_way_back_takes_the_pages_away_for_the_last_comparison(self):
        self.set("rp", number=812)
        text = self.go("back", "--dry-run")
        self.assertIn("In this time all pages of RP are away, Forecast too. A draft or a Dry-run of a demand load does not go to Odoo", text)
        text = self.go("back")
        self.assertEqual(self.changes(), BACK)
        self.assert_odoo_owns()
        self.assertTrue(self.world()["rp"]["pages"])
        self.assertRegex(text, "Closed time for the users: [0-9]+ s")
        self.assertIn("Odoo has each change of RP, owner odoo. Its demand loads are saved in FILE. 1 of them are drafts.", text)
        self.assertEqual(self.world()["odoo"]["number"], 812)
        self.assertIn("Make a new Dry-run in Odoo before the next Apply", text)
        self.assertNotIn("restore", " ".join(self.log()))

    def test_it_waits_for_the_last_changes_and_the_last_requests(self):
        self.set("rp", waiting=[3, 2, 0], runs=[1, 0], requests=[0, 0, 2, 1, 0])
        self.assertIn("1 demand loads and requests of users are open in RP", self.go("back", code=1, limits={"runs": 0}))
        self.assertEqual(self.changes(), [])
        self.set("rp", waiting=[3, 2, 0], runs=[1, 0], requests=[0, 0, 2, 1, 0])
        self.go("back")
        self.assert_odoo_owns()
        self.assertEqual(self.world()["rp"]["requests"], [])
        self.assertGreater(self.log().index("owner demand odoo"), self.log().index("tool comparison"))

    def test_a_request_of_a_user_that_waits_keeps_the_demand_in_rp(self):
        self.set("rp", requests=[0, 0] + [2] * 5000)
        text = self.go("back", code=1, limits={"drain": 1})
        self.assertIn("drain: FAILED", text)
        self.assertIn("2 demand loads and requests of users are open in RP. Wait for their end on the page Demand Loads", text)
        self.assertNotIn("owner demand odoo", self.log())
        self.assertTrue(self.world()["rp"]["pages"])
        self.assert_rp_owns()

    def test_rp_closes_only_after_odoo_said_that_nothing_is_open(self):
        older = "2026-12-15 10:00:00"
        self.set("odoo", late=[{}] * self.looks + [{"waiting": 1900}, {"waiting": 0, "reported_at": older}, {"missing": 1}, {"missing": 0}])
        self.go("back")
        self.assertEqual(self.world()["odoo"]["late"], [])
        self.assert_odoo_owns()

    def test_a_report_that_came_before_the_last_change_keeps_the_demand_in_rp(self):
        self.set("odoo", late=[{"reported_at": "2026-12-15 10:00:00"}] * 5000)
        text = self.go("back", code=1, limits={"close": 1})
        self.assertIn("The last report of RP in Odoo is of 2026-12-15 10:00:00 UTC and says: nothing is open", text)
        self.assert_rp_owns()

    def test_a_report_of_open_changes_that_stays_keeps_the_demand_in_rp(self):
        self.set("odoo", feed={**self.world()["odoo"]["feed"], "waiting": 4})
        text = self.go("back", code=1, limits={"close": 1})
        self.assertRegex(text, "The last report of RP in Odoo is of 2026-12-15 [0-9:]+ UTC and says: 4 waiting")
        self.assertIn("The way back did not take place. RP is still the owner", text)
        self.assert_rp_owns()
        self.assertTrue(self.world()["rp"]["pages"])
        self.assertNotIn("owner demand odoo", self.log())

    def test_a_refused_row_keeps_the_demand_in_rp(self):
        self.set("rp", refused=1)
        text = self.go("back", code=1)
        self.assertIn("Odoo refused 1 rows of RP. Correct them first: sudo bash rp-service.sh tool sql demand", text)
        self.assertEqual(self.world()["rp"]["owner"], "rp")
        self.assertIn("The way back did not take place. RP is still the owner", text)
        self.assertFalse((self.rp / "refresh-timer-off").exists())

    def test_a_change_at_the_last_moment_is_sent_and_then_it_closes(self):
        self.set("rp", waiting=[0, 0, 2, 0])
        self.set(fail={"owner demand odoo": [1]})
        self.go("back")
        steps = [line for line in self.log() if line in ("owner demand odoo", "tool comparison")]
        self.assertEqual(steps, ["tool comparison", "owner demand odoo"] * 2)
        self.assertEqual(self.world()["rp"]["waiting"], [])
        self.assert_odoo_owns()

    def test_a_way_back_that_ends_early_goes_on(self):
        for key in BACK:
            for when in ("before", "after"):
                with self.subTest(key=key, when=when):
                    self.change(self.first)
                    shutil.rmtree(self.place, ignore_errors=True)
                    self.cut()
                    self.set(kill={key: when})
                    self.go("back", code=-9)
                    if key in BACK[1:3]:
                        self.set("rp", pages=True)
                    self.go("back")
                    self.assert_odoo_owns()
                    self.assertTrue(self.world()["rp"]["pages"])

    def test_a_close_that_rp_always_refuses_leaves_the_demand_in_rp(self):
        self.set(fail={"owner demand odoo": [1] * 5})
        self.assertIn("The way back did not take place. RP is still the owner", self.go("back", code=1))
        self.assertEqual((self.log().count("owner demand odoo"), self.world()["rp"]["owner"]), (5, "rp"))

    def test_the_forecasts_stay_in_rp_while_rp_owns_the_demand(self):
        (self.tmp / "domain").write_text("forecast")
        self.domain = "forecast"
        self.set("odoo", others={"demand": {"owner": "rp", "since": "2026-12-15T10:00:05+00:00"}})
        for words, more in (((), ""), (("--rp-lost",), " --rp-lost")):
            with self.subTest(words=words):
                if words:
                    self.set("rp", up=False)
                text = self.go("back", *words, code=1)
                self.assertIn(f"First run sudo bash rp-cut.sh back --domain demand --project perodua-rp{more}", text)
                self.assertEqual(self.changes(), [])

    def test_the_forecasts_wait_for_a_load_after_the_demand_went_back(self):
        (self.tmp / "domain").write_text("forecast")
        self.domain = "forecast"
        self.set("rp", others={"demand": {"owner": "rp", "since": "2026-12-15T09:00:00Z"}})
        self.set("odoo", others={"demand": {"owner": "odoo", "since": "2026-12-15T11:01:00+00:00"}})
        self.assertIn("RP still says that it owns Demand History, and Odoo has it back. First do docs/rp-cut.md, section 7", self.go("back", code=1))
        self.set("rp", others={"demand": {"owner": "odoo", "since": "2026-12-15T10:59:00Z"}})
        refused = "no good load ran after it. First run sudo bash rp-service.sh refresh"
        self.assertIn(refused, self.go("back", code=1))
        self.report.update(taken="2026-12-15T11:30:00+00:00", state="failed")
        self.save_reports()
        self.assertIn(refused, self.go("back", code=1))
        self.assertEqual(self.changes(), [])
        before = self.world()
        self.report["state"] = "swapped"
        self.save_reports()
        self.go("back")
        self.assert_odoo_owns()
        shutil.rmtree(self.place)
        self.change(before)
        self.report["state"] = "failed"
        self.save_reports()
        self.set("rp", others={"demand": {"owner": "odoo", "since": "2026-12-15T11:01:00Z"}})
        self.go("back")
        self.assert_odoo_owns()

    def test_the_way_back_without_rp(self):
        self.set("rp", up=False)
        text = self.go("back", "--rp-lost")
        found = self.world()["odoo"]
        self.assertEqual((found["owner"], found["guard"]), ("odoo", False))
        self.assertGreaterEqual(found["number"], 1_000_000)
        self.assertIn("Odoo has the changes of RP up to batch 1", text)

    def test_the_way_back_without_rp_goes_on_with_changes_that_wait(self):
        self.set("rp", up=False)
        self.set("odoo", feed={**self.world()["odoo"]["feed"], "waiting": 4})
        text = self.go("back", "--rp-lost")
        self.assertIn("At that time 4 changes waited in RP and 0 were refused. They are lost", text)
        self.assertIn("That section saves the changes and the demand loads that Odoo did not get", text)
        self.assertEqual(self.world()["odoo"]["owner"], "odoo")


class Owner(unittest.TestCase):
    def test_only_the_way_back_without_rp_drops_the_open_changes(self):
        told = []

        class Owners:
            def __init__(self, **context):
                self.context = context

            def with_context(self, **more):
                return Owners(**self.context, **more)

            def _set_owner(self, *given):
                told.append((given, self.context))

        cursor = mock.MagicMock(dbname="demo")
        cursor.fetchall.return_value, cursor.fetchone.return_value = [], ("odoo", kit.ADDRESS, "2026-12-15T11:00:00+00:00")
        shell = mock.MagicMock(cr=cursor)
        shell.__getitem__.side_effect = lambda name: {"perodua.domain.owner": Owners()}[name]
        asked = {"database": "demo", "domain": "demand", "owner": "odoo", "address": kit.ADDRESS}
        for more in ({}, {"drop": True}):
            with mock.patch.dict(os.environ, RP_CUT=json.dumps({**asked, **more})), redirect_stdout(io.StringIO()):
                exec((kit.SOURCE / "odoo_owner.py").read_text(), {"env": shell})
        given = ("demand", "odoo", kit.ADDRESS)
        self.assertEqual(told, [(given, {}), (given, {"perodua_drop_open_demand": True})])


class Service(service.WorkerCase):
    RECORD = '{"table": "demand_run", "row": {"number": 1, "state": "draft"}}\n'

    def records(self):
        return sorted((self.dir / "reports").glob("demand-records-*.jsonl"))

    def test_the_owner_of_the_demand_goes_back_with_the_pages_away_and_saves_its_loads(self):
        self.with_worker()
        self.assertIn("The pages of RP are open, and a user can still change the demand history. Run: sudo bash rp-service.sh api stop",
                      self.refused(1, "owner", "demand", "odoo"))
        self.assertEqual(self.actions("exec"), [])
        self.ok("api", "stop")
        self.set_state(answers={"demand-records": self.RECORD})
        said = "RP has {} demand loads that run, {} requests of users that wait, {} changes that wait for the App and {} rows that the App refused"
        for row, message in (("0 rp 1 0 0 0 0", said.format(1, 0, 0, 0)), ("0 rp 0 2 0 0 0", said.format(0, 2, 0, 0)), ("0 rp 0 0 4 1 0", said.format(0, 0, 4, 1)),
                             ("0 odoo 0 0 0 0 0", "The owner of the demand history in the RP database is odoo, not rp")):
            for more in ((), ("--dry-run",)):
                with self.subTest(row=row, more=more):
                    self.set_state(owner_row=row + "\n")
                    self.assertIn(message, self.refused(1, "owner", "demand", "odoo", *more))
                    self.assertEqual(self.records(), [])
        self.set_state(owner_row="1 rp 0 0 0 0 1\n")
        text = self.ok("owner", "demand", "odoo", "--dry-run")
        self.assertIn("DRY-RUN: owner would give the demand history back to odoo", text)
        self.assertIn("1 drafts of demand loads would not go to the App", text)
        call, = self.actions("exec")
        self.assertTrue(call["sql"].endswith("ROLLBACK;\n"))
        self.assertEqual(self.records(), [])
        text = self.ok("owner", "demand", "odoo")
        read, close = (call["sql"] for call in self.actions("exec"))
        self.assertTrue(read.startswith("SET default_transaction_read_only = on;\n"))
        self.assertTrue(close.endswith("COMMIT;\n"))
        self.assertIn("LOCK TABLE rp.demand_request, rp.demand_run, rp.demand_outbox IN SHARE ROW EXCLUSIVE MODE;", close)
        self.assertNotIn("forecast", close)
        file, = self.records()
        self.assertEqual((file.read_text(), oct(file.stat().st_mode & 0o777)), (self.RECORD, "0o600"))
        self.assertIn(f"The owner of the demand history in the RP database is odoo now. RP takes no change of the demand history. Its demand loads are saved in {file}. "
                      "1 of them are drafts, which do not go to the App: make them again there.", text)

    def test_the_demand_stays_when_its_loads_cannot_be_saved(self):
        self.with_worker()
        self.ok("api", "stop")
        self.set_state(psql=3)
        self.assertIn("The demand loads of RP could not be saved (above). RP keeps the demand history", self.refused(1, "owner", "demand", "odoo"))
        self.assertEqual((len(self.actions("exec")), self.records()), (1, []))

    def lost(self):
        self.with_worker()
        self.ok("api", "stop")
        self.set_state(odoo_owners=[["demand", "odoo"], ["forecast", "rp"]], rp_owners="demand rp\nforecast rp\n", owner_row="1 1 2 9\n",
                       answers={"demand-records": self.RECORD})

    def test_a_lost_rp_gives_up_the_changes_that_odoo_did_not_get_and_saves_them(self):
        self.lost()
        self.assertIn("The worker of RP runs, and it sends the old changes. First run sudo bash rp-service.sh stop, then sudo docker compose",
                      self.refused(1, "owner", "demand", "odoo", "--after-lost"))
        self.set_state(running=["db1"])
        self.set_state(odoo_owners=[["demand", "rp"], ["forecast", "rp"]])
        self.assertIn("The App says that RP owns the demand history. First run: sudo bash rp-cut.sh back --domain demand --project perodua-rp --rp-lost",
                      self.refused(1, "owner", "demand", "odoo", "--after-lost"))
        self.set_state(odoo_owners=None)
        self.assertIn("The App does not say who owns the demand history", self.refused(1, "owner", "demand", "odoo", "--after-lost"))
        self.assertEqual(self.records(), [])
        self.set_state(odoo_owners=[["demand", "odoo"], ["forecast", "rp"]])
        self.assertIn("DRY-RUN: owner would save and give up 9 changes, 1 open demand loads and 2 requests of users",
                      self.ok("owner", "demand", "odoo", "--after-lost", "--dry-run"))
        self.assertTrue(self.actions("exec")[-1]["sql"].endswith("ROLLBACK;\n"))
        self.assertEqual(self.records(), [])
        text = self.ok("owner", "demand", "odoo", "--after-lost")
        file, = self.records()
        self.assertEqual(file.read_text(), self.RECORD)
        self.assertIn(f"The App did not get 9 changes, 1 open demand loads and 2 requests of users. They are saved in {file}: ask the users for them.", text)
        self.assertIn("Next: sudo bash rp-service.sh refresh, then sudo bash rp-service.sh update", text)
        self.set_state(rp_owners="demand odoo\nforecast rp\n")
        self.assertIn("RP does not own the demand history. There is nothing to save", self.ok("owner", "demand", "odoo", "--after-lost"))
        self.assertEqual(self.records(), [file])

    def test_the_comparison_of_the_demand(self):
        self.deploy()
        for code, wanted in ((0, 0), (2, 4), (1, 1)):
            with self.subTest(code=code):
                result = self.tool("comparison", "--domain", "demand", "--last", code=code, out='{"different": 0}\n')
                self.assertEqual(result.returncode, wanted)
                self.assertEqual(self.started(), [["demand-comparison", "--last"]])

    def test_the_question_about_the_demand_only_reads(self):
        self.deploy()
        self.set_state(answers={"demand": '{"runs": 0, "waiting": 0, "refused": 0, "number": 7}\n'})
        self.assertIn('"number": 7', self.ok("tool", "sql", "demand"))
        call, = self.actions("exec")
        self.assertTrue(call["sql"].startswith("SET default_transaction_read_only = on;\n"))

    def test_a_difference_of_the_demand_is_an_alarm(self):
        self.with_worker()
        self.set_state(answers={"demand-comparison": '{"different": 1, "alarms": {"DIFFERENT": "1 demand row is not the same."}}\n'})
        self.assertIn("ALARM demand-feed DIFFERENT: 1 demand row is not the same.", self.ok("alarms"))
        self.set_state(answers={})
        self.assertIn("CLEAR demand-feed DIFFERENT", self.ok("alarms"))


class Judge(unittest.TestCase):
    def test_a_comparison_of_no_row_is_not_equal(self):
        rules = kit.load_module("rules")
        equal = {"different": 0, "rows": {"rp": 5, "odoo": 5}, "on_the_way": 0, "refused_by_odoo": 0, "alarms": {}}
        self.assertIn("0 different, 5 rows on both sides", rules.judged(0, equal, needs_rows=True))
        for change in ({"rows": {"rp": 0, "odoo": 0}}, {"rows": {}}, {"different": None}):
            with self.subTest(change=change), self.assertRaisesRegex(rules.Wrong, "RP and Odoo are not equal"):
                rules.judged(0, {**equal, **change}, needs_rows=True)

    def test_both_comparisons_have_their_own_alarms(self):
        checks, now = service.load_checks(), datetime(2026, 12, 31, 5, 0, tzinfo=timezone.utc)
        ours = {"different": 1, "alarms": {"DIFFERENT": "one"}}
        found, told = checks.judge({}, "running", (), ours, now, (), {"different": 2, "alarms": {"DIFFERENT": "two"}})
        self.assertEqual(told, ["ALARM forecast-feed DIFFERENT: one", "ALARM demand-feed DIFFERENT: two"])
        found, told = checks.judge(found, "running", (), None, now + timedelta(minutes=5), (), None)
        self.assertEqual((told, found["demand"]["different"]), ([], 2))
        found, told = checks.judge(found, "running", (), ours, now + timedelta(minutes=10), (), {})
        self.assertEqual((told, "demand" in found), (["CLEAR demand-feed DIFFERENT"], False))


if __name__ == "__main__":
    unittest.main()
