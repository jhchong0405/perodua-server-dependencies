import json
import unittest

import test_rp_cut as kit
import test_rp_cut_demand as demand

NAMES = {"forecast": "Forecast", "demand": "Demand History"}
MODULES = {"forecast": "perodua_forecast", "demand": "perodua_demand_load"}
THERE = {"forecast": ["installed", "19.0.1.118.0"], "demand": ["installed", "19.0.1.5.0"]}
GONE = {
    "forecast": (["installed", "19.0.2.0.0"], ["installed", "19.0.10.0.0"], ["uninstalled", None], [None, None]),
    "demand": (["uninstalled", None], ["uninstallable", "19.0.1.5.0"], [None, None]),
}
UNREAD = {
    "forecast": (["installed", None], ["installed", "strange"], ["to upgrade", "19.0.1.118.0"], ["installed"]),
    "demand": (["to install", None], ["to remove", "19.0.1.5.0"], ["installed"]),
}
IMAGE = "irst start the image from before the deletion with its upgrade"


class CodeCase:
    def module(self, found):
        self.set("odoo", modules={**self.world()["odoo"]["modules"], MODULES[self.domain]: found})

    def command(self, *words):
        return " ".join(["sudo bash rp-cut.sh back --domain", self.domain, "--project", kit.PROJECT, *words])

    def refused(self, *words, told=None):
        before, saved = self.world(), self.folder() / "state.json"
        state = saved.read_text()
        text = self.go("back", *words, code=1)
        wanted = told or f"ERROR: This version of Odoo does not have the code of {NAMES[self.domain]} any more"
        self.assertIn(wanted, text)
        self.assertIn(". Nothing was changed. ", text)
        self.assertIn(IMAGE, text)
        self.assertIn(self.command(*[word for word in words if word != "--dry-run"]), text)
        self.assertEqual((self.changes(), self.world(), saved.read_text()), ([], before, state))
        return text

    def refused_each_way(self, told=None):
        for words in ((), ("--dry-run",), ("--rp-lost",), ("--rp-lost", "--dry-run")):
            with self.subTest(words=words):
                self.set("rp", up="--rp-lost" not in words)
                self.refused(*words, told=told)
        self.set("rp", up=True)

    def test_an_odoo_without_the_code_does_not_get_the_domain(self):
        self.module(GONE[self.domain][0])
        self.cut()
        self.assertNotIn("app module", self.log())
        for found in GONE[self.domain]:
            with self.subTest(found=found):
                self.module(found)
                self.refused_each_way()
        self.assert_rp_owns()
        self.module(THERE[self.domain])
        self.go("back", "--dry-run")
        self.go("back")
        self.assert_odoo_owns()

    def test_an_answer_that_cannot_be_read_stops_too(self):
        self.cut()
        told = f"ERROR: It is not known if this version of Odoo still has the code of {NAMES[self.domain]}"
        for found in UNREAD[self.domain]:
            with self.subTest(found=found):
                self.module(found)
                self.refused_each_way(told)
        self.module(THERE[self.domain])
        for words in ((), ("--rp-lost",)):
            with self.subTest(words=words):
                self.set(fail={"app module": [1]})
                self.set("rp", up=not words)
                text = self.go("back", *words, code=1)
                self.assertIn(f"{told}: The App gave no answer to module (exit 1)", text)
                self.assertEqual(self.changes(), [])
        self.go("back", "--rp-lost")
        self.assertEqual(self.world()["odoo"]["owner"], "odoo")

    def test_a_way_back_that_was_started_before_goes_on_only_with_the_code(self):
        self.cut()
        first = self.world()
        for key, words in (("api stop", ()), ("app number", ()), ("app owner", ()), ("app guard_off", ("--rp-lost",))):
            with self.subTest(key=key):
                (self.folder() / "state.json").unlink()
                (self.rp / "refresh-timer-off").unlink(missing_ok=True)
                self.change(json.loads(json.dumps(first)))
                self.set("rp", up=not words)
                self.set(kill={key: "before"})
                self.go("back", *words, code=-9)
                self.module(GONE[self.domain][0])
                self.refused(*words)
                self.refused(*words, "--dry-run")
                self.assertEqual(self.world()["odoo"]["owner"], "rp")
                self.module(THERE[self.domain])
                self.go("back", *words)
                self.assertEqual((self.world()["odoo"]["owner"], self.world()["odoo"]["guard"]), ("odoo", False))


class Forecast(CodeCase, kit.CutCase):
    def test_the_demand_stays_when_the_forecasts_cannot_go_back(self):
        self.cut()
        self.set("odoo", others={"demand": {"owner": "rp", "since": "2026-12-15T10:00:05+00:00"}})
        self.module(GONE["forecast"][0])
        self.assertNotIn("--domain demand", self.refused())
        self.module(THERE["forecast"])
        self.assertIn("First run sudo bash rp-cut.sh back --domain demand --project perodua-rp", self.go("back", code=1))


class Demand(CodeCase, demand.DemandCase):
    pass


if __name__ == "__main__":
    unittest.main()
