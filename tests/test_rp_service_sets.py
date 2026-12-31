import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import test_rp_service as kit


LOAD = [*kit.RUN, "refresh", "--source", "odoo", "--scope", "demo", "--company", "1", "--report"]
RUNS_OF_THE_APP = "it has the forecast runs of the App, and the check of a refresh stops without it"
NEEDS_PLANNING = f"forecast needs the page set planning: {RUNS_OF_THE_APP}. Take planning out of the setting."
NO_SET = "This release has no page set other. Its page sets are: lookups partners parts calendars campaigns sales purchase planning generation jobs prices"
NOT_KNOWN = "and this kit does not know the page sets that it needs. Use an empty RP_REFRESH_WITHOUT."
KEEPS = "The refresh did not start, and the running data stays."


class Names(unittest.TestCase):
    def setUp(self):
        self.checks = kit.load_checks()
        carry = types.ModuleType("tools.odoo_exit.carry")
        exec(kit.FAKE_CARRY, vars(carry))
        package = types.ModuleType("tools.odoo_exit")
        package.carry = carry
        modules = mock.patch.dict(sys.modules, {"tools": types.ModuleType("tools"), "tools.odoo_exit": package, "tools.odoo_exit.carry": carry})
        modules.start()
        self.addCleanup(modules.stop)

    def refused(self, *arguments):
        with self.assertRaises(ValueError) as caught:
            self.checks.main(["left-out", *arguments])
        return str(caught.exception)

    def test_a_set_takes_the_sets_that_need_it_with_it(self):
        for given, owned, wanted in (
            ("stock export", "", "stock export"), ("stock stock", "", "stock"), ("system", "forecast demand", "system"),
            ("import", "forecast demand seasons ", "import, and so also special"), ("jobs", "forecast", "jobs, and so also pallets stock import special claims finance iss"),
            ("planning", "seasons", "planning, and so also special"),
        ):
            with self.subTest(given=given):
                self.assertEqual(self.checks.main(["left-out", given, owned]), wanted)

    def test_a_name_that_the_release_does_not_have(self):
        self.assertTrue(self.refused("stock other", "").startswith(NO_SET))
        self.assertTrue(self.refused("stock other", "").endswith(" users portals audit."))

    def test_a_set_that_a_domain_of_rp_needs(self):
        for given, owned, wanted in (
            ("stock planning", "forecast", f"RP owns forecast, and {NEEDS_PLANNING}"),
            ("stock planning", "forecast?", f"There is no answer who owns forecast, and {NEEDS_PLANNING}"),
            ("lookups", "forecast", f"RP owns forecast, and forecast needs the page set planning: {RUNS_OF_THE_APP}. Take lookups out of the setting."),
            ("lookups stock parts", "forecast", f"RP owns forecast, and forecast needs the page set planning: {RUNS_OF_THE_APP}. Take lookups parts out of the setting."),
            ("parts", "demand", "RP owns demand, and demand needs the page set parts: the page Transfer Demand History shows its part supersessions. Take parts out of the setting."),
            ("stock", "goodsin", "RP owns goodsin, and this kit does not know the page sets that it needs. Use an empty RP_REFRESH_WITHOUT."),
            ("parts", "masters+", f"RP has the pages of masters, {NOT_KNOWN}"),
        ):
            with self.subTest(given=given, owned=owned):
                self.assertEqual(self.refused(given, owned), wanted)

    def test_what_the_status_says(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        folder = Path(place.name)
        said = lambda given: self.checks.main(["left-out-text", folder, given])
        self.assertEqual((said(""), said("stock")), (None, "stock"))

        def report(name, state, **states):
            domains = {key: {"state": states.get(key, "loaded")} for key in ("jobs", "import", "stock", "special")}
            (folder / name).write_text(json.dumps({"state": state, "documents": {"domains": domains}}))

        report("last.good.json", "swapped")
        self.assertEqual(said("import stock"), "import stock, from the next refresh on. The running data has all page sets.")
        report("last.json", "swapped", **{"import": "off", "special": "skipped"})
        self.assertEqual((said("import"), said("import system")), ("import", "import system"))
        self.assertEqual(said("stock"), "stock, from the next refresh on. The running data is without import.")
        self.assertEqual(said(""), "nothing, from the next refresh on. The running data is without import.")
        report("last.json", "failed", stock="off")
        self.assertIsNone(said(""))


class PageSets(kit.ServiceCase):
    def leave_out(self, names, command="update", *more):
        self.config.write_text(f"RP_APP_DIR={self.app}\nRP_SOURCE_DATABASE=demo\nRP_REFRESH_WITHOUT={names}\n")
        return command, "--config", self.config, "--release", self.release, *more

    def loads(self):
        return [call["action"] for call in self.actions("run") if call["action"][:5] == LOAD[:5]]

    def said(self):
        return [line.removeprefix("Left out: ") for line in self.ok("status").splitlines() if line.startswith("Left out: ")]

    def test_each_refresh_leaves_out_the_named_sets(self):
        self.deploy()
        self.ok("refresh")
        self.assertEqual((self.loads(), self.said()), ([[*LOAD, "/reports/last.json"]], []))
        saved, values = (self.dir / "rp-service.env").read_text(), self.values()
        self.assertIn("  leave out of each refresh: stock import, and so also special\n", self.ok(*self.leave_out("stock import", "update", "--dry-run")))
        self.assertEqual((self.dir / "rp-service.env").read_text(), saved)
        first = "stock import, from the next refresh on. The running data has all page sets."
        self.assertIn(f"\nLeft out: {first}\n", self.ok(*self.leave_out("stock import")))
        self.assertEqual(self.actions("run"), [])
        self.assertEqual(((self.dir / "rp-service.env").read_text(), self.values()), (saved + "RP_REFRESH_WITHOUT=stock import\n", values))
        self.assertEqual(self.said(), [first])
        names = ["--without", "stock", "--without", "import"]
        self.assertIn("This refresh leaves out: stock import, and so also special\n", self.ok("refresh", "--dry-run"))
        self.assertEqual(self.loads(), [[*LOAD, "/reports/check.json", "--dry-run", *names]])
        self.assertIn("This refresh leaves out: stock import, and so also special\n", self.ok("refresh"))
        self.assertEqual((self.loads(), self.said()), ([[*LOAD, "/reports/last.json", *names]], ["stock import"]))
        self.good_ended(24)
        self.ok("refresh", "--timer", "--no-calculate")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json", "--no-calculate", *names]])
        self.assertNotIn("leaves out", self.ok("refresh", "--all"))
        self.assertEqual((self.loads(), self.said()), ([[*LOAD, "/reports/last.json"]], [first]))
        self.ok("refresh")
        self.assertIn("\nLeft out: nothing, from the next refresh on. The running data is without stock import.\n", self.ok(*self.leave_out("")))
        self.assertEqual((self.dir / "rp-service.env").read_text(), saved)
        self.ok("refresh")
        self.assertEqual((self.loads(), self.said()), ([[*LOAD, "/reports/last.json"]], []))

    def test_a_wrong_name_stops_before_anything_changes(self):
        self.assertIn(NO_SET, self.refused(1, *self.leave_out("stock other", "install")))
        self.assertEqual((self.actions("up"), (self.dir / "rp-service.env").exists()), ([], False))
        self.ok(*self.leave_out("", "install"))
        before = self.files()
        for more in ((), ("--dry-run",)):
            with self.subTest(more=more):
                message = self.refused(1, *self.leave_out("stock other", "update", *more))
                self.assertIn(f"ERROR: RP_REFRESH_WITHOUT=stock other cannot be used. {NO_SET}", message)
                self.assertIn("Nothing was changed" if more else "The running service did not change", message)
                self.assertEqual((self.files(), self.actions("up")), (before, []))
        for names in ("Stock", "stock  export", "stock,export", '"stock"', " stock"):
            with self.subTest(names=names):
                self.assertIn("it must be the names of page sets with one space between them", self.refused(1, *self.leave_out(names)))
                self.assert_no_change()
        pins = self.newer()
        self.assertIn("  leave out of each refresh: other (these names are checked after the pull)\n", self.ok(*self.leave_out("other", "update", "--dry-run")))
        self.assert_no_change()
        self.assertIn(NO_SET, self.refused(1, *self.leave_out("other")))
        self.assertEqual({name: data for name, data in self.files().items() if not name.endswith("/images")},
                         {name: data for name, data in before.items() if not name.endswith("/images")})
        self.assertIn(pins["RP_REFRESH_IMAGE"], (self.dir / "images").read_text())

    def test_an_image_that_does_not_say_its_sets(self):
        self.ok(*self.leave_out("stock", "install"))
        before = self.files()
        (self.tmp / "modules" / "tools" / "odoo_exit" / "carry.py").unlink()
        text = f"RP_REFRESH_WITHOUT is set, and the image {kit.PINS['RP_REFRESH_IMAGE']} does not say its page sets (ImportError: "
        self.assertIn(text, self.refused(1, *self.leave_out("stock")))
        self.assertEqual((self.files(), self.actions("up")), (before, []))
        self.assertIn(text, self.refused(1, "refresh"))
        self.assertEqual((self.loads(), self.last_refresh()["RESULT"]), ([], "failed"))
        self.ok("refresh", "--all")
        self.ok(*self.leave_out(""))
        self.ok("refresh")

    def test_an_update_refuses_a_set_that_a_domain_of_rp_needs(self):
        self.deploy()
        before = self.files()
        for state, names, wanted in (
            (dict(rp_owners="forecast rp\nseasons odoo\n"), "stock planning", f"RP owns forecast, and {NEEDS_PLANNING}"),
            (dict(rp_owners="demand rp\nforecast rp\n"), "parts", "RP owns demand, and demand needs the page set parts: "),
            (dict(rp_owners="goodsin rp\n"), "stock", "RP owns goodsin, and this kit does not know the page sets that it needs."),
            (dict(rp_owners="masters pages\n"), "parts", f"RP has the pages of masters, {NOT_KNOWN}"),
            (dict(rp_owners=None), "planning", f"There is no answer who owns forecast, and {NEEDS_PLANNING}"),
            (dict(rp_owners="", running=[]), "planning", f"There is no answer who owns forecast, and {NEEDS_PLANNING}"),
        ):
            for more in ((), ("--dry-run",)):
                with self.subTest(state=state, more=more):
                    self.set_state(**state)
                    self.assertIn(wanted, self.refused(1, *self.leave_out(names, "update", *more)))
                    self.assertEqual((self.files(), self.actions("up")), (before, []))
        self.ok(*self.leave_out("stock"))
        self.set_state(rp_owners="forecast odoo\n")
        self.ok(*self.leave_out("planning"))

    def test_a_refresh_asks_both_sides_before_it_leaves_out_a_set(self):
        self.ok(*self.leave_out("stock planning", "install"))
        self.ok("refresh")
        good = self.last_refresh()["GOOD"]
        for state in (dict(odoo_owners=[["forecast", "rp"]]), dict(odoo_owners=[["forecast", "odoo"]], rp_owners="forecast rp\n")):
            with self.subTest(state=state):
                self.set_state(**{"rp_owners": "", **state})
                before = self.last_refresh()
                text = f"RP_REFRESH_WITHOUT=stock planning cannot be used. RP owns forecast, and {NEEDS_PLANNING} {KEEPS}"
                self.assertIn(text, self.refused(1, "refresh", "--dry-run"))
                self.assertEqual((self.loads(), self.last_refresh()), ([], before))
                self.assertIn(text, self.refused(1, "refresh"))
                self.assertEqual(self.loads(), [])
                found = self.last_refresh()
                self.assertEqual((found["RESULT"], found["EXIT"], found["GOOD"]), ("failed", "1", good))
                self.ok("refresh", "--all")
                self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json"]])
                good = self.last_refresh()["GOOD"]
        self.set_state(odoo_owners=[["forecast", "rp"]], rp_owners="forecast rp\n")
        self.ok(*self.leave_out("stock"))
        self.ok("refresh")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json", "--without", "stock"]])
        self.assertEqual([call["action"][:8] for call in self.actions("run")][0], kit.OWNERS_RUN)

    def test_a_refresh_refuses_a_set_when_rp_has_the_pages_of_a_domain(self):
        self.ok(*self.leave_out("parts", "install"))
        text = f"RP_REFRESH_WITHOUT=parts cannot be used. RP has the pages of masters, {NOT_KNOWN} {KEEPS}"
        for state in (dict(odoo_owners=[["masters", "pages"]]), dict(odoo_owners=[["masters", "odoo"]], rp_owners="masters pages\n")):
            with self.subTest(state=state):
                self.set_state(**{"rp_owners": "", **state})
                self.assertIn(text, self.refused(1, "refresh", "--dry-run"))
                self.assertIn(text, self.refused(1, "refresh"))
                self.assertEqual((self.loads(), self.last_refresh()["RESULT"]), ([], "failed"))
        self.ok("refresh", "--all")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json"]])
        self.set_state(odoo_owners=[["masters", "odoo"]], rp_owners="masters odoo\n")
        self.ok("refresh")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json", "--without", "parts"]])

    def test_a_refresh_leaves_out_nothing_without_an_answer_of_both_sides(self):
        self.ok(*self.leave_out("purchase", "install"))
        for state, side, cause in (
            (dict(odoo_owners=None, rp_owners="purchase odoo\n"), "Odoo", "The database of the App does not say who owns each domain: "),
            (dict(odoo_owners=[["purchase", "odoo"]], rp_owners=None), "RP", ""),
        ):
            with self.subTest(side=side):
                self.set_state(**state)
                text = f"RP_REFRESH_WITHOUT=purchase cannot be used now: there is no answer from {side} who owns each domain, and a domain of RP can need these page sets."
                for more in (("--dry-run",), ("--timer",), ()):
                    message = self.refused(1, "refresh", *more)
                    self.assertIn(text, message)
                    self.assertIn(cause, message)
                    self.assertIn(f"or load all page sets: sudo bash rp-service.sh refresh --all. {KEEPS}", message)
                    self.assertEqual(self.loads(), [])
                self.assertEqual(self.last_refresh()["RESULT"], "failed")
        self.set_state(odoo_owners=[["purchase", "odoo"]], rp_owners="purchase odoo\n")
        self.ok("refresh", "--timer")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json", "--without", "purchase"]])
        self.set_state(odoo_owners=None)
        self.ok("refresh", "--all")
        self.assertEqual(self.loads(), [[*LOAD, "/reports/last.json"]])

    def test_a_release_that_does_not_start_gives_the_earlier_setting_back(self):
        self.ok(*self.leave_out("stock", "install"))
        self.set_state(up=[1])
        self.assertIn("The last good release runs again.", self.refused(1, *self.leave_out("export")))
        self.assertEqual(self.said(), ["stock"])
        self.ok("refresh")
        self.assertEqual(self.loads()[0][-2:], ["--without", "stock"])

    def test_a_refresh_that_comes_near_the_limit_is_named(self):
        self.deploy()
        self.ok("refresh")
        self.assertRegex(self.last_refresh()["USED"], r"^\d+$")
        file = self.dir / "last-refresh"
        text = file.read_text()
        warning = ("WARNING: The last refresh used 46 of the 60 minutes of RP_REFRESH_LIMIT. A refresh that needs more is stopped, and the pages keep"
                   " their old data. Put a higher RP_REFRESH_LIMIT (up to 600) into a file and run sudo bash rp-service.sh update --config FILE\n")
        for used, limit, named in ((2700, 60, False), (2701, 60, True), (2701, 150, False)):
            with self.subTest(used=used, limit=limit):
                file.write_text("".join(line for line in text.splitlines(True) if not line.startswith("USED=")) + f"USED={used}\n")
                self.change_setting(f"RP_REFRESH_LIMIT={limit}")
                self.ok("status")
                self.assertEqual(warning in self.outputs[-1], named)
        self.change_setting("RP_REFRESH_LIMIT=30")
        self.env["PERODUA_RP_MINUTE"] = "1"
        self.set_state(slow_load=23)
        before = self.last_refresh()
        self.ok("refresh", "--dry-run")
        self.assertRegex(self.outputs[-1], r"WARNING: This refresh used (2[3-9]|30) of the 30 minutes of RP_REFRESH_LIMIT\.")
        self.assertEqual(self.last_refresh(), before)
        self.ok("refresh")
        self.assertRegex(self.outputs[-1], r"WARNING: This refresh used (2[3-9]|30) of the 30 minutes of RP_REFRESH_LIMIT\.")
        self.ok("status")
        self.assertIn(f"WARNING: The last refresh used {self.last_refresh()['USED']} of the 30 minutes", self.outputs[-1])

    def test_all_belongs_only_to_a_refresh(self):
        self.deploy()
        for command in ("update", "backup", "status", "timer"):
            with self.subTest(command=command):
                self.assertIn(f"--all does not belong to {command}", self.refused(2, command, "--all"))


if __name__ == "__main__":
    unittest.main()
