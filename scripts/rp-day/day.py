import argparse
import ast
import json
import os
import re
import shutil
import sys
from contextlib import suppress
from datetime import timedelta
from math import ceil
from pathlib import Path
from time import monotonic
from typing import NamedTuple

import calls
import cut
import rules
import state
from cut import STOPPED, Step
from rules import Wrong

HERE = Path(__file__).resolve().parent
PAGE_DAY, OWNER_DAY = re.compile(r"(A|OA|FA)([1-9][0-9]?)"), re.compile(r"B([1-9F])")
KINDS = ("A", "OA", "FA", "B")
FINANCE = 4.5
LAST_DAY = "B6"
FILES = ("rights", "backups", "compared", "names", "odoo-report", "chosen", "role-file", "made", "looked")
FOLDERS = ("receipts",)
WORDS = (
    "owner-decision",
    "sends",
    "power-range",
    "batch-range",
    "issuer",
    "passwords",
    "second-step",
    "contacts",
    "accept-settings",
    "closed",
    "door",
    "leave-out",
    "page",
)
OF_CHECK = ("check", "go")
RANGES = {"power-range": "RP_POWER_RANGE", "batch-range": "RP_BATCH_RANGE"}
SERVICES = {False: ("changes",), True: ("changes", "jobs", "timed")}
NEEDED_BY = {"changes": ("pages", "rp"), "jobs": ("rp",), "timed": ("rp",)}
PEOPLE = "wom_people"
TYPED_DAY = "B1"
LEFT_OUT, FOLLOWS = "off", "skipped"
SHOWN = re.compile(r"^(Worker|Changes|Jobs|Timed|People|WOM|WOM key|Numbers):.*$", re.MULTILINE)
WAITS = 5
BUSY_TRIES, BUSY_REST = 30, 10
AROUND_LOAD = 600
DAY_SECONDS = 90 * 60
START_AHEAD = timedelta(hours=12)
RIGHTS = "/reports/day-files/rights.json"
REPORTS = Path("/reports")
RIGHTS_SECONDS = 1800
SHELL_SECONDS = 1800
DUMP_SECONDS = 3600
ANSWER = "answer.json"
CARRIED = ("night", "started")
SAID = re.compile(r"^(go|back) \S+ of \S+: (\w+)", re.MULTILINE)
ENDED, NOT_DONE = "done", "undone"
BACK = re.compile(r"RP_BACK_STEP=(\S+) RP_BACK_FILE=(\S+)")
SERIES = re.compile(r"_perodua_take_back\((\[.*\])\), then env\.cr\.commit\(\)")
TAKE_BACK = """
import json, os
with open(os.environ["RP_BACK_FILE"], encoding="utf-8") as file:
    rows = json.load(file)
env["perodua.number.block"]._perodua_take_back(rows)
env.cr.commit()
with open(os.environ["RP_BACK_REPORT"], "w", encoding="utf-8") as file:
    json.dump({"series": len(rows)}, file)
"""
SOURCES = (
    "import json, sys; from importlib.util import find_spec; from pathlib import Path;"
    " print(json.dumps({name: Path(find_spec('tools.odoo_exit.' + name).origin).read_text() for name in sys.argv[1:]}))"
)


class Refused(Wrong):
    pass


def order(name):
    if found := PAGE_DAY.fullmatch(name):
        return KINDS.index(found[1]), int(found[2])
    found = OWNER_DAY.fullmatch(name)
    return KINDS.index("B"), FINANCE if found[1] == "F" else int(found[1])


class Day(cut.Job):
    def __init__(self, options):
        super().__init__(options)
        self.names = options.days
        self.is_owner = bool(self.names) and bool(OWNER_DAY.fullmatch(self.names[0]))
        self.is_last = self.names == [LAST_DAY]
        self.given, self.made, self.more = {}, {}, list(options.more)
        self.check_seconds = None
        self.busy_seconds = DAY_SECONDS

    def how(self, command, more=""):
        if command == "key":
            return f"sudo bash rp-cut.sh key --domain forecast --project {self.project}"
        apply = " --apply" if command in ("go", "back", "abort") else ""
        return f"sudo bash rp-day.sh {command} {' '.join(self.names)} --project {self.project}{apply}{more}"

    def limit_of_program(self, is_applied):
        return (2 * int(self.settings["RP_REFRESH_LIMIT"]) + 60) * 60 + 300 if is_applied else self.limit_of_load()

    def words(self):
        found = {"address": self.address}
        if self.is_owner and self.command in OF_CHECK:
            found |= {name: self.settings[key] for name, key in RANGES.items() if self.settings.get(key)}
        found |= {**self.given, **self.made}
        return [f"--{name}={value}" for name, value in found.items()] + self.more

    def program(self, command, *more, is_applied=False, is_shown=True, names=None):
        words = [command, *(self.names if names is None else names), *(["--apply"] if is_applied else []), *more]
        for _ in range(BUSY_TRIES):
            answer = self.service.day(words, self.limit_of_program(is_applied), held=is_applied)
            if answer.code != calls.BUSY:
                break
            self.run.rest(BUSY_REST)
        else:
            raise calls.Occupied(answer.last())
        if is_shown:
            for line in (answer.out + answer.err).splitlines():
                if line.strip() and not line.startswith(calls.NOISE):
                    self.say(line)
        return answer

    def lend(self, path, name):
        answer = self.service.good("day-file", "tool", "day-file", f"{self.domain}/{name}", Path(path).resolve())
        return answer.out.strip().rpartition("\n")[2]

    def from_image(self, *words):
        image = rules.read_pairs(self.options.rp_dir / "release.env").get("RP_REFRESH_IMAGE")
        if not image:
            raise Wrong(f"{self.options.rp_dir / 'release.env'} names no refresh image")
        call = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--entrypoint", "python", image, *words]
        answer = self.run("image-text", call, calls.QUICK)
        if answer.code or not answer.out.strip():
            raise Wrong(f"The refresh image gave no script for Odoo: {answer.last()}")
        return answer.out

    def sources(self, *names):
        return json.loads(self.from_image("-c", SOURCES, *names))

    def in_odoo(self, action, program, places, seconds, files=None, **words):
        given = {
            "database": self.database,
            "program": program,
            "files": files or {},
            "places": places,
            "words": words,
            "answer": ANSWER,
        }
        text = f"GIVEN = {given!r}\n{(HERE / 'odoo_run.py').read_text()}"
        return self.app.send(text, ("bash", "-c", calls.SHELL), seconds, action=action)["text"]

    def keep(self, name, text):
        path = self.folder / name
        path.unlink(missing_ok=True)
        path.touch(mode=0o600)
        path.write_text(text)
        return path


class Said(NamedTuple):
    line: str
    command: str
    result: str


def said(job):
    answer = job.program("status", is_shown=False)
    if answer.code:
        raise Wrong(f"The program of the day does not say its state: {answer.last()}")
    found = SAID.search(answer.out)
    return Said(*found.group(0, 1, 2)) if found else Said("", "", "")


def is_ended(job, command):
    found = said(job)
    return (found.command, found.result) == (command, ENDED) and found.line != job.state.facts.get("said")


def is_in_rp(job):
    try:
        found = said(job)
    except Wrong as error:
        job.say(f"{error}. So the day stays open")
        return True
    if found.command != "go" or found.result == NOT_DONE:
        return False
    return found.result != ENDED or found.line != job.state.facts.get("said")


def last_line(answer):
    lines = [line for line in answer.out.splitlines() if line.strip()]
    return lines[-1] if lines else answer.last()


def code_of(answer):
    return answer.code if answer.code in (0, calls.USAGE, STOPPED, WAITS) else 1


def take_options(job, held):
    job.given = dict(held or {})
    for name in WORDS:
        if value := getattr(job.options, name.replace("-", "_")):
            job.given[name] = value
    for name in (*FILES, *FOLDERS):
        if path := getattr(job.options, name.replace("-", "_")):
            job.given[name] = job.lend(path, name + (Path(path).suffix if name in FILES else ""))


def of_check(job):
    path = job.folder / "check.json"
    if not path.exists():
        return {}
    found = rules.read_json(path)
    is_new = rules.now() - rules.moment(found["time"]) <= rules.CHECK_AGE
    return found["given"] if found["result"] == "GO" and is_new else {}


def last_load(job):
    for name in ("last.json", "last.good.json"):
        with suppress(Wrong):
            if (found := job.report(name)).get("state") == "swapped":
                return found
    raise Wrong(f"There is no report of a good load. Run {job.kit('refresh')}")


def point_sets(job):
    if left := job.settings.get("RP_REFRESH_WITHOUT"):
        raise Wrong(
            f"RP_REFRESH_WITHOUT={left} leaves page sets out, and a day needs all of them. Put RP_REFRESH_WITHOUT= into a file,"
            f" run {job.kit('update --config FILE')} and then {job.kit('refresh')}"
        )
    found = (last_load(job).get("documents") or {}).get("domains") or {}
    if not found:
        raise Wrong(f"The last load does not name its page sets. Run {job.kit('refresh')}")
    states = {name: entry.get("state") for name, entry in found.items()}
    if LEFT_OUT in states.values():
        absent = [name for name, one in states.items() if one in (LEFT_OUT, FOLLOWS)]
        raise Wrong(f"The last load left the page sets {' '.join(absent)} out, and a day needs all of them. Run {job.kit('refresh')}")
    return f"the last load left out none of its {len(found)} page sets"


def point_services(job):
    names = (*SERVICES[job.is_owner], *([PEOPLE] if job.is_last else []))
    if job.is_owner and not job.settings.get("RP_WOM_ENDPOINT"):
        raise Wrong(f"RP_WOM_ENDPOINT is empty. Put it into a file, run {job.kit('update --config FILE')} and then {job.kit('wom-key')}")
    return job.service.background("on", *names, "--dry-run", seconds=calls.QUICK).last()


def point_targets(job):
    answer = job.service.targets(job.names[0])
    if answer.code:
        raise Wrong(" ".join(line for line in (answer.out + answer.err).splitlines() if line.strip()))
    return answer.last()


def point_room(job):
    need = job.app.size()
    free = shutil.disk_usage(job.folder).free
    text = f"{free // rules.MEGABYTE} MB free for the backup of Odoo, which has {need // rules.MEGABYTE} MB or less"
    if free < need:
        raise Wrong(f"{text}. Free some space on the disk of {job.folder}")
    return text


def point_rights(job):
    if "rights" in job.given:
        return "the report is there"
    program = job.from_image("-m", "tools.odoo_exit.page_rights", "--script")
    text = job.in_odoo("rights", program, {"RP_RIGHTS_FILE": ANSWER}, RIGHTS_SECONDS)
    path = job.keep("rights-odoo.json", text)
    try:
        answer = job.service.good("rights", "tool", "rights", path, seconds=900, fine=(0, calls.DIFFERENT))
    finally:
        path.unlink(missing_ok=True)
    if answer.code:
        raise Wrong(f"The rights of Odoo and RP are different: read {job.options.rp_dir}{RIGHTS}")
    job.given["rights"] = RIGHTS
    return "Odoo and RP give the same rights"


def point_day(job):
    begun = monotonic()
    answer = job.program("check", *job.words())
    job.check_seconds = monotonic() - begun
    if answer.code:
        raise Wrong(f"The program of the day ended with {answer.code}: {last_line(answer)}")
    return f"the program of the day says GO after {rules.long(job.check_seconds)}"


def points(job, is_check):
    found = [("state", cut.point_state)] if is_check else []
    found += [("service", cut.point_service), ("worker", cut.point_worker), ("sets", point_sets), ("services", point_services)]
    if job.is_owner:
        found += [("targets", point_targets), ("backups", cut.point_backups), ("room", point_room)]
    found += [("disk", cut.point_disk), ("memory", cut.point_memory), ("night", cut.point_night), ("roll", cut.point_roll)]
    return [*found, ("rights", point_rights), *([("day", point_day)] if is_check else [])]


def load_seconds(job):
    try:
        steps = job.report("last.json")["steps"]
        begun = rules.moment(steps[0]["time"]) - timedelta(seconds=steps[0].get("seconds") or 0)
        return (rules.moment(steps[-1]["time"]) - begun).total_seconds()
    except (Wrong, LookupError):
        return int(job.settings["RP_REFRESH_LIMIT"]) * 60


def rounded(seconds):
    return ceil(seconds * rules.RESERVE / 60 / rules.ROUND_MINUTES) * rules.ROUND_MINUTES


def parts(job):
    job.run.limit(calls.QUICK)
    text = job.program("days", is_shown=False, names=()).out
    found = [re.search(rf"^{name}\s+\w+\s+(.+?)\. Domains:", text, re.MULTILINE) for name in job.names]
    return "; ".join(one[1] if one else name for one, name in zip(found, job.names, strict=True))


def before_text(job, what, minutes):
    start = f"{job.at:%H:%M}"
    if not job.is_owner:
        return (
            f"After {start} the menu opens these pages in RP: {what}.\n"
            "Nothing is closed. Save your work before that time. When the menu opens the new page, close the old one."
        )
    end = job.at + timedelta(minutes=rounded(job.check_seconds or 0) + minutes)
    return (
        f"These pages take no change for about {minutes} minutes between {start} and {end:%H:%M}: {what}.\n"
        f"Save your work before {start}. The menu and the pages stay the same. All other pages stay open.\n"
        "A message tells you when the work can go on."
    )


def after_text(job, what):
    if not job.is_owner:
        return (
            f"The menu opens these pages in RP now: {what}. The address is {job.address}/app/\n"
            "Close the old page if you still have it open."
        )
    return f"These pages take changes again: {what}.\nLoad an open page again before you work in it."


def closing_text(job, what):
    if not job.is_owner:
        return f"The menu opens these pages in Odoo again in some minutes: {what}. Save your work now."
    return f"These pages take no change for some minutes: {what}. Save your work now."


def back_text(job, what):
    if not job.is_owner:
        return f"The menu opens these pages in Odoo again: {what}. Close the page of RP if you still have it open."
    text = f"These pages take changes again: {what}.\nLoad an open page again before you work in it."
    if TYPED_DAY in job.names and job.command == "back":
        text += "\nValues that you typed in an MVP in RP are not on these pages. Ask for the list, and enter them again."
    return text


def check(job):
    begun = rules.now()
    job.at = rules.planned(job.options.at, begun)
    take_options(job, {})
    job.say(f"check for a start at {rules.shown(job.at)}")
    found = cut.judge(job, points(job, is_check=True))
    wrong, what = cut.stops(found), parts(job)
    minutes = rounded(load_seconds(job) + AROUND_LOAD) if job.is_owner else 0
    if not job.options.dry_run:
        evidence = {
            "schema": cut.CHECKS,
            "result": "STOP" if wrong else "GO",
            "time": rules.shown(begun),
            "at": rules.shown(job.at),
            "points": found,
            "given": job.given,
            "closed_minutes": minutes,
            "commit": cut.commit(job),
        }
        state.write(job.folder / "check.json", evidence)
    if wrong:
        job.say(f"Result: STOP. These points are not ready: {', '.join(wrong)}")
        return STOPPED
    job.say(f"Result: GO. {f'Closed time for the users: about {minutes} minutes' if minutes else 'No page is closed'}")
    job.tell("Text for the users, one hour before the start:", before_text(job, what, minutes))
    job.say(f"Next: {job.how('go', f' --at {job.at:%H:%M}')}. It uses the options of this check for 12 hours")
    return 0


def is_on(job, name):
    return job.settings.get(f"RP_{name.upper()}") == "on"


def joined(first, more):
    return [*dict.fromkeys([*(first or ()), *more])]


def note_started(job, names):
    facts = job.state.facts
    job.state.note(started=joined(facts.get("started"), names), fresh=joined(facts.get("fresh"), names))


def services_on(job):
    wanted = SERVICES[job.is_owner]
    note_started(job, [name for name in wanted if not is_on(job, name)])
    return job.service.background("on", *wanted).last()


def people_on(job):
    note_started(job, [name for name in (PEOPLE,) if not is_on(job, name)])
    return f"RP sends the users to WOM. {job.service.background('on', PEOPLE).last()}"


def people_off(job):
    job.service.background("off", PEOPLE)
    job.state.note(started=[name for name in job.state.facts.get("started", ()) if name != PEOPLE])
    return "RP sends no user to WOM"


def services_off(job):
    facts = job.state.facts
    names = facts.get("fresh") or []
    if names:
        job.service.background("off", *names)
        job.state.note(started=[name for name in facts.get("started") or () if name not in names], fresh=[])
    return f"stopped: {', '.join(names) or 'none, this go started none'}"


def of_rp(job):
    rows = [json.loads(line) for line in job.program("open", is_shown=False, names=()).out.splitlines() if line.startswith("{")]
    if not rows:
        raise Wrong("The program of the day does not say which documents are open")
    return sum(sum(row["of_rp"].values()) for row in rows if row.get("of_rp"))


def services_after_back(job):
    names = job.state.facts.get("started") or []
    if not names:
        return "this day started no container"
    owners = {name: row.get("owner") for name, row in job.service.question("owner").items() if name not in cut.DOMAINS}
    stay = [name for name in names if {*owners.values()} & {*NEEDED_BY[name]}]
    text = "another day needs them"
    if job.is_owner and (count := of_rp(job)):
        stay, text = names, f"RP finishes {count} documents of its own"
    if stop := [name for name in names if name not in stay]:
        job.service.background("off", *stop)
        job.state.note(started=stay)
    found = f"stopped: {', '.join(stop) or 'none'}"
    if not stay:
        return found
    later = job.kit("background off " + " ".join(stay))
    return f"{found}. {', '.join(stay)} stay on: {text}. To stop them later: {later}"


def night_on(job):
    if job.is_last and job.command == "back":
        job.service.timer("on", "refresh")
        return "on"
    return cut.timer_on(job)


def both_backups(job, _):
    folder = job.folder / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    taken = rules.now()
    file = folder / f"{job.database}-{taken:%Y%m%d-%H%M%S}.dump"
    job.app.dump(file, DUMP_SECONDS)
    job.state.note(odoo_backup=str(file))
    begun = rules.now()
    job.say(f"The backup of Odoo is {file} ({file.stat().st_size} bytes). {cut.backup(job)}")
    copy = job.options.rp_dir / "backups" / job.state.facts["rp_backup"]
    lines = {
        "ODOO_NAME": file.name,
        "ODOO_SIZE": file.stat().st_size,
        "ODOO_TIME": taken.isoformat(timespec="seconds"),
        "RP_NAME": f"{calls.RP_DATABASE} in {copy.name}",
        "RP_SIZE": copy.stat().st_size,
        "RP_TIME": begun.isoformat(timespec="seconds"),
    }
    path = job.keep("backups.txt", "".join(f"{name}={value}\n" for name, value in lines.items()))
    return {"backups": job.lend(path, "backups.txt")}


def path_of_report(job, name):
    place = Path(name)
    if not place.is_relative_to(REPORTS) or ".." in place.parts:
        raise Wrong(f"The program of the day names the file {name}, which is not in {REPORTS}")
    return job.options.rp_dir / "reports" / place.relative_to(REPORTS)


def file_of_program(job, name):
    path = path_of_report(job, name)
    try:
        return path.read_text()
    except OSError as error:
        raise Wrong(f"Cannot read {path}: {error.strerror}") from error


def step_in_odoo(job, said):
    step, file = BACK.search(said).groups()
    places = {"RP_BACK_FILE": "given.json", "RP_BACK_REPORT": ANSWER}
    program, files = job.sources("odoo_back")["odoo_back"], {"given.json": file_of_program(job, file)}
    text = job.in_odoo("back", program, places, SHELL_SECONDS, files, RP_BACK_STEP=step, RP_BACK_APPLY="yes")
    return {"odoo-report": job.lend(job.keep("odoo-report.json", text), f"{step}.json")}


def series_in_odoo(job, said):
    rows = ast.literal_eval(SERIES.search(said)[1])
    places = {"RP_BACK_FILE": "given.json", "RP_BACK_REPORT": ANSWER}
    job.in_odoo("series", TAKE_BACK, places, SHELL_SECONDS, {"given.json": json.dumps(rows)})
    return {}


def names_in_odoo(job, _):
    found = job.sources("odoo_audit", "odoo_rights")
    files = {"tools/odoo_exit/odoo_rights.py": found["odoo_rights"]}
    text = job.in_odoo("names", found["odoo_audit"], {"RP_RIGHTS_FILE": ANSWER}, SHELL_SECONDS, files)
    return {"names": job.lend(job.keep("names.json", text), "names.json")}


def roles_in_odoo(job, _):
    program = job.from_image("-m", "tools.odoo_exit.role_rights", "--script")
    text = job.in_odoo("roles", program, {"RP_RIGHTS_FILE": ANSWER}, SHELL_SECONDS)
    return {"role-file": job.lend(job.keep("role-file.json", text), "role-file.json")}


SERVED = (
    (re.compile(r"--backups FILE"), "the backup of both databases", both_backups),
    (BACK, "the step in the shell of Odoo", step_in_odoo),
    (SERIES, "the number series in the shell of Odoo", series_in_odoo),
    (re.compile(r"--names FILE"), "the names of the audit history from the shell of Odoo", names_in_odoo),
    (re.compile(r"--role-file FILE"), "the rights of the roles from the shell of Odoo", roles_in_odoo),
)


def run_day(job):
    seen = set()
    if job.state.data["steps"]["day"]["tries"] > 1 and is_ended(job, job.command):
        return "the program of the day came to its end before"
    while True:
        answer = job.program(job.command, *job.words(), is_applied=True)
        said = last_line(answer)
        if answer.code == 0:
            return said
        if answer.code != WAITS:
            kind = Refused if answer.code == STOPPED else Wrong
            raise kind(f"The program of the day ended with {answer.code}: {answer.last()}")
        found = next((one for one in SERVED if one[0].search(said)), None)
        if not found or said in seen:
            raise cut.Pause(said)
        seen.add(said)
        begun = monotonic()
        job.say(f"This script does {found[1]} now")
        job.made |= found[2](job, said)
        job.say(f"This script did {found[1]} after {rules.long(monotonic() - begun)}")


def end_day(job):
    answer = job.program("abort", is_applied=True)
    if answer.code == STOPPED:
        if is_in_rp(job):
            raise Wrong(f"RP has the day {job.domain} already: {answer.last()}")
        return "no day was open in RP"
    if answer.code:
        raise Wrong(f"The program of the day ended with {answer.code}: {answer.last()}")
    return last_line(answer)


def plans_kept(job):
    facts = job.state.facts
    found = job.service.typed_plans(*([facts["typed_digest"]] if facts.get("typed_digest") else []))
    if found["absent"]:
        job.say(f"WARNING: this release of RP has no table {', '.join(found['absent'])}. Values of an MVP in another table are not in the file")
    if not found["file"]:
        return f"no value changed after the file {facts['typed'][-1]}"
    file = path_of_report(job, found["file"])
    if not file.is_file() or not file.stat().st_size:
        raise Wrong(f"The file {file} is not there")
    job.state.note(typed=[*(facts.get("typed") or ()), str(file)], typed_digest=found["digest"])
    return f"{file} has the {found['rows']} rows of the MVPs of RP, and each of them was read again"


def go_steps(job):
    limit = 2 * job.limit_of_program(is_applied=True) + 2 * DUMP_SECONDS
    night = Step("timer-on", "the nightly load is as before", 300, night_on)
    return [
        Step("services", f"{', '.join(SERVICES[job.is_owner])} run", 1200, services_on),
        Step("timer-off", "the nightly load is off", 3600, cut.timer_off),
        Step("day", f"the day {job.domain} is done", limit, run_day),
        *([Step("people", f"{PEOPLE} runs, and the nightly load stays off", 1200, people_on)] if job.is_last else [night]),
        *([Step("backup", "a new backup of RP", 3600, cut.backup)] if job.is_owner else []),
        Step("alarms", "the timer of the alarms is on", 300, cut.alarms_on),
    ]


def abort_steps(job, is_ended=False):
    day = Step("day", "the day is not open any more", 3600, end_day)
    return [
        *([] if is_ended else [day]),
        Step("services", "the containers that this day started are off", 600, services_off),
        Step("timer-on", "the nightly load is as before", 300, night_on),
    ]


def back_steps(job):
    limit = job.limit_of_program(is_applied=True) + 4 * SHELL_SECONDS
    has_plans = TYPED_DAY in job.names
    return [
        *([Step("typed", "a file with the values that users typed in the MVPs of RP", 2400, plans_kept)] if has_plans else []),
        *([Step("people", f"{PEOPLE} is off", 600, people_off)] if job.is_last else []),
        Step("timer-off", "the nightly load is off", 3600, cut.timer_off),
        Step("day", f"the way back of {job.domain} is done", limit, run_day),
        *([Step("typed-new", "the values that users typed after the first file are in a file too", 2400, plans_kept)] if has_plans else []),
        *([] if "page" in job.given else [Step("services", "only the containers that are necessary run", 1200, services_after_back)]),
        Step("timer-on", "the nightly load is on" if job.is_last else "the nightly load is as before", 300, night_on),
        *([Step("backup", "a new backup of RP", 3600, cut.backup)] if job.is_owner else []),
    ]


def next_command(job):
    return job.how(job.state.command)


def other_command(job):
    held = job.state
    if not held.is_open():
        return False
    if held.command == job.command:
        return True
    if held.command == "go" and job.command in ("abort", "back"):
        return False
    raise Wrong(f"The command {held.command} of {held.data['begun']} is not at its end. Run {next_command(job)}")


def carried(job):
    held = job.state
    if not held.data:
        return {}
    found = {name: held.facts[name] for name in CARRIED if name in held.facts}
    if held.is_done("timer-on"):
        found.pop("night", None)
    return found


def hold_rolls(job):
    job.run.limit(300)
    for name in calls.ROLL_LOCKS:
        job.hold(name)


def wait_for_start(job):
    now = rules.now()
    at = rules.planned(job.options.at, now - rules.START_LATE)
    if at - now > START_AHEAD:
        raise Wrong(f"The start time {job.options.at} is over, or it is more than 12 hours away. {cut.UNCHANGED}")
    if now < at:
        job.say(f"The users know the start time {at:%H:%M}. The day waits for it")
    while (left := (at - rules.now()).total_seconds()) > 0:
        job.run.rest(min(left, 30))


def go(job):
    goes_on = other_command(job)
    take_options(job, job.state.facts["given"] if goes_on else of_check(job))
    if not job.options.apply:
        wrong = [] if goes_on else cut.stops(cut.judge(job, points(job, is_check=False)))
        cut.show(job, go_steps(job))
        return code_of(job.program("go", *job.words())) or (STOPPED if wrong else 0)
    if goes_on:
        job.say(f"The go of {job.state.data['begun']} goes on")
        hold_rolls(job)
        job.state.go_on()
        job.state.note(given=job.given)
    else:
        begun = said(job)
        if job.is_owner and (begun.command, begun.result) == ("go", ENDED):
            raise Wrong(f"The day {job.domain} is done: RP owns its data. {cut.UNCHANGED}. To bring it back: {job.how('back')}")
        if job.options.at:
            wait_for_start(job)
        job.at = rules.now()
        if wrong := cut.stops(cut.judge(job, points(job, is_check=False))):
            job.say(f"The day does not start. These points are not ready: {', '.join(wrong)}. {cut.UNCHANGED}")
            return STOPPED
        hold_rolls(job)
        before = carried(job)
        job.state.begin("go", given=job.given, said=begun.line, started=before.get("started") or [])
    try:
        cut.go(job, go_steps(job))
    except cut.Pause as pause:
        return paused(job, pause)
    except cut.Failed as failure:
        return go_failed(job, failure)
    job.state.end("done")
    job.tell("The day is done. Text for the users:", after_text(job, parts(job)))
    if job.is_last:
        job.say("This script does not start the sign-in site of RP and sign_out_sender: docs/rp-days.md, section 6")
    return 0


def paused(job, pause):
    job.state.end("stopped", str(pause))
    job.say(f"A person does this: {pause}")
    job.say(f"Then run {job.how(job.command)}, with the option that the line above names")
    return WAITS


def is_open_in_rp(job):
    if not job.state.is_begun("day"):
        return False
    job.run.limit(job.limit_of_load())
    return is_in_rp(job)


def go_failed(job, failure):
    cause = f"{failure.step}: {failure}"
    is_done = job.state.is_done("day")
    if is_done or is_open_in_rp(job):
        job.state.end("failed", cause)
        job.say(f"The day stops at the step {failure.step}. Correct the cause, then go on with {job.how('go')}")
        if not is_done:
            job.say(f"To bring everything back: {job.how('abort')}. When RP owns the domains already: {job.how('back')}")
        return 1
    job.say("The day did not take place, and Odoo works as before. The containers and the nightly load go back by themselves")
    begin_abort(job, cause)
    run_abort(job, abort_steps(job, is_ended=True))
    return STOPPED if isinstance(failure.__cause__, Refused) else 1


def begin_abort(job, cause):
    held = {**job.state.data, "before": None} if job.state.data else None
    is_go = job.state.is_open() and job.state.command == "go"
    more = {name: job.state.facts[name] for name in ("fresh", "said") if is_go and name in job.state.facts}
    job.state.begin("abort", cause=cause, before=held, **carried(job), **more)


def run_abort(job, steps):
    cause = job.state.data["cause"]
    try:
        cut.go(job, steps)
    except cut.Failed as failure:
        if failure.step == "day":
            job.state.put(job.state.data["before"])
            job.say(f"Nothing went back. Go on with {job.how('go')}. When RP owns the domains already: {job.how('back')}")
            return 1
        job.state.end("failed", cause)
        job.say(f"The abort stops at the step {failure.step}. Correct the cause, then run {job.how('abort')}")
        return 1
    job.state.end("done", cause)
    job.tell("Nothing changed for the users. Text for them:", back_text(job, parts(job)))
    return 0


def refuse_ended(job):
    held = job.state
    if held.is_open() and held.command == "go" and (held.is_done("day") or is_ended(job, "go")):
        raise Wrong(
            f"RP has the day {job.domain} already, and abort cannot end it. {cut.UNCHANGED}."
            f" Go on with {job.how('go')}, or bring it back with {job.how('back')}"
        )


def abort(job):
    goes_on = other_command(job)
    refuse_ended(job)
    if not job.options.apply:
        cut.show(job, abort_steps(job))
        return code_of(job.program("abort"))
    if not job.state.is_open() and job.program("abort", is_shown=False).code == STOPPED:
        raise Wrong(f"No day {job.domain} is open. {cut.UNCHANGED}")
    hold_rolls(job)
    if goes_on:
        job.say(f"The abort of {job.state.data['begun']} goes on")
        job.state.go_on()
    else:
        begin_abort(job, "asked")
    return run_abort(job, abort_steps(job))


def back(job):
    goes_on = other_command(job)
    take_options(job, job.state.facts["given"] if goes_on else {})
    if not job.options.apply:
        cut.show(job, back_steps(job))
        answer = job.program("back", *job.words())
        job.tell("Text for the users before the way back:", closing_text(job, parts(job)))
        return code_of(answer)
    if goes_on:
        job.say(f"The way back of {job.state.data['begun']} goes on")
        hold_rolls(job)
        job.state.go_on()
        job.state.note(given=job.given)
    else:
        first = [("service", cut.point_service), ("worker", cut.point_worker), ("roll", cut.point_roll)]
        if wrong := cut.stops(cut.judge(job, first)):
            job.say(f"The way back does not start. These points are not ready: {', '.join(wrong)}. {cut.UNCHANGED}")
            return STOPPED
        answer = job.program("back", *job.words())
        if answer.code:
            job.say(f"The way back does not start. {cut.UNCHANGED}")
            return code_of(answer)
        hold_rolls(job)
        job.state.begin("back", given=job.given, said=said(job).line, **carried(job))
    try:
        cut.go(job, back_steps(job))
    except cut.Pause as pause:
        return paused(job, pause)
    except cut.Failed as failure:
        job.state.end("failed", f"{failure.step}: {failure}")
        job.say(f"The way back stops at the step {failure.step}. Correct the cause, then go on with {job.how('back')}")
        return 1
    job.state.end("done")
    if files := job.state.facts.get("typed"):
        job.say(f"Values that users typed in the MVPs of RP are not in Odoo. They are in: {', '.join(files)}")
    job.tell("The way back is done. Text for the users:", back_text(job, parts(job)))
    return 0


def status(job):
    held = job.state
    if held.data:
        text = f"{held.command} of {held.data['begun']}: {held.result}"
        job.say(text + (f", {held.data['cause']}" if held.data.get("cause") else ""))
        for name, step in held.data["steps"].items():
            job.say(f"  {name:<10}{step['state']}, {step.get('ended') or step.get('started')}. {step.get('found') or ''}")
    else:
        job.say("no command ran yet")
    if not calls.is_free(calls.lock_file(cut.own_lock(job.project))):
        job.say("A command of rp-day.sh or rp-cut.sh runs now. The last lines of the program of the day:")
        for line in progress(job):
            job.say(f"  {line}")
        return 0
    job.program("status")
    for found in SHOWN.finditer(job.service.status()):
        job.say(found[0])
    if held.is_open():
        job.say(f"The command is not at its end. Run {next_command(job)}")
    return 0


def progress(job):
    path = job.folder / "calls" / "day.out"
    return path.read_text(errors="replace").splitlines()[-5:] if path.exists() else []


def tell_days(job):
    answer = job.program(job.command, is_shown=False)
    job.show((answer.out if answer.out.strip() else answer.err).rstrip())
    return code_of(answer)


COMMANDS = {
    "days": tell_days,
    "check": check,
    "go": go,
    "back": back,
    "abort": abort,
    "status": status,
    "open": tell_days,
}


def days(parser, options):
    names = [*dict.fromkeys(options.day)]
    if wrong := [name for name in names if not PAGE_DAY.fullmatch(name) and not OWNER_DAY.fullmatch(name)]:
        parser.error(f"{wrong[0]} is not the name of a day, such as A1, OA2, FA1 or B1")
    if options.command == "days" and names:
        parser.error("days needs no day")
    if options.command not in ("days", "open"):
        if not names:
            parser.error(f"{options.command} needs a day")
        if len(names) > 1 and any(map(OWNER_DAY.fullmatch, names)):
            parser.error("Only page days go together. An owner day goes alone")
    return sorted(names, key=order)


def words(text):
    if not text.strip() or not text.isprintable():
        raise argparse.ArgumentTypeError("The words need one line of text")
    return text


def check_options(parser, options):
    command, writes = options.command, ("go", "back", "abort")
    if any(word.startswith("--ap") and "--apply".startswith(word.partition("=")[0]) for word in options.more):
        parser.error("Give --apply before the words --")
    if options.apply and command not in writes:
        parser.error(f"{command} changes nothing: leave out --apply")
    if options.apply and options.dry_run:
        parser.error("Give --apply or --dry-run, not both")
    if options.dry_run and command not in ("check", *writes):
        parser.error(f"{command} changes nothing: leave out --dry-run")
    if options.at and command not in OF_CHECK:
        parser.error("--at belongs to check and go")
    given = [name for name in (*WORDS, *FILES, *FOLDERS) if getattr(options, name.replace("-", "_"))]
    if (given or options.more) and command not in (*OF_CHECK, "back"):
        parser.error(f"{command} takes no option of the day")


def parsed(arguments):
    arguments = list(arguments)
    place = arguments.index("--") if "--" in arguments else len(arguments)
    parser = argparse.ArgumentParser(prog="rp-day.sh", allow_abbrev=False)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("day", nargs="*")
    parser.add_argument("--project", required=True, choices=cut.PROJECTS)
    parser.add_argument("--dir", type=Path, default=Path("/opt/perodua-rp-day"))
    parser.add_argument("--rp-dir", type=Path)
    parser.add_argument("--at")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    for name in WORDS:
        parser.add_argument(f"--{name}", type=words)
    for name in (*FILES, *FOLDERS):
        parser.add_argument(f"--{name}", type=Path)
    options = parser.parse_intermixed_args(arguments[:place])
    options.more = arguments[place + 1 :]
    options.days = days(parser, options)
    check_options(parser, options)
    options.domain = "+".join(options.days) or "all"
    options.rp_dir = options.rp_dir or Path("/opt") / options.project
    options.config = None
    options.dry_run = options.dry_run or options.command in ("go", "back", "abort") and not options.apply
    return options


def main(arguments=None):
    os.umask(0o077)
    options = parsed(sys.argv[1:] if arguments is None else arguments)
    return cut.serve(options, Day, COMMANDS, next_command, "rp-day.sh or rp-cut.sh")


if __name__ == "__main__":
    sys.exit(main())
