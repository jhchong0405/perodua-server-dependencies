import json
import os
import re
import shutil
import signal
import stat
import subprocess
import time
import unittest

import test_rp_service as kit


WOM = "https://wom.example.com/api"
TOKEN = "made-up-word-of-wom-0123456789"
ENDPOINT, WORD = "perodua_integration.endpoint.WOM", "perodua_integration.auth_token.WOM"
ALL = ["changes", "jobs", "timed", "wom_people"]
STUBS = "\n  timed:\n    image: refresh\n  wom_people:\n    image: refresh\n  web:\n"


def with_services(text):
    return text if "\n  timed:\n" in text else text.replace("\n  web:\n", STUBS, 1)


class BackgroundCase(kit.WorkerCase):
    def setUp(self):
        super().setUp()
        files = self.tmp / "files-of-the-days"
        shutil.copytree(kit.WORKER_FILES, files, ignore=lambda _, names: set(names) - set(kit.APP_FILES))
        self.older = self.script
        text = (files / "beside.yml").read_text()
        (files / "beside.yml").write_text(re.sub(r"(?ms)^  (timed|wom_people):\n.*?(?=^  \w+:\n)", "", text))
        self.without = self.make_kit("kit-without", files)
        (files / "beside.yml").write_text(with_services((files / "beside.yml").read_text()))
        self.script = self.make_kit("kit-days", files)
        self.set_state(app_settings={ENDPOINT: WOM, WORD: f" {TOKEN} "})
        self.logs = []

    def run_script(self, *args, **options):
        result = super().run_script(*args, **options)
        self.logs.append(self.log.read_text() if self.log.exists() else "")
        return result

    def with_wom(self):
        self.with_worker()
        self.on(RP_WOM_ENDPOINT=WOM)
        self.deploy("update")
        self.ok("wom-key")

    def running(self):
        return json.loads(self.state.read_text())["running"]

    def settings(self):
        return dict(line.split("=", 1) for line in (self.dir / "rp-service.env").read_text().splitlines())

    def wom_file(self):
        return self.tmp / "volumes" / "perodua-rp_wom" / "_data" / "key"

    def pair(self):
        return [(self.dir / name).read_bytes() for name in ("rp-service.env", "compose.env")]


class Background(BackgroundCase):
    def test_on_starts_only_the_named_containers_and_the_choice_stays(self):
        self.with_worker()
        output = self.ok("background", "on", "changes", "jobs", "timed")
        self.assertIn("These containers are on now: changes jobs timed. The choice stays after an update.", output)
        up, = self.actions("up")
        self.assertEqual(up["action"], ["up", "--detach", "--no-build", "--no-deps", "changes", "jobs", "timed"])
        self.assertEqual(up["profiles"], ["worker", "changes", "jobs", "timed"])
        self.assertEqual([args for args in self.docker() if args[0] in ("stop", "rm", "start")], [])
        self.assertEqual({name: self.settings().get(name) for name in ("RP_CHANGES", "RP_JOBS", "RP_TIMED", "RP_WOM_PEOPLE")},
                         {"RP_CHANGES": "on", "RP_JOBS": "on", "RP_TIMED": "on", "RP_WOM_PEOPLE": None})
        values = self.values()
        self.assertEqual({name: values.get(name) for name in ("RP_JOBS", "RP_JOBS_MEMORY", "RP_TIMED_MEMORY", "RP_CHANGES_MEMORY", "RP_PEOPLE_MEMORY")},
                         {"RP_JOBS": "on", "RP_JOBS_MEMORY": "384m", "RP_TIMED_MEMORY": "384m", "RP_CHANGES_MEMORY": "384m", "RP_PEOPLE_MEMORY": None})
        good = self.dir / ".last-good"
        self.assertEqual([(good / name).read_bytes() for name in ("rp-service.env", "compose.env")], self.pair())
        status = self.ok("status")
        self.assertIn("Jobs:     on, running since 2026-12-27T05:00:00Z\nTimed:    on, running since 2026-12-27T05:00:00Z\nPeople:   off\n", status)
        self.assertIn("refresh 3g, worker 1g, changes 384m, jobs 384m, timed 384m\n", status)
        self.assertIn("These containers are on already: jobs timed. Nothing was changed.", self.ok("background", "on", "jobs", "timed"))
        self.assertEqual(self.actions("up"), [])
        self.ok("update", "--release", self.release)
        self.assertEqual(self.actions("up")[0]["profiles"], ["worker", "changes", "jobs", "timed"])

    def test_off_stops_only_the_named_containers(self):
        self.with_worker()
        self.ok("background", "on", "changes", "jobs", "timed")
        self.assertIn("These containers are off now: jobs timed.", self.ok("background", "off", "jobs", "timed", "wom_people"))
        self.assertEqual([args for args in self.docker() if args[0] in ("stop", "rm")],
                         [["stop", "-t", "30", "jobs1", "timed1"], ["rm", "--force", "jobs1", "timed1"]])
        self.assertEqual(self.actions("up"), [])
        self.assertEqual(self.running(), ["db1", "api1", "web1", "worker1", "changes1"])
        self.assertEqual({name for name in self.values() if "JOBS" in name or "TIMED" in name}, set())
        self.assertNotIn("RP_JOBS", self.settings())
        self.assertIn("are off already", self.ok("background", "off", "jobs"))

    def test_a_dry_run_changes_nothing(self):
        self.with_worker()
        before = self.files()
        self.assertIn("DRY-RUN: background would switch these containers on: jobs timed. Nothing was changed.", self.ok("background", "on", "jobs", "timed", "--dry-run"))
        self.assertEqual(self.files(), before)
        self.assert_no_change()

    def test_a_container_that_does_not_stay_up_goes_away_again(self):
        self.with_worker()
        before = self.pair()
        self.set_state(other_status={"timed": "restarting"})
        message = self.refused(1, "background", "on", "jobs", "timed")
        self.assertIn("These containers do not start (log above): jobs timed. They do not run, and the others did not change", message)
        self.assertEqual((self.pair(), self.running()), (before, ["db1", "api1", "web1", "worker1"]))
        self.assertEqual([path.name for path in self.dir.iterdir() if path.name == ".stage"], [])

    def test_a_container_that_is_away_starts_though_its_setting_says_on(self):
        self.with_worker()
        self.ok("background", "on", "changes", "jobs", "timed")
        self.set_state(running=[name for name in self.running() if name != "jobs1"])
        self.assertIn("DRY-RUN: background would switch these containers on: jobs.", self.ok("background", "on", "changes", "jobs", "timed", "--dry-run"))
        self.assertIn("These containers are on now: jobs.", self.ok("background", "on", "changes", "jobs", "timed"))
        self.assertIn("jobs1", self.running())
        before = self.pair()
        self.set_state(other_status={"timed": "exited"})
        self.assertIn("These containers do not start (log above): timed.", self.refused(1, "background", "on", "changes", "jobs", "timed"))
        self.assertEqual(self.pair(), before)

    def test_a_signal_during_the_start_brings_the_settings_back(self):
        self.with_worker()
        before = self.pair()
        self.log.unlink(missing_ok=True)
        command = ["bash", str(self.script), "background", "on", "jobs", "timed", "--dir", str(self.dir), "--unit-dir", str(self.units)]
        running = subprocess.Popen(command, env=dict(self.env, PERODUA_RP_STEADY="40"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        for _ in range(300):
            if self.actions("up"):
                break
            time.sleep(0.1)
        time.sleep(1)
        self.assertEqual((self.settings()["RP_JOBS"], "jobs1" in self.running()), ("on", True))
        os.killpg(running.pid, signal.SIGTERM)
        self.assertEqual(running.wait(30), 128 + signal.SIGTERM)
        self.assertEqual((self.pair(), self.running()), (before, ["db1", "api1", "web1", "worker1"]))
        self.assertIn("These containers are on now: jobs timed.", self.ok("background", "on", "jobs", "timed"))

    def test_the_key_of_wom_is_asked_for_though_all_containers_run(self):
        self.with_wom()
        self.ok("background", "on", "jobs", "timed")
        self.wom_file().unlink()
        for more in ((), ("--dry-run",)):
            self.assertIn("the key of WOM is missing", self.refused(1, "background", "on", "jobs", "timed", *more))

    def test_what_each_container_needs(self):
        self.with_worker()
        before = self.pair()
        cases = [
            (("jobs",), dict(free_memory=100), {}, "The server has 0 MB of free memory, and the containers jobs need 384 MB more (RP_JOBS_MEMORY)"),
            (("wom_people",), {}, {}, "RP_WOM_PEOPLE is on, and RP_WOM_ENDPOINT is empty"),
        ]
        state = json.loads(self.state.read_text())
        for names, change, settings, message in cases:
            for more in ((), ("--dry-run",)):
                with self.subTest(message=message, more=more):
                    self.set_state(**{**state, **change})
                    self.assertIn(message, self.refused(1, "background", "on", *names, *more))
                    self.assertEqual((self.pair(), self.actions("up")), (before, []))
        self.set_state(**state)
        self.on(RP_WOM_ENDPOINT=WOM)
        self.deploy("update")
        for names in (("jobs",), ("timed",), ("wom_people",)):
            self.assertIn("the key of WOM is missing. First save the address with these services off, then run: sudo bash rp-service.sh wom-key", self.refused(1, "background", "on", *names))
        self.ok("wom-key")
        self.ok("background", "on", "wom_people")
        self.assertEqual(self.actions("up")[0]["profiles"], ["worker", "people"])
        self.assertIn("wom_people1", self.running())
        self.assertEqual((self.values()["RP_PEOPLE_MEMORY"], self.values()["RP_WOM_ENDPOINT"]), ("256m", WOM))
        self.assertIn("People:   on, running since", self.ok("status"))

    def test_an_older_release_and_a_service_without_a_worker_are_refused(self):
        self.deploy()
        self.assertIn("RP_WORKER is off, and these containers need the worker", self.refused(1, "background", "on", "jobs"))
        self.key()
        self.on()
        self.ok("update", "--config", self.config, "--release", self.release, script=self.without)
        self.assertIn("The release a1a1a1a1a1a1 has no timed", self.refused(1, "background", "on", "timed", script=self.without))
        self.on(RP_TIMED="on")
        self.assertIn("The release a1a1a1a1a1a1 has no timed, and RP_TIMED is on",
                      self.refused(1, "update", "--config", self.config, "--release", self.release, script=self.without))

    def test_an_update_with_all_containers(self):
        self.with_wom()
        self.on(RP_WOM_ENDPOINT=WOM, RP_CHANGES="on", RP_JOBS="on", RP_TIMED="on", RP_TIMED_MEMORY="256m", RP_WOM_PEOPLE="on", RP_RPPC_MODE="off",
                RP_POWER_RANGE="500000-599999", RP_BATCH_RANGE="7-9")
        output = self.deploy("update", "--dry-run")
        self.assertIn("  start timed, the timed jobs of RP, with 256m of memory\n  start wom_people, the users of RP for WOM, with 256m of memory\n"
                      f"  use WOM at {WOM}\n", output)
        self.deploy("update")
        self.assertEqual(self.actions("up")[0]["profiles"], ["worker", "changes", "jobs", "timed", "people"])
        modules = [args[args.index("-m") + 1] for args in self.docker() if args[:2] == ["run", "--rm"] and "-m" in args]
        self.assertEqual(modules, ["rp.forecast.worker", "rp.interfaces.change_worker", "rp.interfaces.runner", "rp.interfaces.timed_worker", "rp.interfaces.wom_people"])
        values = self.values()
        self.assertEqual({name: values.get(name) for name in ("RP_TIMED_MEMORY", "RP_PEOPLE_MEMORY", "RP_WOM_ENDPOINT", "RP_RPPC_MODE", "RP_POWER_RANGE")},
                         {"RP_TIMED_MEMORY": "256m", "RP_PEOPLE_MEMORY": "256m", "RP_WOM_ENDPOINT": WOM, "RP_RPPC_MODE": "off", "RP_POWER_RANGE": None})
        self.assertIn("Numbers:  POWER 500000-599999, batches 7-9\n", self.ok("status"))
        self.on(RP_WORKER="off")
        self.assertIn("RP_WORKER is off, and these settings need the worker. Use RP_WORKER=on, or put these lines too into the file of --config: "
                      "RP_CHANGES=off RP_JOBS=off RP_TIMED=off RP_WOM_PEOPLE=off", self.refused(1, "update", "--config", self.config, "--release", self.release))
        self.on(RP_TIMED="off", RP_WOM_PEOPLE="off")
        output = self.deploy_output("update")
        self.assertIn("RP_TIMED=off: this update stops the timed. RP then starts no timed job", output)
        self.assertIn("RP_WOM_PEOPLE=off: this update stops the wom_people. WOM then gets no change of a user from RP", output)

    def test_the_new_settings_are_checked(self):
        self.with_worker()
        for name, value, message in (
            ("RP_WOM_ENDPOINT", "http://wom.example.com/api", "it must be the https address of WOM"), ("RP_WOM_ENDPOINT", "https://wom.example.com/api/", "it must be the https address of WOM"),
            ("RP_WOM_ENDPOINT", "https://wom.example.com", "it must be the https address of WOM"), ("RP_RPPC_MODE", "live", "it must be off, mock or empty"),
            ("RP_POWER_RANGE", "5", "it must be two numbers FROM-TO"), ("RP_POWER_RANGE", "9-5", "it must be two numbers FROM-TO"),
            ("RP_BATCH_RANGE", "0-5", "it must be two numbers FROM-TO"), ("RP_TIMED", "yes", "it must be on or off"), ("RP_PEOPLE_MEMORY", "8m", "it must be at least 64m"),
        ):
            with self.subTest(name=name, value=value):
                self.on(**{name: value})
                self.assertIn(message, self.refused(1, "update", "--config", self.config, "--release", self.release))
                self.assert_no_change()

    def test_the_alarms_name_a_container_that_does_not_run(self):
        self.with_wom()
        self.ok("background", "on", *ALL)
        self.set_state(other_status={"timed": "exited", "wom_people": "exited"})
        self.ok("alarms")
        found = json.loads((self.dir / "reports" / "alarms.json").read_text())
        self.assertEqual({item["code"] for item in found["open"]}, {"TIMED", "WOM_PEOPLE"})
        self.set_state(other_status={})
        self.ok("alarms")
        self.assertEqual(json.loads((self.dir / "reports" / "alarms.json").read_text())["open"], [])

    def test_usage(self):
        self.with_worker()
        for args in ((), ("on",), ("jobs",), ("on", "worker"), ("on", "people"), ("up", "jobs"), ("on", "jobs", "--last")):
            with self.subTest(args=args):
                self.refused(2, "background", *args)
        self.refused(2, "wom-key", "FILE")


class Wom(BackgroundCase):
    def test_the_key_comes_from_the_app_and_nobody_sees_it(self):
        self.with_worker()
        self.on(RP_WOM_ENDPOINT=WOM)
        self.deploy("update")
        self.assertIn(f"DRY-RUN: wom-key would take the key of {WOM} from the App, and save it in the volume perodua-rp_wom. Nothing was changed.", self.ok("wom-key", "--dry-run"))
        self.assertFalse(self.wom_file().exists())
        self.assertIn(f"The key of WOM ({WOM}) is saved. Only the user 10001 of the containers can read it.", self.ok("wom-key"))
        found = self.wom_file().stat()
        self.assertEqual((self.wom_file().read_text(), stat.S_IMODE(found.st_mode), found.st_uid, found.st_gid), (TOKEN + "\n", 0o400, 10001, 10001))
        asked = [args for args in self.docker() if args[-1] == "wom-token"]
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][asked[0].index("--log-driver") + 1], "none")
        self.assertIn("perodua-rp_source", asked[0])
        self.assertIn("WOM key:  there\n", self.ok("status"))
        self.ok("background", "on", "jobs", "timed")
        for text in self.outputs + self.logs:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(kit.PASSWORD, text)
        for name, data in self.files().items():
            self.assertNotIn(TOKEN.encode(), data, name)

    def test_another_wom_no_key_and_no_answer_keep_the_present_key(self):
        self.with_wom()
        cases = [
            (dict(app_settings={ENDPOINT: "https://other.example.com/api", WORD: TOKEN}), f"RP_WOM_ENDPOINT={WOM} is not the WOM of the App: the App uses https://other.example.com/api"),
            (dict(app_settings={WORD: TOKEN}), "The App has no address of WOM"),
            (dict(app_settings={ENDPOINT: WOM}), "The App has no key of WOM"),
            (dict(app_settings={ENDPOINT: WOM, WORD: "a word with spaces"}), "The key of WOM is not one line of 12 or more letters"),
            (dict(odoo_owners=None), "The database of the App does not give its settings of WOM"),
        ]
        state = json.loads(self.state.read_text())
        for change, message in cases:
            with self.subTest(message=message):
                self.set_state(**{**state, **change})
                self.assertIn(message, self.refused(1, "wom-key"))
                self.assertEqual((self.wom_file().read_text(), [path.name for path in self.wom_file().parent.iterdir()]), (TOKEN + "\n", ["key"]))

    def test_the_key_needs_the_worker_and_the_address(self):
        self.deploy()
        self.assertIn("RP_WORKER is off, and only its services send to WOM", self.refused(1, "wom-key"))
        self.key()
        self.on()
        self.deploy("update")
        self.assertIn("RP_WOM_ENDPOINT is empty. Put RP_WOM_ENDPOINT=https://stgisswom.perodua.com.my/api into a file", self.refused(1, "wom-key"))
        self.assertFalse(self.wom_file().exists())


if __name__ == "__main__":
    unittest.main()
