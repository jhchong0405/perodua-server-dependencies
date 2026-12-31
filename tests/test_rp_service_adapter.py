from datetime import datetime, timezone
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import shutil
import stat
import threading
import unittest

import test_rp_service as kit


HOST = "perodua-oracle-adapter2"
ADDRESS = f"http://{HOST}:8793"
OWN = "made-up-own-line-of-rp-0123456789abcdef"
NEXT = "made-up-next-line-of-rp-0123456789abcde"
ODOO = "made-up-line-of-odoo-0123456789abcdefgh"
KINDS = {"hq": "rp_pos_demand_", "rppc": "rp_pos_demand_centre_"}
NAMES = [prefix + channel for prefix in KINDS.values() for channel in ("norm", "stkmon", "camp")]
DIGESTS = {name: f"{number:x}" * 64 for number, name in enumerate(NAMES, 1)}
OTHER = {**DIGESTS, "rp_pos_demand_camp": "a" * 64}
NEW_HOST = "perodua-oracle-adapter3"
HELD = ".key.held"


def approval(digests):
    return ",".join(f"{name}:{digest}" for name, digest in digests.items())


QUERIES = approval(DIGESTS)
GOOD = "The adapter 0.141.0 knows the key of RP and has the 6 approved queries. RP may write to: nothing."
OPENS = " Oracle opens: the database is ENTPP2."
LOCKED = "Do not ask again, and do not start the adapter again: after three refused logins the account is locked"
REFUSED_LOGIN = (503, {"status": "login_refused", "oracleCode": "ORA-01017", "refusedAt": "2026-12-30T09:00:00Z"})


class Oracle(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        caller = self.server.callers.get(self.headers["Authorization"].removeprefix("Bearer "), "unknown")
        code, found = 401, {"error": {"code": "unauthorized"}}
        if caller != "unknown" and self.path == "/v1/health":
            code, found = self.server.health
        elif caller != "unknown":
            writes = {"targets": self.server.targets, **({"caller": caller} if caller else {})}
            code, found = 200, {"contract": self.server.contract, "adapter": "0.141.0", "writes": writes,
                                "datasets": [{"name": name, "sqlSha256": digest} for name, digest in self.server.digests.items()]}
        text = json.dumps(found).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def log_message(self, *arguments):
        pass


class AdapterCase(kit.WorkerCase):
    def setUp(self):
        self.pins = QUERIES
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Oracle)
        self.server.asked, self.server.callers, self.server.targets = [], {OWN: "rp", ODOO: None}, []
        self.server.contract, self.server.digests = "oracle-direct/1", {"rp_parts": "f" * 64, **DIGESTS}
        self.server.health = (200, {"status": "ok", "database": "ENTPP2"})
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.place_of_adapter = self.tmp / "adapter2"
        self.place_of_adapter.mkdir()
        self.own = self.place_of_adapter / "rp_api.key"
        self.own.write_text(OWN)
        (self.place_of_adapter / "serve_api.key").write_text(ODOO + "\n")
        self.set_state(adapter_address=f"http://127.0.0.1:{self.server.server_port}", adapters={HOST: self.adapter()})
        self.logs = []

    def adapter(self, **changes):
        inside = "/run/rp-adapter"
        return {"status": "running", "networks": ["app_default"],
                "env": [f"ISS_SERVE_API_KEY_FILE={inside}/serve_api.key", f"ISS_SERVE_RP_API_KEY_FILE={inside}/rp_api.key", f"ISS_SERVE_HOST={HOST}"],
                "mounts": [f"{inside}/{name}|{self.place_of_adapter}/{name}" for name in ("serve_api.key", "rp_api.key")], **changes}

    def write_release(self, **changes):
        super().write_release(**{**({"RP_ORACLE_QUERIES": self.pins} if self.pins else {}), **changes})

    def run_script(self, *args, **options):
        result = super().run_script(*args, **options)
        self.logs.append(self.log.read_text() if self.log.exists() else "")
        return result

    def key_file(self, project=kit.PROJECT):
        return self.tmp / "volumes" / f"{project}_adapter" / "_data" / "key"

    def left(self):
        folder = self.key_file().parent
        return sorted(path.name for path in folder.iterdir()) if folder.exists() else []

    def with_adapter(self, **more):
        self.with_worker()
        self.on(RP_ADAPTER_URL=ADDRESS, **more)
        return self.deploy("update")

    def update(self, *more):
        return "update", "--config", self.config, "--release", self.release, *more

    def adapter_line(self):
        return re.search(r"(?m)^Adapter:  (.*)$", self.ok("status"))[1]


class Release(unittest.TestCase):
    def test_the_release_approves_each_demand_query(self):
        lines = dict(line.split("=", 1) for line in (kit.SOURCE / "release.env").read_text().splitlines())
        found = dict(item.split(":") for item in lines["RP_ORACLE_QUERIES"].split(","))
        self.assertEqual(list(found), NAMES)
        for name, digest in found.items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$", name)


class Adapter(AdapterCase):
    def test_an_update_gives_the_worker_the_own_key_of_rp(self):
        output = self.with_adapter()
        self.assertIn(GOOD + "\n", output)
        self.assertIn("\nThe key of the Oracle adapter is saved. Only the user 10001 of the containers can read it.\n", output)
        file = self.key_file()
        found = file.stat()
        self.assertEqual((file.read_text(), stat.S_IMODE(found.st_mode), found.st_uid, found.st_gid), (OWN + "\n", 0o400, 10001, 10001))
        self.assertEqual(self.left(), ["key"])
        self.assertEqual(self.values()["RP_ADAPTER_URL"], ADDRESS)
        saved = (self.dir / "rp-service.env").read_text().splitlines()
        self.assertEqual(saved[len(kit.SETTINGS):], ["RP_WORKER=on", f"RP_GATEWAY_URL={kit.GATEWAY}", f"RP_ADAPTER_URL={ADDRESS}"])
        create, = (args for args in self.docker() if args[:2] == ["volume", "create"])
        self.assertEqual(create[2:], ["--label", "com.docker.compose.project=perodua-rp", "--label", "com.docker.compose.volume=adapter", "perodua-rp_adapter"])
        proof = next(args for args in self.docker() if "adapter-proof" in args)
        self.assertEqual(proof[proof.index("--network"):], [
            "--network", "app_default", "--volume", "perodua-rp_adapter:/run/rp/adapter:ro", "--entrypoint", "python", kit.PINS["RP_REFRESH_IMAGE"],
            "-", "adapter-proof", ADDRESS, "/run/rp/adapter/.key.new", QUERIES])
        self.assertLess(self.place(["run", "--rm", "--init"]), self.place(["up"]))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")
        self.assertEqual(self.actions("run") + self.actions("up"), [])
        self.server.targets = ["svcpart_mvp", "svcpart_mvp_lines"]
        self.assertIn("RP may write to: svcpart_mvp, svcpart_mvp_lines.", self.adapter_line())
        self.assertEqual(set(self.server.asked), {"/v1/version"})

    def test_no_output_no_command_and_no_file_of_the_service_holds_the_key(self):
        self.with_adapter()
        self.server.callers[NEXT] = "rp"
        self.own.write_text(NEXT)
        for args in (("adapter-key", "--dry-run"), ("adapter-key",), ("status",), ("tool", "adapter"), ("tool", "adapter", "oracle"), ("alarms",),
                     self.update(), ("stop",)):
            self.ok(*args)
        self.server.callers.clear()
        self.refused(1, "tool", "adapter")
        for text in self.outputs + self.logs:
            for key in (OWN, NEXT, ODOO):
                self.assertNotIn(key, text)
        for name, data in self.files().items():
            for key in (OWN, NEXT, ODOO):
                self.assertNotIn(key.encode(), data, name)

    def test_the_worker_of_today_has_no_adapter(self):
        self.with_worker()
        self.ok("update", "--release", self.release)
        self.assertEqual({name for name in self.values() if "ADAPTER" in name or "JOBS" in name or "CHANGES" in name}, set())
        self.assertEqual(self.adapter_line(), "off")
        self.assertEqual((self.left(), self.server.asked), ([], []))
        self.pins = ""
        self.write_release()
        self.ok("update", "--release", self.release)
        self.assertEqual([call["profiles"] for call in self.actions("up")], [["worker"]])

    def test_what_the_adapter_needs_before_anything_changes(self):
        self.with_worker()
        text = (kit.WORKER_FILES / "beside.yml").read_text()
        older = self.tmp / "older-files"
        shutil.copytree(kit.WORKER_FILES, older, ignore=lambda _, names: set(names) - set(kit.APP_FILES))
        (older / "beside.yml").write_text(re.sub(r"(?m)^.*RP_ADAPTER_URL.*\n", "", text))
        link, empty = self.place_of_adapter / "link", self.place_of_adapter / "empty"
        link.symlink_to(self.own)
        empty.write_text("")
        inside = "/run/rp-adapter/rp_api.key"
        cases = [
            (dict(settings=dict(RP_ADAPTER_URL="https://adapter.example:8793")), "it must be the address of the Oracle adapter by the name of its container"),
            (dict(settings=dict(RP_ADAPTER_URL=f"http://{HOST}")), "it must be the address of the Oracle adapter"),
            (dict(settings=dict(RP_ADAPTER_URL="http://192.0.2.1:8793")), "it must be the address of the Oracle adapter"),
            (dict(settings=dict(RP_ADAPTER_URL=f"http://{HOST}:65536")), "it must be the address of the Oracle adapter"),
            (dict(settings=dict(RP_WORKER="off")), "RP_WORKER is off, and these settings need the worker. Use RP_WORKER=on, or put these lines too into the file of --config: RP_ADAPTER_URL="),
            (dict(script=self.make_kit("older", older)), "The release a1a1a1a1a1a1 has no adapter, and RP_ADAPTER_URL is set"),
            (dict(pins=""), "has no RP_ORACLE_QUERIES: nobody approved a query for this release"),
            (dict(pins="rp_pos_demand_norm"), "is not a list of queries with their digests"),
            (dict(pins="," + QUERIES), "is not a list of queries with their digests"),
            (dict(adapters={}), f"RP_ADAPTER_URL={ADDRESS} names no running container of this server"),
            (dict(adapters={HOST: self.adapter(status="exited")}), "names no running container of this server"),
            (dict(adapters={HOST: self.adapter(networks=["app-uat_default", "app_default_2"])}), "is not in the network app_default of the App in"),
            (dict(adapters={HOST: self.adapter(env=["ISS_SERVE_API_KEY_FILE=/run/rp-adapter/serve_api.key", "ISS_SERVE_RP_API_KEY_FILE="])}),
             f"The adapter {HOST} has no own key for RP: its setting ISS_SERVE_RP_API_KEY_FILE is empty"),
            (dict(adapters={HOST: self.adapter(mounts=[])}), f"reads the key of RP at {inside}, and this path is no file of this server"),
            (dict(adapters={HOST: self.adapter(mounts=[f"{inside}|{link}"])}), "this path is no file of this server"),
            (dict(adapters={HOST: self.adapter(mounts=[f"{inside}|{empty}"])}), "this path is no file of this server"),
        ]
        state, before = json.loads(self.state.read_text()), self.files()
        for case, message in cases:
            for more in ((), ("--dry-run",)):
                with self.subTest(message=message, more=more):
                    self.on(**{"RP_ADAPTER_URL": ADDRESS, **case.get("settings", {})})
                    self.pins = case.get("pins", QUERIES)
                    self.write_release()
                    self.set_state(**{**state, **({"adapters": case["adapters"]} if "adapters" in case else {})})
                    self.assertIn(message, self.refused(1, *self.update(*more), script=case.get("script")))
                    self.assertEqual((self.files(), self.left(), self.server.asked), (before, [], []))
                    self.assert_no_change()

    def test_a_dry_run_names_the_way_of_the_key_and_asks_nothing(self):
        self.with_worker()
        before = self.files()
        self.on(RP_ADAPTER_URL=ADDRESS)
        output = self.deploy("update", "--dry-run")
        self.assertIn(f"take the key of RP from {self.own}, prove it at {ADDRESS}, and save it in the volume perodua-rp_adapter\n", output)
        self.assertEqual((self.files(), self.left(), self.server.asked), (before, [], []))
        self.assert_no_change()

    def test_a_key_without_a_good_proof_is_not_saved(self):
        self.with_worker()
        self.on(RP_ADAPTER_URL=ADDRESS)
        before = self.files()
        good = dict(vars(self.server))
        other = {**self.server.digests, "rp_pos_demand_centre_camp": "e" * 64}
        cases = [
            (dict(callers={}), "refuses the key that RP has (HTTP 401)."),
            (dict(callers={OWN: None}), "knows this key as the key of another system, not of RP."),
            (dict(contract="oracle-direct/2"), "answers HTTP 200 oracle-direct/2, in place of HTTP 200 oracle-direct/1."),
            (dict(digests={"rp_parts": "f" * 64}), "has no query rp_pos_demand_norm. RP reads nothing."),
            (dict(digests=other), "The query rp_pos_demand_centre_camp of the adapter at"),
            (dict(digests=other), "is not the approved one: eeeeeeeeeeee in place of 666666666666. RP reads nothing before a release approves it."),
        ]
        for changes, message in cases:
            with self.subTest(message=message):
                vars(self.server).update({name: good[name] for name in ("callers", "contract", "digests")} | changes)
                found = self.refused(1, *self.update())
                self.assertIn(message, found)
                self.assertIn("The key of the Oracle adapter was not saved (above), and the running service did not change.", found)
                self.assertEqual((self.files(), self.left(), self.actions("up")), (before, [], []))
        vars(self.server).update({name: good[name] for name in ("callers", "contract", "digests")})
        self.own.write_text("a key with a space and more than 32 characters")
        self.assertIn("The key of the adapter is not one line of 32 or more characters without a space.", self.refused(1, *self.update()))
        self.own.write_text(OWN)
        self.set_state(no_module="rp.interfaces.oracle.door")
        self.assertIn("has no adapter, and RP_ADAPTER_URL is set: /usr/bin/python: No module named rp.interfaces.oracle.door", self.refused(1, *self.update()))
        self.set_state(no_module=False, adapter_address="http://127.0.0.1:9")
        self.assertRegex(self.refused(1, *self.update()), r"The adapter at http://127\.0\.0\.1:9 does not answer \(\w+\)\.")
        self.assertEqual((self.files(), self.left()), (before, []))
        self.assertNotIn("/v1/health", self.server.asked)

    def test_the_key_can_be_in_a_folder_that_the_adapter_mounts(self):
        folder = ["/run|/nowhere", f"/run/rp-adapter|{self.place_of_adapter}"]
        self.set_state(adapters={HOST: self.adapter(mounts=folder[1:])})
        self.with_adapter()
        self.assertEqual(self.key_file().read_text(), OWN + "\n")

    def test_a_new_key_of_the_adapter_needs_one_command_and_no_restart(self):
        self.with_adapter()
        self.server.callers = {NEXT: "rp", ODOO: None}
        self.own.write_text(NEXT + "\n")
        self.assertRegex(self.adapter_line(), r"^set, and RP cannot use it\. The adapter at http://\S+ refuses the key that RP has \(HTTP 401\)\.$")
        self.assertIn(f"DRY-RUN: adapter-key would take the key of RP from {self.own}, prove it at {ADDRESS}", self.ok("adapter-key", "--dry-run"))
        self.assertEqual(self.key_file().read_text(), OWN + "\n")
        self.assertIn("RP uses it from its next question.", self.ok("adapter-key"))
        self.assertEqual((self.key_file().read_text(), self.actions("up"), self.left()), (NEXT + "\n", [], ["key"]))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")
        self.server.callers.clear()
        self.assertIn("refuses the key", self.refused(1, "adapter-key"))
        self.assertEqual((self.key_file().read_text(), self.left()), (NEXT + "\n", ["key"]))
        self.key_file().unlink()
        self.assertEqual(self.adapter_line(), "set, and RP cannot use it. The key is missing. Run: sudo bash rp-service.sh adapter-key")

    def test_adapter_key_needs_the_address(self):
        self.with_worker()
        for args in (("adapter-key",), ("adapter-key", "--dry-run"), ("tool", "adapter"), ("tool", "demand-source", "hq", "--user", "7", "--database", "ENTPP2")):
            with self.subTest(args=args):
                self.assertIn(f"RP_ADAPTER_URL is empty: RP does not use the Oracle adapter. Put RP_ADAPTER_URL={ADDRESS} into a file", self.refused(1, *args))
        self.assertEqual((self.left(), self.server.asked), ([], []))

    def test_an_update_goes_on_when_an_adapter_that_worked_is_away(self):
        self.with_adapter()
        for state, message in ((dict(adapters={}), f"WARNING: RP_ADAPTER_URL={ADDRESS} names no running container of this server. This update keeps the saved key"),
                               (dict(adapter_address="http://127.0.0.1:9"), "WARNING: RP cannot use the Oracle adapter now, and reads nothing from Oracle until it can: The adapter at http://127.0.0.1:9 does not answer")):
            with self.subTest(message=message):
                before = json.loads(self.state.read_text())
                self.set_state(**state)
                self.ok("update", "--release", self.release)
                self.assertIn(message, self.outputs[-1])
                self.assertEqual((len(self.actions("up")), self.key_file().read_text(), self.values()["RP_ADAPTER_URL"]), (1, OWN + "\n", ADDRESS))
                self.set_state(adapters=before["adapters"], adapter_address=before["adapter_address"])
        self.own.write_text(NEXT)
        self.ok("update", "--release", self.release)
        self.assertIn("refuses the key that RP has (HTTP 401)", self.outputs[-1])
        self.assertIn("The adapter has a new key, and it does not take RP with it (above). The saved key stays", self.outputs[-1])
        self.assertEqual((len(self.actions("up")), self.key_file().read_text(), self.left()), (1, OWN + "\n", ["key"]))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")
        self.own.write_text(OWN)
        self.server.digests = {}
        self.ok("update", "--release", self.release)
        self.assertIn("has no query rp_pos_demand_norm. RP reads nothing. status shows the reason", self.outputs[-1])
        self.assertEqual((len(self.actions("up")), self.left()), (1, [HELD]))

    def test_an_empty_address_takes_the_key_out_again(self):
        self.with_adapter()
        self.on(RP_ADAPTER_URL="")
        before = self.files()
        self.assertIn("RP_ADAPTER_URL is empty: this update takes the key of the Oracle adapter out of RP", self.deploy_output("update", "--dry-run"))
        self.assertEqual((self.files(), self.left()), (before, ["key"]))
        self.assertIn("The key of the Oracle adapter is not in RP any more.\n", self.deploy("update"))
        self.assertEqual((self.left(), self.own.read_text()), ([], OWN))
        self.assertNotIn("RP_ADAPTER_URL", self.values())
        self.assertNotIn("ADAPTER", (self.dir / "rp-service.env").read_text())
        self.assertEqual(self.adapter_line(), "off")
        self.ok("update", "--release", self.release)
        self.assertNotIn("out of RP", self.outputs[-1])

    def test_a_first_start_that_fails_leaves_no_key(self):
        self.with_worker()
        settings = (self.dir / "rp-service.env").read_bytes()
        self.on(RP_ADAPTER_URL=ADDRESS)
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, *self.update()))
        self.assertEqual(((self.dir / "rp-service.env").read_bytes(), self.left(), self.adapter_line()), (settings, [], "off"))

    def test_a_failed_way_out_keeps_the_key(self):
        self.with_adapter()
        self.on(RP_ADAPTER_URL="")
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, *self.update()))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")

    def test_the_service_of_uat_takes_only_the_adapter_of_its_app(self):
        self.with_adapter()
        other = "perodua-oracle-adapter-uat"
        self.second()
        self.deploy()
        self.key("second@example.com:another key")
        self.on(RP_ADAPTER_URL=ADDRESS)
        self.assertIn(f"The container {HOST} of RP_ADAPTER_URL is not in the network app-uat_default of the App in", self.refused(1, *self.update()))
        own = self.place_of_adapter / "uat.key"
        own.write_text(NEXT)
        self.server.callers[NEXT] = "rp"
        self.set_state(adapters={HOST: self.adapter(), other: self.adapter(networks=["app-uat_default"], mounts=[f"/run/rp-adapter/rp_api.key|{own}"])})
        self.on(RP_ADAPTER_URL=f"http://{other}:8793")
        self.deploy("update")
        self.assertEqual((self.key_file().read_text(), self.key_file(kit.SECOND).read_text()), (OWN + "\n", NEXT + "\n"))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")


class RunningService(AdapterCase):
    def new_place(self):
        own = self.place_of_adapter / "new.key"
        own.write_text(NEXT)
        self.server.callers[NEXT] = "rp"
        self.set_state(adapters={HOST: self.adapter(), NEW_HOST: self.adapter(mounts=[f"/run/rp-adapter/rp_api.key|{own}"])})
        self.on(RP_ADAPTER_URL=f"http://{NEW_HOST}:8793")

    def saved(self):
        return self.key_file().read_text(), self.left(), self.values().get("RP_ADAPTER_URL")

    def test_a_release_that_compose_refuses_changes_no_key(self):
        self.with_worker()
        self.on(RP_ADAPTER_URL=ADDRESS)
        self.set_state(config=1)
        self.assertIn("The running service did not change.", self.refused(1, *self.update()))
        self.assertEqual(self.left(), [])
        self.set_state(config=0)
        self.deploy("update")
        self.new_place()
        self.set_state(config=1)
        self.assertIn("The running service did not change.", self.refused(1, *self.update()))
        self.assertEqual(self.saved(), (OWN + "\n", ["key"], ADDRESS))

    def test_the_last_good_release_gets_the_key_of_its_own_adapter_back(self):
        self.with_adapter()
        self.new_place()
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, *self.update()))
        self.assertEqual(self.saved(), (OWN + "\n", ["key"], ADDRESS))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")
        self.deploy("update")
        self.assertEqual(self.saved(), (NEXT + "\n", ["key"], f"http://{NEW_HOST}:8793"))

    def test_a_new_key_of_the_same_adapter_stays_when_a_release_does_not_start(self):
        self.with_adapter()
        self.server.callers = {NEXT: "rp"}
        self.own.write_text(NEXT)
        (self.key_file().parent / ".key.old").write_text("left by an update that was stopped\n")
        self.newer()
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, "update", "--release", self.release))
        self.assertEqual(self.saved(), (NEXT + "\n", ["key"], ADDRESS))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")

    def test_a_release_with_other_queries_holds_the_key_until_the_adapter_has_them(self):
        self.with_adapter()
        self.pins = approval(OTHER)
        self.newer()
        for turn in range(2):
            self.ok("update", "--release", self.release)
            self.assertIn("The query rp_pos_demand_camp of the adapter at", self.outputs[-1])
            self.assertIn("is not the approved one: 333333333333 in place of aaaaaaaaaaaa. RP reads nothing before a release approves it.", self.outputs[-1])
            self.assertEqual((len(self.actions("up")), self.left()), (1, [HELD]), turn)
        self.assertIn("set, and RP cannot use it. The query rp_pos_demand_camp", self.adapter_line())
        for args in (("tool", "adapter", "oracle"), ("tool", "demand-source", "hq", "--user", "7", "--database", "ENTPP2"), ("adapter-key",)):
            self.assertIn("is not the approved one", self.refused(1, *args))
        self.assertRegex(self.ok("alarms"), r"^ALARM kit ADAPTER: The query rp_pos_demand_camp .* is not the approved one")
        self.assertEqual(self.left(), [HELD])
        self.server.digests = OTHER
        self.assertIn("set, answers again, and RP does not use it yet. ", self.adapter_line())
        self.assertEqual(self.ok("alarms"), "CLEAR kit ADAPTER\n")
        self.assertEqual((self.saved(), self.actions("up")), ((OWN + "\n", ["key"], ADDRESS), []))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")
        self.assertNotIn("/v1/health", self.server.asked)

    def test_a_release_with_other_queries_that_does_not_start_leaves_the_key(self):
        self.with_adapter()
        self.pins = approval(OTHER)
        self.newer()
        self.set_state(up=[1, 0])
        self.assertIn("The last good release runs again", self.refused(1, "update", "--release", self.release))
        self.assertEqual(self.saved(), (OWN + "\n", ["key"], ADDRESS))
        self.assertEqual(self.adapter_line(), f"set, answers. {GOOD}")

    def test_the_alarms_hold_the_key_of_an_adapter_that_comes_back_with_other_queries(self):
        self.with_adapter()
        self.server.digests = OTHER
        self.ok("alarms", "--dry-run")
        self.assertEqual(self.left(), ["key"])
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.ok("alarms")
        self.assertEqual(self.left(), ["key"])
        self.ok("alarms")
        self.assertEqual(self.left(), [HELD])
        self.server.digests = DIGESTS
        self.assertIn("RP uses it from its next question.", self.ok("adapter-key"))
        self.assertEqual(self.left(), ["key"])
        self.server.digests = OTHER
        self.ok("alarms")
        self.on(RP_ADAPTER_URL="")
        self.assertIn("The key of the Oracle adapter is not in RP any more.\n", self.deploy("update"))
        self.assertEqual(self.left(), [])


class Tools(AdapterCase):
    def test_the_proof_opens_oracle_only_when_it_is_asked_and_one_time(self):
        self.with_adapter()
        self.server.asked.clear()
        self.assertIn("DRY-RUN: tool adapter would ask", self.ok("tool", "adapter", "--dry-run"))
        self.assertIn("and then open Oracle one time", self.ok("tool", "adapter", "oracle", "--dry-run"))
        self.assertEqual(self.server.asked, [])
        self.assertEqual(self.ok("tool", "adapter"), GOOD + "\n")
        self.assertEqual(self.server.asked, ["/v1/version"])
        self.assertEqual(self.ok("tool", "adapter", "oracle"), GOOD + OPENS + "\n")
        self.assertEqual(self.server.asked[1:], ["/v1/version", "/v1/health"])

    def test_a_refused_login_is_never_tried_again(self):
        self.with_adapter()
        self.server.asked.clear()
        self.server.health = REFUSED_LOGIN
        message = self.refused(1, "tool", "adapter", "oracle")
        self.assertIn("Oracle refused the login of the adapter (ORA-01017, 2026-12-30T09:00:00Z). " + LOCKED, message)
        self.assertEqual(self.server.asked, ["/v1/version", "/v1/health"])
        for args in (("status",), ("alarms",), ("update", "--release", self.release), ("tool", "adapter")):
            self.ok(*args)
        self.assertEqual(self.server.asked.count("/v1/health"), 1)
        self.server.health = (503, {"status": "down"})
        self.assertIn("does not open Oracle: HTTP 503 down.", self.refused(1, "tool", "adapter", "oracle"))

    def test_a_query_that_is_not_approved_stops_before_oracle(self):
        self.with_adapter()
        for name in ("rp_pos_demand_centre_norm", "rp_pos_demand_camp"):
            with self.subTest(name=name):
                self.server.asked.clear()
                self.server.digests = {**DIGESTS, name: "0" * 64}
                self.assertIn(f"The query {name} of the adapter at", self.refused(1, "tool", "adapter", "oracle"))
                message = self.refused(1, "tool", "demand-source", "rppc", "--user", "7", "--database", "ENTPP2")
                self.assertIn("The adapter does not have the approved queries (above). Nothing was changed.", message)
                self.assertEqual((self.server.asked, self.actions("run")), (["/v1/version"] * 2, []))
                self.assertIn("is not the approved one", self.adapter_line())

    def test_the_approval_of_the_database_and_the_queries(self):
        self.with_adapter()
        asked = ("--user", "7", "--database", "ENTPP2")
        for kind, more in (("hq", ()), ("rppc", ("--version", "3"))):
            with self.subTest(kind=kind):
                wanted = {name: DIGESTS[name] for name in NAMES if name.removeprefix(KINDS[kind]) in ("norm", "stkmon", "camp")}
                self.assertEqual(len(wanted), 3)
                output = self.ok("tool", "demand-source", kind, *asked, "--dry-run")
                self.assertIn(f"would approve the database ENTPP2 and these queries for the demand loads of {kind}: {json.dumps(wanted, sort_keys=True)}", output)
                self.assertEqual(self.actions("run"), [])
                self.set_state(tool_code=0, tool_out='{"version": 1}\n')
                self.assertTrue(self.ok("tool", "demand-source", kind, *asked, *more).endswith('{"version": 1}\n'))
                call, = self.actions("run")
                self.assertEqual(call["action"][4:], ["refresh", "demand-load", "--user", "7", "source", "--demand-of", kind, "--database", "ENTPP2",
                                                      "--queries", "/reports/.demand-queries.json", *more])
                text, mode, owner = call["given"]
                self.assertEqual((json.loads(text), mode, owner), (wanted, "0o400", 10001))
                self.assertFalse((self.dir / "reports" / ".demand-queries.json").exists())
        self.set_state(tool_code=1, tool_out="Odoo owns the demand history.\n")
        result = self.run_script("tool", "demand-source", "hq", *asked)
        self.assertEqual((result.returncode, result.stdout.splitlines()[-1]), (1, "Odoo owns the demand history."))
        self.assertIn("RP did not take the approval: exit 1 (above)", result.stderr)
        self.assertNotIn("/v1/health", self.server.asked)

    def test_usage(self):
        full = ("tool", "demand-source", "hq", "--user", "7", "--database", "ENTPP2")
        for args in (("adapter-key", "FILE"), ("adapter-key", "--config", "x"), ("tool", "adapter", "now"), ("tool", "adapter", "--last"), ("tool", "demand-source"),
                     ("tool", "demand-source", "hq"), ("tool", "demand-source", "all", *full[3:]), full[:5], ("tool", "demand-source", "hq", "--user", "a", *full[5:]),
                     (*full[:6], "x y"), (*full, "--version", "0"), ("status", "--user", "7"), ("tool", "guard", "on", "--domain", "demand", "--database", "x")):
            with self.subTest(args=args):
                self.refused(2, *args)
                self.assertEqual(self.calls(), [])


class Background(AdapterCase):
    BOTH = dict(RP_CHANGES="on", RP_JOBS="on", RP_JOBS_MEMORY="256m")
    ALL = ["stop", "-t", "30", "worker1", "changes1", "jobs1"]

    def test_the_reader_of_the_changes_and_the_timed_jobs_run_beside_the_worker(self):
        self.with_worker()
        self.on(**self.BOTH, RP_ADAPTER_URL=ADDRESS)
        output = self.deploy("update", "--dry-run")
        self.assertIn("start changes, the reader of the changes of the App, with 384m of memory\n  start jobs, the interface jobs of RP, with 256m of memory\n", output)
        self.deploy("update")
        self.assertEqual([call["profiles"] for call in self.actions("up")], [["worker", "changes", "jobs"]])
        values = self.values()
        self.assertEqual({name: values[name] for name in ("RP_CHANGES_MEMORY", "RP_JOBS", "RP_JOBS_MEMORY", "RP_ADAPTER_URL")},
                         {"RP_CHANGES_MEMORY": "384m", "RP_JOBS": "on", "RP_JOBS_MEMORY": "256m", "RP_ADAPTER_URL": ADDRESS})
        status = self.ok("status")
        self.assertIn("Changes:  on, running since 2026-12-27T05:00:00Z\nJobs:     on, running since 2026-12-27T05:00:00Z\n", status)
        self.assertIn("refresh 3g, worker 1g, changes 384m, jobs 256m\n", status)
        for args, later in ((("update", "--release", self.release), ["up"]), (("stop",), ["stop", "db1"])):
            self.ok(*args)
            self.assertLess(self.place(self.ALL), self.place(later))

    def test_off_stops_them_and_the_worker_goes_on(self):
        self.with_worker()
        self.on(**self.BOTH)
        self.deploy("update")
        self.on(RP_CHANGES="off", RP_JOBS="off")
        output = self.deploy_output("update")
        self.assertIn("RP_CHANGES=off: this update stops the changes. The pages of RP then show the changes of the App after the next refresh", output)
        self.assertIn("RP_JOBS=off: this update stops the jobs. RP then starts no interface job", output)
        self.assertEqual(json.loads(self.state.read_text())["running"], ["db1", "api1", "web1", "worker1"])
        self.assertEqual({name for name in self.values() if "CHANGES" in name or "JOBS" in name}, set())

    def test_what_they_need(self):
        self.with_worker()
        text = (kit.WORKER_FILES / "beside.yml").read_text()
        older = self.tmp / "older-files"
        shutil.copytree(kit.WORKER_FILES, older, ignore=lambda _, names: set(names) - set(kit.APP_FILES))
        (older / "beside.yml").write_text(re.sub(r"(?ms)^  jobs:\n.*?(?=^  \w+:\n)", "", text, count=1))
        cases = [
            (dict(settings=dict(RP_WORKER="off")), "or put these lines too into the file of --config: RP_CHANGES=off RP_JOBS=off."),
            (dict(settings=dict(RP_JOBS="yes")), "RP_JOBS=yes cannot be used: it must be on or off"),
            (dict(settings=dict(RP_CHANGES_MEMORY="32m")), "it must be at least 64m"),
            (dict(script=self.make_kit("older", older)), "The release a1a1a1a1a1a1 has no jobs, and RP_JOBS is on"),
            (dict(free_memory=639 * 1024), "The server has 639 MB of free memory, and the containers changes jobs need 640 MB more (RP_CHANGES_MEMORY RP_JOBS_MEMORY)."
                                           " Nothing was changed. Free some memory, or use RP_CHANGES=off RP_JOBS=off"),
        ]
        before = self.files()
        for case, message in cases:
            with self.subTest(message=message):
                self.on(**{**self.BOTH, **case.get("settings", {})})
                self.set_state(free_memory=case.get("free_memory", 8 * kit.GB))
                self.assertIn(message, self.refused(1, *self.update(), script=case.get("script")))
                self.assertEqual(self.files(), before)
                self.assert_no_change()
        self.on(**self.BOTH)
        self.set_state(free_memory=640 * 1024, no_module="rp.interfaces.change_worker")
        self.assertIn("has no changes, and RP_CHANGES is on: /usr/bin/python: No module named rp.interfaces.change_worker", self.refused(1, *self.update()))
        self.set_state(no_module=False)
        self.deploy("update")

    def test_one_that_does_not_stay_up_gives_way_to_the_last_good_service(self):
        self.with_worker()
        self.on(**self.BOTH)
        self.set_state(other_status={"jobs": "restarting"})
        self.assertIn("The last good release runs again", self.refused(1, *self.update()))
        self.assertEqual([call["profiles"] for call in self.actions("up")], [["worker", "changes", "jobs"], ["worker"]])
        self.assertEqual(json.loads(self.state.read_text())["running"], ["db1", "api1", "web1", "worker1"])

    def test_all_are_away_for_the_swap_of_a_restore(self):
        self.with_worker()
        self.on(**self.BOTH)
        self.deploy("update")
        self.ok("refresh")
        self.assertNotIn(self.ALL, self.docker())
        self.ok("backup")
        self.ok("restore", self.record("last-backup")["FILE"])
        swap = next(number for number, call in enumerate(call for call in self.calls() if "args" in call) if "RENAME TO rp_previous" in call.get("sql", ""))
        self.assertLess(self.place(self.ALL), swap)
        self.assertLess(swap, self.place(["start", "worker1", "changes1", "jobs1"]))

    def test_the_alarms_name_what_is_away_and_the_reason_of_the_adapter(self):
        self.with_worker()
        self.on(**self.BOTH, RP_ADAPTER_URL=ADDRESS)
        self.deploy("update")
        self.assertEqual(self.ok("alarms"), "")
        logs = [args for args in self.docker() if args[0] == "logs"]
        self.assertEqual([args[-1] for args in logs], ["worker1", "changes1", "jobs1"])
        self.assertEqual({args[args.index("--until") + 1] for args in logs}, {logs[0][logs[0].index("--until") + 1]})
        self.assertRegex(logs[0][logs[0].index("--until") + 1], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{9}Z$")
        now = datetime.now(timezone.utc)
        line = f"{now:%Y-%m-%dT%H:%M:%S}.000000001Z {now:%Y-%m-%d %H:%M:%S}Z ALARM change-feed SILENT: Odoo does not answer."
        self.set_state(other_status={"jobs": "exited"}, other_log=[line])
        self.server.callers.clear()
        told = self.ok("alarms").splitlines()
        self.assertEqual(told[:2], ["ALARM change-feed SILENT: Odoo does not answer.", "ALARM kit JOBS: The container jobs does not run (exited)."])
        self.assertRegex(told[2], r"^ALARM kit ADAPTER: The adapter at http://\S+ refuses the key that RP has \(HTTP 401\)\.$")
        self.assertRegex(self.ok("status"), r"ADAPTER since \d{4}-.*: The adapter at ")
        self.assertEqual(self.ok("alarms"), "")
        self.server.callers = {OWN: "rp"}
        self.set_state(other_status={})
        self.assertEqual(self.ok("alarms"), "CLEAR kit JOBS\nCLEAR kit ADAPTER\n")
        self.server.callers.clear()
        self.ok("alarms")
        self.on(RP_ADAPTER_URL="", RP_CHANGES="off", RP_JOBS="off")
        self.deploy("update")
        self.assertEqual(self.ok("alarms"), "CLEAR kit ADAPTER\n")
        self.assertNotIn("/v1/health", self.server.asked)


class Memory(AdapterCase):
    def test_a_new_service_gives_a_refresh_3g_and_an_older_one_keeps_its_value(self):
        self.deploy()
        self.assertEqual(self.values()["RP_REFRESH_MEMORY"], "3g")
        file = self.dir / "rp-service.env"
        file.write_text(file.read_text().replace("RP_REFRESH_MEMORY=3g", "RP_REFRESH_MEMORY=2g"))
        self.ok("update", "--release", self.release)
        self.assertEqual(self.values()["RP_REFRESH_MEMORY"], "2g")
        self.assertIn("RP_REFRESH_MEMORY=2g\n", file.read_text())


if __name__ == "__main__":
    unittest.main()
