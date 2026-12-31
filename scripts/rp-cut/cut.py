import argparse
import os
import re
import shutil
import sys
from contextlib import suppress
from datetime import timedelta, timezone
from pathlib import Path
from secrets import token_hex
from time import monotonic
from typing import NamedTuple

import calls
import rules
import state
from calls import LATE, Occupied, Stopped
from rules import Wrong

DOMAINS = ("forecast", "seasons", "demand")
FED = ("forecast", "demand")
PROJECTS = ("perodua-rp", "perodua-rp-uat")
OWN_LOCK = {"perodua-rp": calls.ROLL_LOCKS[0], "perodua-rp-uat": calls.ROLL_LOCKS[1]}
APP_LOCK = {"/opt/perodua-app-demo": calls.ROLL_LOCKS[0], "/opt/perodua-app-uat": calls.ROLL_LOCKS[1]}
BACKUP_TIMES = {"perodua-rp": "01:00", "perodua-rp-uat": "01:15"}
NEEDED = ("RP_HOST", "RP_PREFIX", "RP_PORT", "RP_APP_DIR", "RP_SOURCE_DATABASE")
PLACE = ("RP_APP_DIR", "RP_SOURCE_DATABASE")
FREE_ROOM = 3 * 1024 * rules.MEGABYTE
MEMORY_ROOM = 1024 * rules.MEGABYTE
CUT_SECONDS = 45 * 60
BACKUP_FRESH = timedelta(hours=30)
GUARD_TRIES = 3
CLOSE_TRIES = 5
REPORT_WAIT = 300
CARRIED = ("night", "since", "guard_at")
LOAD_TRIES = 2
LOST_GAP = 1_000_000
QUESTION = 180
SLOW_LOAD = 30 * 60
STOPPED = 4
CHECKS = "rp.cut-check/1"
KEY_BYTES = 32
UNCHANGED = "Nothing was changed"
HALF_KEYS = {
    "odoo": "Odoo can have a new key now, and RP has its old one",
    "rp": "Odoo has a new key, and RP can have its old one",
    "proof": "Odoo and RP have the same new key, and it has no proof",
}


class Step(NamedTuple):
    name: str
    wanted: str
    seconds: int
    work: object


class Account(NamedTuple):
    name: str
    login: str
    source: str
    kinds: frozenset


ACCOUNTS = {
    "forecast": Account(
        "perodua_gateway.user_rp_forecast", "rp-forecast", "RP", frozenset({"rp.forecast.rows", "rp.forecast.decision"})
    )
}
DEMAND_KIND = "rp.demand.rows"


class Failed(Exception):
    def __init__(self, step, text):
        super().__init__(text)
        self.step = step


class Moved(Wrong):
    pass


class Again(Wrong):
    pass


class Pause(Wrong):
    pass


class Job:
    def __init__(self, options):
        self.options = options
        self.command = options.command
        self.domain = options.domain
        self.project = options.project
        self.folder = options.dir / self.project / self.domain
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        beside = "-status" if options.command == "status" else ""
        self.run = calls.Runner(self.folder / f"calls{beside}")
        self.state = state.State(self.folder)
        self.settings = self.read_settings()
        self.database = self.settings["RP_SOURCE_DATABASE"]
        self.address = f"https://{self.settings['RP_HOST']}{self.settings['RP_PREFIX']}"
        self.service = calls.Service(self.run, options.rp_dir, self.project)
        self.app = calls.App(self.run, Path(self.settings["RP_APP_DIR"]), self.database, self.project + beside)
        self.at = rules.now()
        self.decision = options.owner_decision
        self.load_seconds = None
        self.busy_seconds = CUT_SECONDS
        self.seen = None
        self.holding = set()
        self.is_resumed = False
        self.left = UNCHANGED
        self.is_quiet = options.command == "status" or options.dry_run

    def read_settings(self):
        file, saved = self.options.config or self.options.rp_dir / "rp-service.env", self.folder / "settings.json"
        if file.is_file() or self.options.config:
            found = rules.read_pairs(file)
        elif saved.exists():
            found = rules.read_json(saved)
        else:
            raise Wrong(f"There are no settings of the RP service in {self.options.rp_dir}. Give them with --config FILE")
        found = {"RP_BACKUP_TIME": BACKUP_TIMES[self.project], "RP_WORKER": "off", "RP_REFRESH_LIMIT": "60", **found}
        if missing := [name for name in NEEDED if not found.get(name)]:
            raise Wrong(f"The settings of the RP service have no {missing[0]}")
        if self.options.config:
            self.check_place(found)
        return found

    def known_settings(self, project):
        folder = self.options.rp_dir if project == self.project else self.options.rp_dir.parent / project
        if (file := folder / "rp-service.env").is_file():
            return file, rules.read_pairs(file)
        for domain in DOMAINS:
            if (file := self.options.dir / project / domain / "settings.json").is_file():
                return file, rules.read_json(file)
        return None, {}

    def check_place(self, found):
        for project in PROJECTS:
            file, known = self.known_settings(project)
            is_same = all(known.get(name) == found[name] for name in PLACE)
            if file and is_same != (project == self.project):
                raise Wrong(
                    f"{self.options.config} names the database {found['RP_SOURCE_DATABASE']} of the App in {found['RP_APP_DIR']}."
                    f" {file} says that {project} has {known.get('RP_SOURCE_DATABASE')} of {known.get('RP_APP_DIR')}."
                    f" These are not the settings of {self.project}. Nothing was changed"
                )

    def keep_settings(self):
        state.write(self.folder / "settings.json", self.settings)

    def say(self, text):
        for part in text.splitlines():
            line = f"{rules.shown(rules.now())} {self.command} {self.domain}: {part}"
            if not self.is_quiet:
                with suppress(OSError), open(self.folder / "log", "a") as file:
                    file.write(line + "\n")
            self.show(line)

    def show(self, line):
        try:
            print(line, flush=True)
        except OSError:
            sys.stdout = open(os.devnull, "w")

    def tell(self, title, text):
        if not self.is_quiet:
            with suppress(OSError):
                (self.folder / "text-for-users.txt").write_text(text + "\n")
        self.say(title)
        self.show(f"\n{text}\n")

    def how(self, command, more=""):
        return f"sudo bash rp-cut.sh {command} --domain {self.domain} --project {self.project}{more}"

    def kit(self, words):
        return f"sudo bash rp-service.sh {words} --project {self.project}"

    def limit_of_load(self):
        return int(self.settings["RP_REFRESH_LIMIT"]) * 60 + 300

    def limit_of_cut(self):
        return min(self.limit_of_load(), max(SLOW_LOAD, 2 * self.load_seconds))

    def report(self, name):
        return rules.read_json(self.options.rp_dir / "reports" / name)

    def wait(self, text, seconds):
        if self.run.is_late():
            raise Wrong(text)
        self.run.rest(seconds)

    def look(self):
        self.seen = self.seen or self.app.look(self.domain)
        return self.seen

    def hold(self, name):
        if name in self.holding:
            return
        while (handle := calls.take(calls.ROOT / name)) is None:
            if self.run.is_late():
                raise Occupied(f"A roll holds /{name}")
            self.run.rest(5)
        self.run.held.append(handle)
        self.holding.add(name)

    def older_copy(self, found, command, more=""):
        return (
            f"RP says that it owns {rules.NAMES[self.domain]} since {found['since']}, and Odoo did not give it at that time."
            f" This is an older copy of RP, and it takes changes. First run {self.kit('stop')}, then {self.how(command, more)}"
        )

    def owner_in_rp(self):
        end = monotonic() + QUESTION
        while True:
            try:
                return self.service.owner(self.domain)
            except Wrong as error:
                text = f"RP does not say who owns {rules.NAMES[self.domain]}: {error}"
                if monotonic() >= end:
                    raise Wrong(text) from error
                self.wait(text, 10)

    def moved(self):
        since = self.state.facts.get("since") if self.state.is_open() else None
        since = since or self.app.look(self.domain)["since"]
        found = self.owner_in_rp()
        return found["owner"] == "rp" and rules.same_second(found["since"], since)


def point_state(job):
    if job.state.is_open():
        raise Wrong(f"The command {job.state.command} of {job.state.data['begun']} is not at its end")
    return "no command is open"


def point_service(job):
    code = job.service.answers(job.settings)
    if code != "401":
        raise Wrong(f"RP answers {code or 'nothing'} in place of 401")
    return f"RP answers on {job.address}/, commit {commit(job)[:12]}"


def commit(job):
    return rules.read_pairs(job.options.rp_dir / "release.env").get("RP_COMMIT", "")


def point_worker(job):
    if job.settings["RP_WORKER"] != "on":
        raise Wrong(f"RP_WORKER is off. Put RP_WORKER=on into a file and run {job.kit('update --config FILE')}")
    text = job.service.status()
    worker = re.search(r"^Worker:\s+(.*)$", text, re.MULTILINE)
    if not worker or not worker[1].startswith("on, running"):
        raise Wrong(f"The container of the worker does not run: {worker[1] if worker else 'no state'}. Run {job.kit('update')}")
    if not re.search(r"^Gateway key:\s+there", text, re.MULTILINE):
        raise Wrong(f"The key of the Gateway is missing. Run {job.how('key')}")
    try:
        if job.options.dry_run:
            job.service.prove_key("--dry-run")
            return "the worker runs, and the key of the Gateway is there. The key has no proof yet: --dry-run makes no sign-in"
        return f"the worker runs. {job.service.prove_key()}"
    except Wrong as error:
        raise Wrong(f"{sentence(error)}. When Odoo refuses the saved key, run {job.how('key')}") from error


def sentence(error):
    return str(error).rstrip(".")


def point_app(job):
    missing = job.look()["missing_tables"]
    if missing:
        raise Wrong(f"The App has no table {missing[0]}. It needs the release that can give a domain to RP")
    return f"the App in {job.app.folder} answers for {job.database}"


def point_adapter(job):
    if not job.settings.get("RP_ADAPTER_URL"):
        update = job.kit("update --config FILE")
        raise Wrong(f"RP_ADAPTER_URL is empty, and only RP loads the demand after the cut. Put it into a file and run {update}")
    if job.options.dry_run:
        job.service.prove_adapter("--dry-run")
        return "the address is set. The key has no proof yet: --dry-run asks nobody"
    return job.service.prove_adapter()


def point_feed(job):
    account = ACCOUNTS["forecast"]
    found = job.app.account(job.domain, account.name)
    if DEMAND_KIND not in {kind.strip() for kind in (found.get("kinds") or "").split(",")}:
        kinds = f"Odoo has the kinds {found.get('kinds')} for it"
        raise Wrong(f"The account {account.login} cannot send {rules.NAMES[job.domain]}: {kinds}. It needs the release with B-P16")
    waiting, refused = job.service.waiting(job.domain)
    if waiting or refused:
        raise Wrong(f"RP has {waiting} rows that wait for Odoo and {refused} refused rows of an older try")
    return f"the account {account.login} may send {DEMAND_KIND}, and RP has the tables of the demand"


def point_equal(job):
    options, texts = job.options, []
    for name, judged in (("history", rules.equal_history), ("month", lambda report: rules.equal_month(report, job.at))):
        path = getattr(options, name)
        if not path:
            raise Wrong(f"Give the report of tools.odoo_exit.demand_{name} with --{name} FILE")
        texts.append(judged(rules.read_json(path)))
    return ", ".join(texts)


def point_owner(job):
    if job.domain == "demand":
        need_forecast(job)
    odoo, rp = job.look()["owner"], job.service.owner(job.domain)["owner"]
    if "rp" in (odoo, rp):
        raise Wrong(f"The owner is {odoo or 'odoo'} in Odoo and {rp or 'odoo'} in RP. Both must be odoo")
    return "odoo on both sides"


def need_forecast(job):
    odoo, rp = owner_of(job.look(), "forecast"), job.service.owner("forecast")
    if odoo["owner"] != "rp" or rp["owner"] != "rp":
        sides = f"{odoo['owner'] or 'odoo'} in Odoo, {rp['owner'] or 'odoo'} in RP"
        raise Wrong(f"RP can own the demand only while it owns the forecasts. Owner of the forecasts: {sides}")
    if not rules.same_second(odoo["since"], rp["since"]):
        raise Wrong(
            f"RP says that it owns the forecasts since {rp['since']}, and Odoo gave them at {odoo['since']}. This is an older copy of RP,"
            " and the load of the cut would drop its changes of the forecasts. First do docs/rp-cut.md, section 7, for the domain forecast"
        )


def owner_of(found, domain):
    return {"owner": None, "since": None, **found["owners"].get(domain, {})}


def point_loads(job):
    if count := job.look()["demand_loads"]:
        raise Wrong(f"{count} demand loads are open in Odoo. A Draft counts too. Apply them, or close them on their page")
    return "0 open demand loads in Odoo"


def point_runs(job):
    found = job.look()
    if found["runs"]:
        raise Wrong(f"{found['runs']} forecast runs are open in Odoo. Wait for them, or stop them on their page")
    if found["demand_loads"]:
        raise Wrong(f"{found['demand_loads']} demand loads are open in Odoo. They would change the demand after the cut")
    return "0 open forecast runs and 0 open demand loads in Odoo"


def point_guard(job):
    found = job.service.guard("state", job.domain)
    if found != "off":
        raise Wrong(f"The guard is {found}. An older try left it on. Run {job.how('abort')}")
    return found


def point_load(job):
    return rules.good_load(job.report("last.json"), job.at)


def point_proof(job):
    return rules.complete(job.service.proof(), needs_days=job.project != PROJECTS[0], decided=job.decision)


def point_rights(job):
    if not job.options.rights:
        raise Wrong("Give the rights report with --rights FILE")
    return rules.rights(rules.read_json(job.options.rights), job.database, job.domain, job.at)


def point_backups(job):
    timer, folder = f"{job.project}-backup.timer", job.options.rp_dir
    if not (folder / "backup-timer-on").exists():
        raise Wrong(f"The daily backup of RP is off. Run {job.kit('timer on backup')}")
    if job.run("systemctl", ["systemctl", "is-active", timer], calls.QUICK).out.strip() != "active":
        raise Wrong(f"The timer {timer} does not run. Run {job.kit('timer on backup')}")
    record = folder / "last-backup"
    good = rules.read_pairs(record).get("GOOD") if record.is_file() else None
    if not good or job.at - rules.moment(good) > BACKUP_FRESH:
        raise Wrong(f"The last good backup of RP is of {good or 'never'}. Run {job.kit('backup')}")
    return f"the timer runs, the last good backup is of {good}"


def point_disk(job):
    root = job.run("disk", ["docker", "info", "--format", "{{.DockerRootDir}}"], calls.QUICK).out.strip()
    if not root:
        raise Wrong("Docker does not answer")
    need = rules.size(job.settings.get("RP_FREE_DISK", "10g")) + FREE_ROOM
    free = min(shutil.disk_usage(place).free for place in (root, job.options.rp_dir))
    text = f"{free // rules.MEGABYTE} MB free, {need // rules.MEGABYTE} MB necessary"
    if free < need:
        raise Wrong(text)
    return text


def point_memory(job):
    lines = (calls.ROOT / "proc/meminfo").read_text().splitlines()
    free = next(int(line.split()[1]) * 1024 for line in lines if line.startswith("MemAvailable:"))
    need = rules.size(job.settings.get("RP_REFRESH_MEMORY", "3g")) + MEMORY_ROOM
    text = f"{free // rules.MEGABYTE} MB available, {need // rules.MEGABYTE} MB necessary"
    if free < need:
        raise Wrong(text)
    return text


def point_month(job):
    if reason := rules.turn_of_month(job.at.date()):
        if job.decision:
            return f"{reason}. Owner decision: {job.decision}"
        raise Wrong(reason)
    return f"{job.at:%d/%m/%Y} is not at the turn of a month"


def point_night(job):
    for name in (job.project, calls.LOADS):
        if not calls.is_free(calls.lock_file(name)):
            raise Wrong("A load, a backup or another command of rp-service.sh runs now")
    times = list(rules.nightly(job.settings, job.project))
    for other in PROJECTS:
        file = job.options.rp_dir.parent / other / "rp-service.env"
        if other != job.project and file.is_file():
            times += rules.nightly({"RP_BACKUP_TIME": BACKUP_TIMES[other], **rules.read_pairs(file)}, other)
    if reason := rules.taken_time(job.at, job.busy_seconds, times):
        raise Wrong(reason)
    return f"no nightly load and no backup near {job.at:%H:%M}"


def point_roll(job):
    for name in calls.ROLL_LOCKS:
        if not calls.is_free(calls.ROOT / name):
            raise Wrong(f"A roll holds /{name}")
    return "no roll runs"


def point_trial(job):
    day = job.at.date()
    if day != rules.now().date():
        raise Wrong(f"The dry run of the load must be of the day of the cut. Run check again on {day:%d/%m/%Y}")
    newest = max(rules.moment(job.app.image()[1]), rules.moment(job.service.started("api")))
    try:
        seconds, ended = rules.measured(job.report("check.json"), day, newest)
    except Wrong as older:
        if job.options.dry_run:
            raise
        job.say(f"trial: {older}. A dry run of the load starts now")
        job.service.trial(job.limit_of_load())
        seconds, ended = rules.measured(job.report("check.json"), day, newest)
    job.load_seconds = seconds
    return f"the dry run of the load took {rules.long(seconds)}, end {rules.shown(ended)}"


STATE = ("state", point_state)
FIRST = (("service", point_service),)
WORKER = (("worker", point_worker),)
ODOO = (("app", point_app), ("owner", point_owner))
RUNS = (("runs", point_runs),)
LOADS = (("feed", point_feed), ("loads", point_loads))
GUARD = (("guard", point_guard),)
SERVER = (("disk", point_disk), ("memory", point_memory), ("month", point_month), ("night", point_night))
CHECK = {
    "forecast": (
        STATE,
        *FIRST,
        *WORKER,
        *ODOO,
        *RUNS,
        *GUARD,
        ("load", point_load),
        ("proof", point_proof),
        ("rights", point_rights),
        ("backups", point_backups),
        *SERVER,
        ("roll", point_roll),
        ("trial", point_trial),
    ),
    "demand": (
        STATE,
        *FIRST,
        *WORKER,
        ("adapter", point_adapter),
        *ODOO,
        *LOADS,
        *GUARD,
        ("load", point_load),
        ("equal", point_equal),
        ("rights", point_rights),
        ("backups", point_backups),
        *SERVER,
        ("roll", point_roll),
        ("trial", point_trial),
    ),
    "seasons": (
        STATE,
        *FIRST,
        *ODOO,
        *GUARD,
        ("load", point_load),
        ("rights", point_rights),
        ("backups", point_backups),
        *SERVER,
        ("roll", point_roll),
        ("trial", point_trial),
    ),
}
READY = {
    "forecast": (*FIRST, *WORKER, *ODOO, *RUNS, *GUARD, *SERVER),
    "demand": (*FIRST, *WORKER, ("adapter", point_adapter), *ODOO, *LOADS, *GUARD, *SERVER),
    "seasons": (*FIRST, *ODOO, *GUARD, *SERVER),
}


def judge(job, points):
    found, job.seen = [], None
    for name, work in points:
        wrong = [entry["name"] for entry in found if entry["result"] == "STOP"]
        if name == "trial" and wrong:
            result, text = "STOP", "not started, because other points are not ready"
        else:
            try:
                result, text = "GO", work(job)
            except Wrong as error:
                result, text = "STOP", str(error)
            except Exception as error:
                result, text = "STOP", f"{type(error).__name__}: {error}"
        found.append({"name": name, "result": result, "text": text})
        job.say(f"{result:<5}{name:<9}{text}")
    return found


def stops(points):
    return [entry["name"] for entry in points if entry["result"] == "STOP"]


def check(job):
    begun = rules.now()
    job.at = rules.planned(job.options.at, begun)
    job.say(f"check for a cut at {rules.shown(job.at)}")
    if job.decision:
        job.say(f"Owner decision: {job.decision}")
    points = judge(job, CHECK[job.domain])
    wrong = stops(points)
    evidence = {
        "schema": CHECKS,
        "result": "STOP" if wrong else "GO",
        "time": rules.shown(begun),
        "at": rules.shown(job.at),
        "points": points,
        **decision_in({"owner_decision": job.decision}),
    }
    if not wrong:
        real, told = rules.closed(job.load_seconds)
        evidence.update(load_seconds=job.load_seconds, closed_minutes=told, commit=commit(job), image=job.app.image()[0])
    if not job.options.dry_run:
        state.write(job.folder / "check.json", evidence)
        job.keep_settings()
    if wrong:
        job.say(f"Result: STOP. These points are not ready: {', '.join(wrong)}")
        return STOPPED
    job.say(f"Result: GO until {rules.shown(begun + rules.CHECK_AGE)}")
    job.say(f"Closed time for the users: {rules.long(real)} measured, {told} minutes with the reserve")
    job.tell("Text for the users, one hour before the start:", rules.before_text(job.domain, job.at, told))
    job.say(f"Next: {job.how('cut', ' --backup FILE')}")
    return 0


def evidence_of(job):
    path = job.folder / "check.json"
    if not path.exists():
        raise Wrong(f"There is no check. Run {job.how('check')}")
    found, now = rules.read_json(path), rules.now()
    if found.get("schema") != CHECKS or found.get("result") != "GO":
        raise Wrong(f"The last check, {found.get('time')}, says {found.get('result')}. Run {job.how('check')}")
    if found.get("used"):
        raise Wrong(f"The owner decision is for one cut only. The cut of {found['used']} used it. Run {job.how('check')} with the decision again")
    if now - rules.moment(found["time"]) > rules.CHECK_AGE:
        raise Wrong(f"The last check is of {found['time']}, more than 12 hours ago. Run {job.how('check')}")
    if (found["commit"], found["image"]) != (commit(job), job.app.image()[0]):
        raise Wrong(f"RP or the App has another release than at the check. Run {job.how('check')}")
    if now > rules.moment(found["at"]) + rules.START_LATE:
        raise Wrong(f"The users know the start time {found['at']}, and it is over. Run {job.how('check')} and tell them")
    return found


def decision_in(held):
    return {"owner_decision": held["owner_decision"]} if held.get("owner_decision") else {}


def take_decision(job, held, name):
    kept, given = held.get("owner_decision"), job.options.owner_decision
    if given and given != kept:
        text = f"The {name} has {f'another owner decision: {kept}' if kept else 'no owner decision'}. Nothing was changed"
        raise Wrong(f"{text}. Give the text of the {name}, or no text")
    job.decision = kept
    if kept:
        job.say(f"Owner decision: {kept}")


def use_decision(job, evidence):
    if not decision_in(evidence):
        return
    path = job.folder / "check.json"
    try:
        state.write(path, {**evidence, "used": rules.shown(rules.now())})
    except OSError as error:
        raise Wrong(f"Cannot write {path}: {error.strerror}. The cut does not start. Nothing was changed") from error


def timer_off(job):
    if "night" not in job.state.facts:
        was = "off" if (job.options.rp_dir / "refresh-timer-off").exists() else "on"
        if not job.state.note(night=was):
            raise Wrong(f"The script cannot save in {job.state.path} that the nightly load is {was}. The nightly load did not change")
    job.service.timer("off", "refresh")
    return "off"


def timer_on(job):
    if job.state.facts.get("night") != "on":
        return "stays as it is: this script did not switch it off"
    if not (job.options.rp_dir / "refresh-timer-off").exists():
        return "is on"
    job.service.timer("on", "refresh")
    return "on"


def guard_on(job):
    made = job.state.facts["backup"]
    if rules.now() - rules.moment(made["time"]) > rules.BACKUP_AGE:
        raise Wrong(f"The backup of Odoo is of {made['time']}, more than 60 minutes ago")
    for turn in range(1, GUARD_TRIES + 1):
        try:
            found = job.service.guard("on", job.domain)
            break
        except Wrong as error:
            if turn == GUARD_TRIES or job.run.is_late():
                raise
            job.say(f"guard: {error}. Next try")
    if found != "on":
        raise Wrong(f"The guard is {found}")
    if "guard_at" not in job.state.facts:
        job.state.note(guard_at=rules.shown(rules.now()))
    return found


def owner_rp(job):
    before = job.app.look(job.domain)
    if not before["guards"]:
        raise Wrong("The guard is not on")
    if (before["owner"], before["address"]) != ("rp", job.address):
        job.app.give(job.domain, "rp", job.address)
    after = job.app.look(job.domain)
    if (after["owner"], after["address"]) != ("rp", job.address):
        raise Wrong(f"The owner in Odoo is {after['owner']} with the address {after['address']}")
    if before["owner"] != "rp" and before["signals"] == after["signals"]:
        job.say("WARNING: the App got no signal of the new owner. Open the page from the menu: it must go to RP")
    job.state.note(since=after["since"], rows=after["rows"], highest=after["highest"])
    return f"rp since {after['since']}, {after['rows']} rows, greatest number {after['highest']}"


def time_for_another(job):
    facts = job.state.facts
    spent = (rules.now() - rules.moment(facts["guard_at"])).total_seconds()
    return spent + facts["load_seconds"] + rules.BESIDE_LOAD <= facts["closed_minutes"] * 60


def still_given(job):
    found = job.app.look(job.domain)
    if not found["guards"]:
        raise Wrong(f"The guard is off, and this cut had switched it on. When RP is the owner, run {job.kit(f'tool guard on --domain {job.domain}')}")
    if found["owner"] != "rp" or not rules.same_second(found["since"], job.state.facts["since"]):
        raise Wrong(f"The owner in Odoo is {found['owner']} since {found['since']}, not that of this cut")


def load(job):
    begun, tries = monotonic(), 0
    if job.is_resumed:
        still_given(job)
    while not job.moved():
        answer = job.service.refresh(job.limit_of_cut())
        if answer.code == calls.BUSY:
            job.wait(f"The load did not start: {answer.last()}", 10)
            continue
        tries += 1
        if answer.code == LATE:
            job.run.limit(QUESTION)
        if job.moved():
            break
        text = f"The load ended with {answer.code}, and RP is not the owner: {answer.last()}"
        if answer.code == LATE or tries >= LOAD_TRIES or not time_for_another(job):
            raise Wrong(text)
        job.say(f"load: {text}. The time permits one more load")
    return f"RP has the rows of Odoo after {rules.long(monotonic() - begun)}"


def opened(job):
    if not job.moved():
        raise Wrong("The owner in RP is not that of Odoo")
    facts, text = job.state.facts, ""
    if job.domain in FED:
        highest = job.service.highest(job.domain)
        if highest < facts["highest"]:
            raise Wrong(f"The greatest number of RP is {highest}, below {facts['highest']} of Odoo")
        text = f", greatest number {highest}"
    pages_answer(job)
    if "open_at" not in facts:
        job.state.note(open_at=rules.shown(rules.now()))
    closed = rules.moment(facts["open_at"]) - rules.moment(facts["guard_at"])
    return f"the users work in RP, closed time {rules.long(closed.total_seconds())}{text}"


def pages_answer(job):
    while (code := job.service.answers(job.settings)) != "401":
        job.wait(f"The pages of RP answer {code or 'nothing'} in place of 401", 5)
    return "the pages of RP answer"


def feed(job):
    while True:
        found = job.app.look(job.domain)["feed"]
        if found and rules.same_second(found["epoch"], job.state.facts["since"]) and found["reported_at"]:
            break
        job.wait("Odoo has no report of RP since the cut. Read the log of the worker", 10)
    if found["refused"] or found["missing"]:
        raise Wrong(f"Odoo refused {found['refused']} rows, and {found['missing']} batches are missing")
    return f"Odoo has the report of RP of {found['reported_at']} UTC, batch {found['last_number']}"


def backup(job):
    job.service.backup(3000)
    found = rules.read_pairs(job.options.rp_dir / "last-backup")
    file = job.options.rp_dir / "backups" / found.get("FILE", "")
    if found.get("RESULT") != "done" or not file.is_file():
        raise Wrong("The backup of RP has no file")
    job.state.note(rp_backup=file.name)
    return f"{file} ({file.stat().st_size} bytes)"


def compare(job):
    if job.domain == "seasons":
        return rules.equal_events(job.service.events(job.database, 300))
    return job.service.comparison(1000, job.domain)


def alarms_on(job):
    job.service.timer("on", "alarms")
    return "on"


def is_load_of_the_cut_left(job):
    held = job.state.data.get("before") or {}
    is_open_cut = held.get("command") == "cut" and held.get("result") in state.OPEN
    return is_open_cut and held["steps"].get("load", {}).get("state") not in (None, "done")


def load_ended(job):
    count, is_own, lock = 0, is_load_of_the_cut_left(job), calls.lock_file(job.project)
    text = "still runs" if is_own else "or a load runs, and no cut started it. Wait for its end"
    while True:
        if is_own:
            count += job.service.halt("refresh")
        if calls.is_free(lock):
            break
        job.wait(f"A command of rp-service.sh {text}", 5)
    job.hold(OWN_LOCK[job.project])
    return f"{count} containers of a load stopped"


def not_moved(job):
    odoo = job.app.look(job.domain)
    if odoo["owner"] != "rp":
        try:
            found = job.service.owner(job.domain)
        except Wrong:
            return "Odoo never gave the domain to RP, and RP does not answer"
        if found["owner"] == "rp":
            raise Wrong(job.older_copy(found, "abort"))
        return "RP is not the owner, because Odoo never gave it the domain"
    found = job.owner_in_rp()
    if found["owner"] != "rp":
        return "RP is not the owner"
    if not rules.same_second(found["since"], job.state.facts.get("since") or odoo["since"]):
        raise Wrong(job.older_copy(found, "back", " --rp-lost"))
    if not odoo["guards"]:
        guard_stays(job)
    text = f"Go on with {job.how('cut')}, or bring it back with {job.how('back')}"
    raise Moved(f"RP owns {rules.NAMES[job.domain]} already. {text}")


def guard_off(job):
    found = None
    for _ in range(2):
        try:
            found = job.service.guard("off", job.domain)
            break
        except Wrong as error:
            ended = job.app.end_sessions(job.domain)
            job.say(f"guard: {error}. {ended} sessions of an ended load closed. Next try")
    if found is None:
        return guard_off_in_app(job)
    left = job.app.look(job.domain)["guards"]
    if found != "off" or left:
        raise Wrong(f"The guard is {found}, with {left} triggers")
    return found


def guard_off_in_app(job):
    ended = job.app.end_sessions(job.domain)
    found = job.app.guard_off(job.domain, 60)
    if found["guards"]:
        raise Wrong(f"{found['guards']} triggers of the guard are still there")
    return f"off, {found['removed']} triggers removed, {ended} sessions of an ended load closed"


def owner_odoo_of_lost(job):
    return owner_odoo(job, drop=job.domain == "demand")


def owner_odoo(job, drop=False):
    found = job.app.look(job.domain)
    if found["guards"]:
        raise Wrong(f"The guard is on. The owner stays rp until it is off: {job.kit(f'tool guard off --domain {job.domain}')}")
    if found["owner"] not in (None, "odoo"):
        job.app.give(job.domain, "odoo", job.address, drop)
        found = job.app.look(job.domain)
    if found["owner"] not in (None, "odoo"):
        raise Wrong(f"The owner in Odoo is {found['owner']}")
    return "odoo"


def guard_stays(job):
    if job.service.guard("state", job.domain) == "on":
        return "on"
    if job.service.guard("on", job.domain) != "on":
        raise Wrong("The guard is off")
    return "on again"


def closed_still(job):
    if job.service.owner(job.domain)["owner"] == "rp":
        raise Again("RP is the owner again, because a load ran after the step close")


def guard_off_after_rp(job):
    closed_still(job)
    return guard_off(job)


def owner_odoo_after_rp(job):
    closed_still(job)
    return owner_odoo(job)


OPEN_RUNS = {
    "forecast": "forecast runs of RP are open. Stop them on the page Forecast Generation Runs",
    "demand": "demand loads and requests of users are open in RP. Wait for their end on the page Demand Loads",
}
WAITING = {"forecast": "waiting", "demand": "demand"}


def runs_ended(job):
    while count := job.service.open_runs(job.domain):
        job.wait(f"{count} {OPEN_RUNS[job.domain]}", 10)
    return "0 open runs"


def rows_sent(job):
    while True:
        waiting, refused = job.service.waiting(job.domain)
        if refused:
            raise Wrong(f"Odoo refused {refused} rows of RP. Correct them first: {job.kit(f'tool sql {WAITING[job.domain]}')}")
        if not waiting:
            return "0 rows wait for Odoo"
        job.wait(f"{waiting} rows of RP still wait for Odoo", 3)


def pages_away(job):
    job.service.api("stop")
    if "closed_at" not in job.state.facts:
        job.state.note(closed_at=rules.shown(rules.now()))
    return "away"


def drained(job):
    return f"{runs_ended(job)}, {rows_sent(job)}"


def number_kept(job):
    job.state.note(highest=job.service.highest(job.domain))
    return str(job.state.facts["highest"])


def closed_in_rp(job):
    said = "odoo"
    if job.service.owner(job.domain)["owner"] == "rp":
        answer = job.service.close(job.domain)
        said = f"odoo. {answer.last()}" if job.domain == "demand" else said
    found = job.service.owner(job.domain)["owner"]
    if found == "rp":
        raise Wrong("The owner in RP is still rp")
    return said


def received(job):
    asked, end = rules.now() - timedelta(seconds=1), monotonic() + REPORT_WAIT
    while True:
        odoo = job.app.look(job.domain)
        feed = odoo["feed"] or {}
        if not rules.same_second(feed.get("epoch"), odoo["since"]) or not feed["reported_at"]:
            return "Odoo has no report of RP since the cut"
        left = [f"{feed[name]} {name}" for name in ("waiting", "missing", "refused") if feed[name]]
        if not left and rules.moment(feed["reported_at"], timezone.utc) >= asked:
            return "Odoo has each change of RP"
        text = f"The last report of RP in Odoo is of {feed['reported_at']} UTC and says: {', '.join(left) or 'nothing is open'}"
        if monotonic() >= end:
            raise Wrong(f"{text}. No newer one came. Read the log of the worker")
        job.wait(text, 10)


def demand_closed(job):
    for turn in range(1, CLOSE_TRIES + 1):
        if job.owner_in_rp()["owner"] != "rp":
            return "odoo"
        if turn > 1:
            drained(job)
            compare(job)
        found = received(job)
        try:
            return f"{found}, owner {closed_in_rp(job)}"
        except Wrong as error:
            if turn == CLOSE_TRIES:
                raise
            job.say(f"close: {error}. Next try, after a new comparison")
            job.wait(str(error), 3)


def numbers_above(job):
    gap = LOST_GAP if job.state.facts.get("lost") else 0
    found = job.app.number_above(job.domain, job.state.facts.get("highest") or 0, gap)
    if found["number"] < found["highest"]:
        raise Wrong(f"The next number of Odoo is {found['number']}, below {found['highest']}")
    return f"Odoo goes on after {found['number']} (before {found['before']})"


def pages_back(job):
    job.service.api("start")
    return pages_answer(job)


def events_seen(job):
    found = job.service.events(job.database, 300)
    if found.get("refused"):
        raise Wrong(found["refused"])
    return f"{found['same']} same, {len(found['changed'])} changed, {found['added']} new, {len(found['removed'])} removed"


def events_back(job):
    found = job.service.events(job.database, 300, write=True)
    if found.get("state") != "written":
        raise Wrong(f"The return has the state {found.get('state')}")
    if job.service.owner(job.domain)["owner"] == "rp":
        raise Wrong("The owner in RP is still rp")
    return f"written: {len(found['changed'])} changed, {found['added']} new, {len(found['removed'])} removed"


def rp_away(job):
    try:
        job.service.stop()
    except Wrong as error:
        job.say(f"away: {error}. Docker stops the containers")
    job.service.halt()
    if found := job.service.containers():
        raise Wrong(f"{len(found)} containers of RP still run")
    return "no container of RP runs"


def timer_of_lost(job):
    try:
        return timer_on(job)
    except Wrong as error:
        return f"not changed: {error}"


def cut_steps(job):
    fed = job.domain in FED
    return [
        Step("timer-off", "the nightly load is off", 300, timer_off),
        Step("guard", "on", 480, guard_on),
        Step("owner", f"owner rp in Odoo, {job.address}", 700, owner_rp),
        Step("load", "RP is the owner, with the rows of Odoo", job.limit_of_cut() + 300, load),
        Step("open", "the same owner and time in RP and Odoo, and the pages answer", 300, opened),
        Step("timer-on", "the nightly load is as before", 300, timer_on),
        *([Step("feed", "a report of RP in Odoo", 600, feed)] if fed else []),
        Step("backup", "a new backup of RP", 3600, backup),
        Step("compare", "0 different", 1200, compare),
        *([Step("alarms", "the timer of the alarms is on", 300, alarms_on)] if fed else []),
    ]


def abort_steps(job):
    return [
        Step("end", "no load of RP runs", 900, load_ended),
        Step("look", "RP is not the owner", 300, not_moved),
        Step("guard", "off", 600, guard_off),
        Step("owner", "owner odoo in Odoo", 700, owner_odoo),
        Step("timer-on", "the nightly load is as before", 300, timer_on),
    ]


def back_steps(job):
    first = [Step("timer-off", "the nightly load is off", 3600, timer_off), Step("guarded", "the guard is on", 480, guard_stays)]
    last = [Step("guard", "off", 600, guard_off_after_rp), Step("owner", "owner odoo in Odoo", 700, owner_odoo_after_rp)]
    timer = Step("timer-on", "the nightly load is as before", 300, timer_on)
    if job.domain == "seasons":
        return [
            *first,
            Step("look", "RP has the rows of a good load", 600, events_seen),
            Step("close", "the rows of RP in Odoo, owner odoo in RP", 600, events_back),
            *last,
            timer,
        ]
    if job.domain == "demand":
        return [
            Step("runs", "0 demand loads and 0 requests of users in RP", 3600, runs_ended),
            Step("sent", "0 rows wait for Odoo", 3600, rows_sent),
            *first,
            Step("pages", "the pages of RP are away", 400, pages_away),
            Step("drain", "0 demand loads, 0 requests, 0 rows wait", 900, drained),
            Step("compare", "0 different", 1200, compare),
            Step("close", "Odoo has each change, owner odoo in RP", 1800, demand_closed),
            Step("return", "the pages of RP answer", 400, pages_back),
            Step("number", "the greatest number of RP", 200, number_kept),
            Step("series", "the numbers of Odoo above those of RP", 200, numbers_above),
            *last,
            timer,
        ]
    return [
        Step("runs", "0 open runs in RP", 3600, runs_ended),
        Step("sent", "0 rows wait for Odoo", 3600, rows_sent),
        *first,
        Step("pages", "the pages of RP are away", 400, pages_away),
        Step("drain", "0 open runs, 0 rows wait", 900, drained),
        Step("compare", "0 different", 1200, compare),
        Step("number", "the greatest number of RP", 200, number_kept),
        Step("close", "owner odoo in RP", 400, closed_in_rp),
        Step("series", "the numbers of Odoo above those of RP", 200, numbers_above),
        *last,
        Step("return", "the pages of RP answer", 400, pages_back),
        timer,
    ]


def lost_steps(job):
    fed = job.domain in FED
    return [
        Step("away", "no container of RP runs", 900, rp_away),
        *([Step("series", "the numbers of Odoo above those of RP", 200, numbers_above)] if fed else []),
        Step("guard", "off", 400, guard_off_in_app),
        Step("owner", "owner odoo in Odoo", 700, owner_odoo_of_lost),
        Step("timer-on", "the choice for the nightly load is as before", 300, timer_of_lost),
    ]


def go(job, steps):
    for step in steps:
        if job.state.is_done(step.name):
            job.say(f"{step.name}: done before")
            continue
        job.say(f"{step.name}: starts. Wanted: {step.wanted}. Limit: {rules.long(step.seconds)}")
        job.run.limit(step.seconds)
        begun = monotonic()
        try:
            job.state.step(step.name, "started")
            found = step.work(job)
        except Stopped:
            job.state.step(step.name, "stopped", None, round(monotonic() - begun, 1))
            raise
        except Pause as pause:
            job.state.step(step.name, "waits", str(pause), round(monotonic() - begun, 1))
            job.say(f"{step.name}: waits after {rules.long(monotonic() - begun)}. {pause}")
            raise
        except Exception as error:
            text = str(error) if isinstance(error, Wrong) else f"{type(error).__name__}: {error}"
            job.state.step(step.name, "failed", text, round(monotonic() - begun, 1))
            job.say(f"{step.name}: FAILED after {rules.long(monotonic() - begun)}. {text}")
            raise Failed(step.name, text) from error
        job.state.step(step.name, "done", found, round(monotonic() - begun, 1))
        job.say(f"{step.name}: done after {rules.long(monotonic() - begun)}. {found}")


def go_back(job, steps):
    try:
        go(job, steps)
    except Failed as failure:
        if not isinstance(failure.__cause__, Again):
            raise
        job.say("The way back starts again at its first step")
        job.state.forget_steps()
        go(job, steps)


def show(job, steps):
    job.say(f"DRY-RUN: {job.command} would do these steps. Nothing was changed")
    for number, step in enumerate(steps, 1):
        done = "done before. " if job.state.is_open() and job.state.is_done(step.name) else ""
        job.say(f"{number:>3}. {step.name:<10}{done}{step.wanted} (limit {rules.long(step.seconds)})")


def other_command(job, lost=False):
    held = job.state
    if not held.is_open():
        return False
    same = held.command == job.command and bool(held.facts.get("lost")) == lost
    if same:
        return True
    if held.command == "cut" or lost:
        return False
    raise Wrong(f"The command {held.command} of {held.data['begun']} is not at its end. Run {next_command(job)}")


def wait_for_start(job, at):
    if rules.now() < at:
        job.say(f"The users know the start time {at:%H:%M}. The cut waits for it")
    while (left := (at - rules.now()).total_seconds()) > 0:
        job.run.rest(min(left, 30))


def cut(job):
    goes_on = other_command(job)
    if goes_on:
        take_decision(job, job.state.facts, "cut")
        job.load_seconds = job.state.facts["load_seconds"]
    if goes_on and job.options.dry_run:
        show(job, cut_steps(job))
        return 0
    if goes_on:
        job.say(f"The cut of {job.state.data['begun']} goes on")
        job.state.go_on()
        job.is_resumed = True
        job.run.limit(job.limit_of_load())
        for name in calls.ROLL_LOCKS:
            job.hold(name)
    else:
        evidence = evidence_of(job)
        take_decision(job, evidence, "check")
        job.load_seconds, at = evidence["load_seconds"], rules.moment(evidence["at"])
        if not job.options.backup:
            raise Wrong("Give the file about the backup of Odoo with --backup FILE")
        made = rules.backup(job.options.backup, job.database, max(at, rules.now()))
        if not job.options.dry_run:
            wait_for_start(job, at)
            for name in calls.ROLL_LOCKS:
                job.hold(name)
            evidence = evidence_of(job)
        job.at = rules.now()
        if wrong := stops(judge(job, READY[job.domain])):
            raise Wrong(f"The cut does not start. These points are not ready: {', '.join(wrong)}. Nothing was changed")
        if job.options.dry_run:
            show(job, cut_steps(job))
            return 0
        job.keep_settings()
        use_decision(job, evidence)
        names = ("load_seconds", "closed_minutes", "commit", "image")
        job.state.begin("cut", backup=made, **{name: evidence[name] for name in names}, **decision_in(evidence))
        job.say(f"The cut {job.state.data['run']} starts. Backup of Odoo: {made['name']}, {made['size']} bytes, {made['time']}")
    try:
        go(job, cut_steps(job))
    except Failed as failure:
        return cut_failed(job, failure)
    job.state.end("done")
    job.tell("The cut is done. Text for the users:", rules.after_text(job.domain, job.address))
    job.say("Now look at the pages with the real roles: docs/rp-cut.md, section 4")
    return 0


def cut_failed(job, failure):
    cause = f"{failure.step}: {failure}"
    moved = False
    if job.state.is_begun("load"):
        job.run.limit(QUESTION)
        try:
            moved = job.moved()
        except Wrong as error:
            job.state.end("failed", cause)
            job.say(f"The cut stops here. {error}")
            job.say(f"Nobody can change {rules.NAMES[job.domain]} in Odoo now. When RP answers, run {job.how('cut')}")
            name_lost(job)
            return 1
    if moved:
        job.state.end("failed", cause)
        job.say(f"RP owns {rules.NAMES[job.domain]}, and the users work in RP. The cut stops at the step {failure.step}")
        job.say(f"Correct the cause, then go on with {job.how('cut')}. The way back is {job.how('back')}")
        return 1
    job.say("RP is not the owner. Everything goes back by itself")
    return undo(job, cause)


def undo(job, cause):
    begin_abort(job, cause)
    if abort_all(job) == 0:
        job.tell(f"The cut did not take place: {cause}. Text for the users:", rules.back_text(job.domain))
    return 1


def begin_abort(job, cause):
    facts = {name: job.state.facts[name] for name in CARRIED if job.state.is_open() and name in job.state.facts}
    before = {**job.state.data, "before": None} if job.state.data else None
    job.state.begin("abort", cause=cause, before=before, **facts)


def abort_all(job):
    cause = job.state.data["cause"]
    try:
        go(job, abort_steps(job))
    except Failed as failure:
        if isinstance(failure.__cause__, Moved):
            job.state.put(job.state.data["before"])
            return 1
        job.state.end("failed", cause)
        job.say(f"The abort stops at the step {failure.step}. Correct the cause, then run {job.how('abort')}")
        if failure.step == "look":
            name_lost(job)
        return 1
    if not job.state.end("done", cause):
        job.say(f"This end is not saved. When the disk has room, run {job.how('abort')} first")
    return 0


def name_lost(job):
    job.say(f"When RP stays away, run {job.how('back', ' --rp-lost')}")


def abort(job):
    goes_on = other_command(job)
    if job.options.dry_run:
        show(job, abort_steps(job))
        return 0
    if goes_on:
        job.say(f"The abort of {job.state.data['begun']} goes on")
        if not job.state.is_done("owner"):
            job.state.forget_steps("end", "look")
        job.state.go_on()
        if job.state.is_done("end"):
            job.run.limit(QUESTION)
            job.hold(OWN_LOCK[job.project])
    else:
        begin_abort(job, "asked")
    code = abort_all(job)
    if code == 0:
        job.tell("The abort is done. Text for the users:", rules.back_text(job.domain))
    return code


def back(job):
    lost = job.options.rp_lost
    steps = lost_steps(job) if lost else back_steps(job)
    goes_on = other_command(job, lost)
    if not job.options.dry_run:
        job.run.limit(120)
        job.hold(OWN_LOCK[job.project])
        job.run.limit(QUESTION)
    need_code(job)
    if not goes_on:
        found = begin_lost(job) if lost else begin_back(job)
        before = job.state.data if job.state.is_open() else None
    if job.options.dry_run:
        show(job, steps)
        job.tell("Text for the users before the way back:", rules.closing_text(job.domain))
        return 0
    if goes_on:
        job.say(f"The way back of {job.state.data['begun']} goes on")
        if lost:
            job.state.forget_steps("away")
        elif job.domain == "demand" and not job.state.is_done("close") and job.owner_in_rp()["owner"] == "rp":
            job.state.forget_steps("pages", "drain", "compare")
        job.state.go_on()
    else:
        job.state.begin("back", before=before, **found)
    try:
        go_back(job, steps)
    except Failed as failure:
        return back_failed(job, failure, lost)
    job.state.end("done")
    if "closed_at" in job.state.facts:
        opened_at = rules.moment(job.state.data["steps"]["owner"]["ended"])
        spent = opened_at - rules.moment(job.state.facts["closed_at"])
        job.say(f"Closed time for the users: {rules.long(spent.total_seconds())}")
    job.tell("The way back is done. Text for the users:", rules.back_text(job.domain))
    if lost:
        job.say("RP still has its old owner record. Before a user opens RP again, do docs/rp-cut.md, section 7")
        if job.domain == "demand":
            job.say("That section saves the changes and the demand loads that Odoo did not get. Without it, the next load of RP refuses")
    else:
        job.say("The next nightly load must say: owner odoo, rows loaded from Odoo, and 0 differences on each page")
    if job.domain == "demand":
        job.say("Make a new Dry-run in Odoo before the next Apply: a Dry-run from before the cut does not know the rows of RP")
    return 0


def need_code(job):
    if job.domain not in rules.CODE:
        return
    name, again = rules.NAMES[job.domain], job.how("back", " --rp-lost" if job.options.rp_lost else "")
    old_image = "start the image from before the deletion with its upgrade"
    try:
        is_there = rules.has_code(job.domain, job.app.module(job.domain, rules.CODE[job.domain][0]))
    except (Wrong, ValueError) as error:
        raise Wrong(
            f"It is not known if this version of Odoo still has the code of {name}: {sentence(error)}. {UNCHANGED}."
            f" Correct the cause, then run {again}. When the code is not there any more, first {old_image}"
        ) from error
    if not is_there:
        raise Wrong(f"This version of Odoo does not have the code of {name} any more. {UNCHANGED}. First {old_image}, then run {again}")


def owned_by_rp(job):
    found = job.app.look(job.domain)
    if job.domain == "forecast":
        demand_first(job, found)
    if found["owner"] == "rp":
        return found
    text = f"The owner in Odoo is {found['owner'] or 'odoo'}. There is nothing to bring back"
    if found["guards"] or job.state.is_open():
        text += f". An older try is not at its end. Run {job.how('abort')}"
    raise Wrong(text)


def demand_first(job, found):
    name, lost = rules.NAMES["demand"], " --rp-lost" if job.options.rp_lost else ""
    if owner_of(found, "demand")["owner"] == "rp":
        first = f"sudo bash rp-cut.sh back --domain demand --project {job.project}{lost}"
        raise Wrong(f"RP owns {name} too, and it can own it only together with the forecasts. First run {first}")


def load_after_demand(job, odoo):
    name, rp = rules.NAMES["demand"], job.service.owner("demand")
    if rp["owner"] == "rp":
        raise Wrong(f"RP still says that it owns {name}, and Odoo has it back. First do docs/rp-cut.md, section 7")
    if not rp["since"] or rules.same_second(rp["since"], odoo["since"]):
        return
    report, since = job.report("last.json"), rules.moment(rp["since"], timezone.utc)
    if report.get("state") != "swapped" or since > rules.moment(report.get("taken"), timezone.utc):
        raise Wrong(f"{name} went back to Odoo at {rules.shown(since)}, and no good load ran after it. First run {job.kit('refresh')}")


def night_before(job):
    held = job.state
    if held.is_open() and "night" in held.facts and not held.is_done("timer-on"):
        return {"night": held.facts["night"]}
    return {}


def begin_back(job):
    job.run.limit(60)
    found = owned_by_rp(job)
    try:
        rp = job.service.owner(job.domain)
    except Wrong as error:
        raise Wrong(f"RP does not answer: {error}. When RP cannot start again, add --rp-lost") from error
    if job.domain == "forecast":
        load_after_demand(job, owner_of(found, "demand"))
    if rp["owner"] != "rp":
        raise Wrong(f"RP is not the owner in its own database. Run {job.how('abort')}")
    if not rules.same_second(rp["since"], found["since"]):
        raise Wrong(job.older_copy(rp, "back", " --rp-lost"))
    return night_before(job)


def end_of_rp(job):
    if (job.options.rp_dir / "rp-service.sh").is_file():
        return job.kit("stop")
    return f"sudo docker stop $(sudo docker ps --quiet --filter {calls.PROJECT_LABEL}{job.project})"


def begin_lost(job):
    for _ in range(3):
        try:
            rp = job.service.owner(job.domain)
        except Wrong as error:
            silence = str(error)
            job.run.rest(10)
            continue
        raise Wrong(
            f"RP answers, and its owner record says {rp['owner'] or 'odoo'}. Run {job.how('back')}."
            f" When the way back cannot use this RP, first run {job.kit('stop')}"
        )
    if job.service.answers(job.settings) == "401":
        raise Wrong(
            f"RP still answers its users, so it is not lost. Its owner record cannot be read: {silence}. Correct the cause, then run"
            f" {job.how('back')}. When the way back cannot use this RP, first run {end_of_rp(job)}"
        )
    found = owned_by_rp(job)
    held, last = job.state.data.get("facts", {}), found["feed"]
    if last and not rules.same_second(last["epoch"], found["since"]):
        last = None
    if job.domain == "seasons":
        job.say(f"RP sends no Season Events. Odoo has the events of the cut, {found['since']}. Later changes are lost")
    elif last:
        job.say(f"Odoo has the changes of RP up to batch {last['last_number']}, last report {last['reported_at']} UTC")
        job.say(f"At that time {last['waiting']} changes waited in RP and {last['refused']} were refused. They are lost")
    else:
        job.say("Odoo has no report of RP since the cut. Each change that a user made in RP is lost")
    highest = max(held.get("highest") or 0, found.get("number") or 0)
    return {"lost": True, "highest": highest, "feed": last, "since": found["since"], **night_before(job)}


def back_failed(job, failure, lost):
    cause, kept = f"{failure.step}: {failure}", False
    if not lost and not job.state.is_done("close"):
        job.run.limit(QUESTION)
        with suppress(Wrong):
            kept = job.moved()
        if kept:
            return reopen(job, cause)
    job.state.end("failed", cause)
    job.say(f"The way back stops at the step {failure.step}, and it is not complete")
    job.say(f"Correct the cause, then run {job.how('back', ' --rp-lost' if lost else '')}. It goes on at this step")
    if not lost:
        name_lost(job)
    return 1


def reopen(job, cause):
    try:
        if job.state.is_begun("pages"):
            job.run.limit(400)
            pages_back(job)
        job.run.limit(300)
        timer_on(job)
    except Wrong as error:
        job.state.end("failed", cause)
        job.say(f"RP is still the owner, and its pages did not come back: {error}")
        job.say(f"Run {job.kit('api start')}, and then {job.how('back')}")
        return 1
    before = job.state.data["before"]
    job.state.end("undone", cause)
    job.say("The way back did not take place. RP is still the owner, and the users work in RP")
    if before:
        job.state.file_away()
        job.state.put(before)
        job.say(f"The {before['command']} of {before['begun']} is not at its end. Go on with {job.how(before['command'])}")
    return 1


def release_with_worker(job):
    file = job.options.rp_dir / "beside.yml"
    if not file.is_file() or "  worker:" not in file.read_text().splitlines():
        raise Wrong(
            f"The RP service has the release {commit(job)[:12]}, which cannot own {rules.NAMES[job.domain]}: it has no worker."
            f" First run {job.kit('update')} with a later release"
        )


def key_points(job, wanted):
    held, name = job.state, rules.NAMES[job.domain]
    if held.is_open():
        raise Wrong(f"The command {held.command} of {held.data['begun']} is not at its end. First run {next_command(job)}")
    point_app(job)
    found = job.app.account(job.domain, wanted.name)
    if found.get("login") != wanted.login:
        raise Wrong(f"The App has no account {wanted.login} for {name}. It needs the release that can give a domain to RP")
    if not found["active"]:
        raise Wrong(f"The account {wanted.login} is not active in Odoo")
    kinds = {kind.strip() for kind in (found["kinds"] or "").split(",")}
    if not found["consumer"] or found["source"] != wanted.source or not wanted.kinds <= kinds:
        raise Wrong(f"The account {wanted.login} cannot send {name}: Odoo has the source {found['source']} and the kinds {found['kinds']} for it")
    release_with_worker(job)
    odoo, rp = job.look()["owner"], job.service.owner(job.domain)["owner"]
    if "rp" in (odoo, rp):
        raise Wrong(
            f"The owner of {name} is {odoo or 'odoo'} in Odoo and {rp or 'odoo'} in RP. RP sends with the present key, and a new key"
            f" is a change of a running system. To read if the present key works, run {job.kit('tool gateway')}."
            f" For a new key, first bring the domain back with {job.how('back')}"
        )
    job.service.prove_key("--dry-run")


def key_steps(wanted, secret=None):
    return [
        Step("odoo", f"a new key of {wanted.login} in Odoo", 700, lambda job: job.app.take_key(wanted.name, wanted.login, secret)),
        Step("rp", "the same key in the volume of RP", QUESTION, lambda job: job.service.save_key(wanted.login, secret)),
        Step("proof", "Odoo takes the saved key and refuses a wrong one", QUESTION, lambda job: job.service.prove_key()),
    ]


def key(job):
    wanted, is_dry = ACCOUNTS.get(job.domain), job.options.dry_run
    if not wanted:
        reason = "need no key: RP sends no report of them to Odoo" if job.domain == "seasons" else "uses the key of the domain forecast"
        raise Wrong(f"{rules.NAMES[job.domain]} {reason}. {UNCHANGED}")
    try:
        if not is_dry:
            job.hold(APP_LOCK.get(str(job.app.folder), OWN_LOCK[job.project]))
            with job.service.alone():
                pass
        key_points(job, wanted)
    except Wrong as error:
        raise type(error)(f"{sentence(error)}. No key was made. {UNCHANGED}") from error
    if is_dry:
        show(job, key_steps(wanted))
        return 0
    job.say(f"A new key of {wanted.login} goes into Odoo and into RP")
    found = None
    for step in key_steps(wanted, token_hex(KEY_BYTES)):
        job.left = f"{HALF_KEYS[step.name]}. Run {job.how('key')} again: it makes a new key on both sides, and nothing else is necessary"
        job.run.limit(step.seconds)
        try:
            found = step.work(job)
        except Exception as error:
            job.say(f"{step.name}: FAILED. {sentence(error) if isinstance(error, Wrong) else type(error).__name__}. {job.left}")
            return 1
    job.say(f"Odoo and RP have a new key. {found}")
    return 0


def status(job):
    held = job.state
    if held.data:
        kept = held.facts.get("owner_decision")
        text = f"{held.command} of {held.data['begun']}: {held.result}"
        job.say(text + (f", {held.data['cause']}" if held.data.get("cause") else ""))
        if kept:
            job.say(f"Owner decision of the cut: {kept}")
        for name, step in held.data["steps"].items():
            job.say(f"  {name:<10}{step['state']}, {step.get('ended') or step.get('started')}. {step.get('found') or ''}")
    else:
        job.say("no command ran yet")
    for title, look in (("Odoo", odoo_line), ("RP", rp_line), ("Check", check_line)):
        try:
            job.say(f"{title}: {look(job)}")
        except Wrong as error:
            job.say(f"{title}: {error}")
    if held.is_open():
        busy = not calls.is_free(calls.lock_file(own_lock(job.project)))
        job.say("The command runs now" if busy else f"The command is not at its end. Run {next_command(job)}")
    return 0


def odoo_line(job):
    found = job.app.look(job.domain)
    guard = f"on, {found['guards']} triggers" if found["guards"] else "off"
    return f"owner {found['owner'] or 'odoo'} since {found['since'] or 'the start'}, guard {guard}"


def rp_line(job):
    found = job.service.owner(job.domain)
    return f"owner {found['owner'] or 'odoo'} since {found['since'] or 'the start'}"


def check_line(job):
    path = job.folder / "check.json"
    if not path.exists():
        return "none"
    found = rules.read_json(path)
    age = rules.now() - rules.moment(found["time"])
    text = f"{found['result']}, {found['time']}, {rules.long(age.total_seconds())} old, for a cut at {found['at']}"
    if kept := found.get("owner_decision"):
        text += f", owner decision: {kept}"
    if found.get("used"):
        text += f", used by the cut of {found['used']}"
    return text + (". It is too old for a cut" if age > rules.CHECK_AGE else "")


def next_command(job):
    more = " --rp-lost" if job.state.facts.get("lost") else ""
    return job.how(job.state.command, more)


def own_lock(project):
    return f"perodua-rp-cut-{project}"


COMMANDS = {"key": key, "check": check, "cut": cut, "back": back, "abort": abort, "status": status}


def owner_decision(text):
    try:
        return rules.decision(text)
    except Wrong as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def parsed(arguments):
    parser = argparse.ArgumentParser(prog="rp-cut.sh", allow_abbrev=False)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--domain", required=True, choices=DOMAINS)
    parser.add_argument("--project", required=True, choices=PROJECTS)
    parser.add_argument("--dir", type=Path, default=Path("/opt/perodua-rp-cut"))
    parser.add_argument("--rp-dir", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--rights", type=Path)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--month", type=Path)
    parser.add_argument("--at")
    parser.add_argument("--owner-decision", type=owner_decision)
    parser.add_argument("--rp-lost", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args(arguments)
    options.rp_dir = options.rp_dir or Path("/opt") / options.project
    return options


def main(arguments=None):
    return serve(parsed(arguments), Job, COMMANDS, next_command, "rp-cut.sh")


def serve(options, make, commands, next_one, script):
    job = lock = None
    if options.command != "status":
        lock = calls.take(calls.lock_file(own_lock(options.project)))
        if lock is None:
            holder = calls.lock_file(own_lock(options.project)).read_text().strip()
            print(f"BUSY: another {script} runs for {options.project}. Nothing was changed.", file=sys.stderr)
            print(f"To stop it at a safe point: sudo kill -TERM {holder or 'PID'}", file=sys.stderr)
            return calls.BUSY
        os.ftruncate(lock, 0)
        os.pwrite(lock, f"{os.getpid()}\n".encode(), 0)
    try:
        job = make(options)
        job.run.listen()
        return commands[options.command](job)
    except Stopped as stopped:
        if job.state.result == "running" and job.state.data["pid"] == os.getpid():
            job.state.end("stopped")
            job.say(f"Stopped by a signal. Run {next_one(job)}: it goes on at the right step")
        else:
            job.say(f"Stopped by a signal. {job.left}")
        return 128 + stopped.number
    except Occupied as error:
        print(f"BUSY: {error}", file=sys.stderr)
        if job.state.is_open():
            print(f"The command {job.state.command} is not at its end. Run it again later: {next_one(job)}", file=sys.stderr)
        return calls.BUSY
    except Wrong as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        if job and job.state.is_open():
            print(f"The command {job.state.command} is not at its end. Run {next_one(job)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
