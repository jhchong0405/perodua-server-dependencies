import json
import re
import unittest
from datetime import datetime, timedelta, timezone

import test_rp_cut as kit
import test_rp_service as service

FORECAST_AT_RP = {"forecast": {"owner": "rp", "since": "2026-12-01T08:12:00Z"}}
HISTORY = {"schema": "rp.demand-history/1", "equal": True, "not_explained": 0, "differences": {}, "loads": [{"load": 1}, {"load": 2}], "transfers": [{"change": 7}]}
MONTH = {
    "schema": "rp.demand-month/1", "equal": True, "taken_over": True, "whole": True, "different": {"totals": 0},
    "before": {"owner": "odoo", "month": "2027-01-01"}, "after": {"owner": "rp", "made_at": "2026-12-15T06:00:00+00:00"}, "compared": {"forecasts": 234152},
}
BACK = ["timer off refresh", "owner demand odoo", "app number", "tool guard off", "app owner", "timer on refresh"]
POINTS = ["state", "service", "worker", "adapter", "app", "owner", "feed", "loads", "guard", "load", "equal", "rights", "backups", "disk", "memory", "month",
          "night", "roll", "trial"]


class DemandCase(kit.CutCase):
    domain = "demand"

    def setUp(self):
        super().setUp()
        self.settings(RP_ADAPTER_URL="http://adapter:8793")
        self.set("odoo", others=["forecast"])
        self.set("rp", others=FORECAST_AT_RP)
        self.set(account={**kit.ACCOUNT, "kinds": "rp.forecast.rows,rp.forecast.decision,rp.demand.rows"})
        self.right = {name: value for name, value in self.right.items() if name != "domains"} | {"pages": 92}
        self.save_reports()
        self.history, self.month = self.tmp / "history.json", self.tmp / "month.json"
        self.given()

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
        self.assertIn("2 loads and 1 transfers of Odoo made again", text)
        self.assertIn("the 234152 forecasts of 2027-01 are equal with the demand of Odoo and of RP", text)
        self.assertIn("The pages are: Demand Loads and Transfer Demand History.", text)
        self.assertIn("In this time Forecast in RP takes no change, and Approve and Generate IDDI wait.", text)
        self.assertEqual((self.world(), self.changes()), (before, []))

    def test_no_decision_passes_a_difference_on_real_rows(self):
        self.given(history={"equal": False, "not_explained": 3})
        self.assertIn("The report of --history says NOT EQUAL: 3", self.stopped("equal", "--owner-decision", kit.DECISION))
        self.given(month={"equal": False, "different": {"forecasts": 8}})
        self.assertIn("The report of --month says NOT EQUAL: {'forecasts': 8}", self.stopped("equal", "--owner-decision", kit.DECISION))

    def test_a_report_that_proves_nothing_stops(self):
        for changes, message in (
            ({"history": {"loads": []}}, "made no demand load of Odoo again"),
            ({"history": {"schema": "rp.cut-check/1"}}, "is not a report of the demand"),
            ({"month": {"whole": False}}, "does not compare the whole month"),
            ({"month": {"taken_over": False}}, "does not compare the whole month"),
            ({"month": {"after": {"made_at": "2026-12-13T06:00:00+00:00"}}}, "It must be of the last 48 hours"),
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
        self.set("odoo", others=[])
        self.assertIn("Owner of the forecasts: odoo in Odoo, rp in RP", self.stopped("owner"))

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
    def setUp(self):
        super().setUp()
        self.cut()

    def test_the_way_back_keeps_the_pages_of_forecast_open(self):
        self.set("rp", number=812)
        text = self.go("back")
        self.assertEqual(self.changes(), BACK)
        self.assert_odoo_owns()
        self.assertEqual(self.world()["odoo"]["number"], 812)
        self.assertIn("Make a new Dry-run in Odoo before the next Apply", text)
        self.assertNotIn("restore", " ".join(self.log()))

    def test_it_waits_for_the_last_changes(self):
        self.set("rp", waiting=[3, 2, 0], runs=[1, 0])
        self.go("back")
        self.assert_odoo_owns()
        self.assertEqual(self.log().index("owner demand odoo") > self.log().index("tool comparison"), True)

    def test_a_refused_row_keeps_the_demand_in_rp(self):
        self.set("rp", refused=1)
        text = self.go("back", code=1)
        self.assertIn("Odoo refused 1 rows of RP. Correct them first: sudo bash rp-service.sh tool sql demand", text)
        self.assertEqual(self.world()["rp"]["owner"], "rp")
        self.assertIn("The way back did not take place. RP is still the owner", text)
        self.assertFalse((self.rp / "refresh-timer-off").exists())

    def test_a_change_at_the_last_moment_is_sent_and_then_it_closes(self):
        self.set("rp", waiting=[0, 0, 0, 2, 0])
        self.set(fail={"owner demand odoo": [1]})
        self.go("back")
        self.assertEqual(self.log().count("owner demand odoo"), 2)
        self.assert_odoo_owns()

    def test_a_close_that_rp_always_refuses_leaves_the_demand_in_rp(self):
        self.set(fail={"owner demand odoo": [1] * 5})
        self.assertIn("The way back did not take place. RP is still the owner", self.go("back", code=1))
        self.assertEqual((self.log().count("owner demand odoo"), self.world()["rp"]["owner"]), (5, "rp"))

    def test_the_forecasts_stay_in_rp_while_rp_owns_the_demand(self):
        (self.tmp / "domain").write_text("forecast")
        self.domain = "forecast"
        self.set("odoo", others=["demand"])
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
        self.set("rp", others={"demand": {"owner": "odoo", "since": "2026-12-15T10:59:00Z"}})
        self.set("odoo", others=[])
        self.assertIn("no load ran after it. First run sudo bash rp-service.sh refresh", self.go("back", code=1))
        self.report["taken"] = "2026-12-15T11:30:00+00:00"
        self.save_reports()
        self.go("back")
        self.assert_odoo_owns()

    def test_the_way_back_without_rp(self):
        self.set("rp", up=False)
        text = self.go("back", "--rp-lost")
        found = self.world()["odoo"]
        self.assertEqual((found["owner"], found["guard"]), ("odoo", False))
        self.assertGreaterEqual(found["number"], 1_000_000)
        self.assertIn("Odoo has the changes of RP up to batch 1", text)


class Service(service.WorkerCase):
    def test_the_owner_of_the_demand_goes_back_with_open_pages(self):
        self.with_worker()
        for row, message in (("0 rp 1 0 0", "RP has 1 demand loads that run, 0 changes that wait for the App and 0 rows that the App refused"),
                             ("0 rp 0 4 1", "RP has 0 demand loads that run, 4 changes that wait for the App and 1 rows that the App refused"),
                             ("0 odoo 0 0 0", "The owner of the demand history in the RP database is odoo, not rp")):
            for more in ((), ("--dry-run",)):
                with self.subTest(row=row, more=more):
                    self.set_state(owner_row=row + "\n")
                    self.assertIn(message, self.refused(1, "owner", "demand", "odoo", *more))
        self.set_state(owner_row="1 rp 0 0 0\n")
        self.assertIn("DRY-RUN: owner would give the demand history back to odoo", self.ok("owner", "demand", "odoo", "--dry-run"))
        self.assertTrue(self.actions("exec")[0]["sql"].endswith("ROLLBACK;\n"))
        self.assertIn("The owner of the demand history in the RP database is odoo now", self.ok("owner", "demand", "odoo"))
        sql = self.actions("exec")[0]["sql"]
        self.assertTrue(sql.endswith("COMMIT;\n"))
        self.assertNotIn("forecast", sql)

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
