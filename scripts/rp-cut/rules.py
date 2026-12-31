import json
import re
import unicodedata
from datetime import datetime, time, timedelta, timezone
from math import ceil
from pathlib import Path

HOME = timezone(timedelta(hours=8))
CHECK_AGE = timedelta(hours=12)
BACKUP_AGE = timedelta(minutes=60)
LOAD_AGE = timedelta(hours=30)
RIGHTS_AGE = timedelta(hours=24)
START_LATE = timedelta(minutes=30)
TURN_DAYS = 3
PROOF_LOADS = 5
DECISION_LENGTH = 10
UNSHOWN = {"Cc", "Cs", "Zl", "Zp"}
LOAD_WINDOW = timedelta(minutes=60)
BACKUP_WINDOW = timedelta(minutes=30)
TIMER_AGAIN = 2
BESIDE_LOAD = 60
RESERVE = 1.2
ROUND_MINUTES = 5
MEGABYTE = 1024 * 1024
DIFFERENCES = ("missing", "changed", "extra")
NEWER_RULE = "newer_rule"
PAGES = {
    "forecast": "Forecast (Summary), Forecast Adjustment, Generate Forecast and Forecast Generation Runs",
    "seasons": "Season Events",
    "demand": "Demand Loads and Transfer Demand History",
}
NAMES = {"forecast": "Forecast", "seasons": "Season Events", "demand": "Demand History"}
CODE = {"forecast": ("perodua_forecast", (19, 0, 2, 0, 0)), "demand": ("perodua_demand_load", None)}
NOT_INSTALLED = (None, "uninstalled", "uninstallable")
ALL_PAGES = {
    "forecast": "All other pages stay open.",
    "seasons": "All other pages stay open.",
    "demand": "In this time Forecast in RP takes no change, and Approve and Generate IDDI wait. All other pages stay open.",
}
CLOSING = {
    "demand": "\nIn this time all pages of RP are away, Forecast too. A draft or a Dry-run of a demand load does not go to Odoo: make it again there.",
}
HISTORY = "rp.demand-history/2"
MONTH = "rp.demand-month/2"
MONTH_ROWS = ("demand", "fact", "line", "forecasts")
REPORT_AGE = timedelta(hours=48)


class Wrong(Exception):
    pass


def now():
    return datetime.now(HOME)


def moment(text, zone=HOME):
    text = re.sub(r"\s+(?=[+-]\d)", "", str(text).strip())
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    try:
        found = datetime.fromisoformat(text)
    except ValueError as error:
        raise Wrong(f"{text!r} is not a time") from error
    return found if found.tzinfo else found.replace(tzinfo=zone)


def shown(when):
    return when.astimezone(HOME).strftime("%Y-%m-%d %H:%M:%S %z")


def same_second(one, other):
    if not one or not other:
        return False
    return abs(moment(one, timezone.utc) - moment(other, timezone.utc)) < timedelta(seconds=1)


def long(seconds):
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def read_json(path):
    try:
        found = json.loads(Path(path).read_text())
    except OSError as error:
        raise Wrong(f"Cannot read {path}: {error.strerror}") from error
    except ValueError as error:
        raise Wrong(f"{path} is not a JSON file") from error
    if not isinstance(found, dict):
        raise Wrong(f"{path} is not a JSON object")
    return found


def read_pairs(path):
    try:
        lines = Path(path).read_text().splitlines()
    except OSError as error:
        raise Wrong(f"Cannot read {path}: {error.strerror}") from error
    pairs = {}
    for line in lines:
        name, sign, value = line.strip().partition("=")
        if sign and not name.startswith("#"):
            pairs[name.strip()] = value.strip()
    return pairs


def size(text):
    found = re.fullmatch(r"([1-9][0-9]*)([mg])", text or "")
    if not found:
        raise Wrong(f"{text!r} is not a size such as 2g or 768m")
    return int(found[1]) * (1024 if found[2] == "g" else 1) * MEGABYTE


def turn_of_month(day):
    first = day.replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    working = [
        one
        for one in (first + timedelta(days=n) for n in range((following - first).days))
        if one.weekday() < 5
    ]
    begun = sum(one <= day for one in working)
    left = sum(one >= day for one in working)
    if begun < TURN_DAYS + (day.weekday() < 5):
        return f"{day:%d/%m/%Y} is in the first {TURN_DAYS} working days of the month"
    if left <= TURN_DAYS:
        return f"{day:%d/%m/%Y} is in the last {TURN_DAYS} working days of the month"
    return None


def nightly(settings, project):
    for key, name, window in (
        ("RP_REFRESH_TIME", "nightly load", LOAD_WINDOW),
        ("RP_BACKUP_TIME", "nightly backup", BACKUP_WINDOW),
    ):
        if not settings.get(key):
            continue
        first = time.fromisoformat(settings[key])
        for clock in (first, first.replace(hour=(first.hour + TIMER_AGAIN) % 24)):
            yield f"the {name} of {project}", clock, window


def taken_time(start, seconds, times):
    start = start.astimezone(HOME)
    end = start + timedelta(seconds=seconds)
    for name, clock, window in times:
        for days in (-1, 0, 1):
            begin = datetime.combine(start.date() + timedelta(days=days), clock, HOME)
            if begin < end and start < begin + window:
                return f"{shown(start)[11:16]} is too near to {name} at {begin:%H:%M}"
    return None


def closed(load_seconds):
    real = load_seconds + BESIDE_LOAD
    return real, ceil(real * RESERVE / 60 / ROUND_MINUTES) * ROUND_MINUTES


def planned(text, base):
    if not text:
        after = base + timedelta(minutes=60)
        rest = after.minute % ROUND_MINUTES
        return after.replace(second=0, microsecond=0) + timedelta(minutes=ROUND_MINUTES - rest if rest else 0)
    if not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", text):
        raise Wrong("--at needs a time such as 18:00")
    found = datetime.combine(base.date(), time.fromisoformat(text), HOME)
    return found if found >= base - timedelta(minutes=1) else found + timedelta(days=1)


def named_by_release(report):
    documents, rules = report.get("documents") or {}, report.get("rules") or {}
    named = {page for page, found in (documents.get("pages") or {}).items() if found.get("door") == NEWER_RULE}
    for part in (rules, rules.get("record_rules") or {}):
        named.update(page for found in (part.get("changed") or {}).values() for page in found.get("pages") or ())
    return named


def closed_by_rule(report):
    documents, named = report.get("documents") or {}, named_by_release(report)
    reasons = {row.get("page"): row.get("reason") for row in documents.get("closed") or ()}
    return [page for page in documents.get("closed_since_last_run") or () if page in named and reasons.get(page) == NEWER_RULE]


def good_load(report, at):
    if report.get("state") != "swapped":
        raise Wrong(f"The last load has the state {report.get('state')}")
    taken = moment(report.get("taken"))
    if at - taken > LOAD_AGE:
        raise Wrong(f"The last load read Odoo at {shown(taken)}. Run a load first")
    pages = [page for page in report.get("pages") or () if page.get("owner") != "rp"]
    different = [page["page"] for page in pages if any(page.get(name) for name in DIFFERENCES)]
    if different:
        raise Wrong(f"The last load has differences on {len(different)} pages: {', '.join(different[:5])}")
    known = closed_by_rule(report)
    lost = [page for page in (report.get("documents") or {}).get("closed_since_last_run") or () if page not in known]
    if lost:
        raise Wrong(f"The last load closed pages that were open before: {', '.join(lost[:5])}")
    more = f". The release closes {len(known)} pages itself, because Odoo has a newer rule: {', '.join(known[:5])}" if known else ""
    return f"swapped, {len(pages)} pages equal, read at {shown(taken)}{more}"


def measured(report, day, newest):
    if report.get("state") != "checked" or not report.get("steps"):
        raise Wrong(f"The dry run of the load has the state {report.get('state')}")
    steps = report["steps"]
    begun = moment(steps[0]["time"]) - timedelta(seconds=steps[0].get("seconds") or 0)
    ended = moment(steps[-1]["time"])
    if ended.astimezone(HOME).date() != day:
        raise Wrong(f"The dry run of the load is of {shown(ended)}, not of {day:%d/%m/%Y}")
    if begun < newest:
        raise Wrong(f"The App or RP started again at {shown(newest)}, after the dry run of the load")
    return (ended - begun).total_seconds(), ended


def decision(text):
    text = text.strip()
    if len(text) < DECISION_LENGTH or any(unicodedata.category(letter) in UNSHOWN for letter in text):
        raise Wrong(f"The owner decision needs {DECISION_LENGTH} characters or more, and no line break or control character")
    return text


def by_decision(proof, count, decided):
    if proof["wrong"]:
        raise Wrong(f"The owner decision does not cover a wrong event: {', '.join(proof['wrong'])}. {count}")
    if proof["loads"] < 1:
        raise Wrong(f"The owner decision does not cover a proof without a good load: {count}")
    missing = f". Not proved: {', '.join(proof['missing'])}" if proof["missing"] else ""
    return f"{count}{missing}. Owner decision: {decided}"


def readable(proof):
    lists = (proof.get(name) for name in ("missing", "wrong"))
    numbers = (proof.get(name) for name in ("events", "proved", "loads", "days"))
    return all(isinstance(found, list) for found in lists) and all(isinstance(found, int) for found in numbers)


def complete(proof, needs_days=True, decided=None):
    if decided and not readable(proof):
        raise Wrong("The proof cannot be read: a list or a number is missing")
    count = f"{proof.get('proved')} of {proof.get('events')} events, {proof.get('loads')} loads in a row on"
    count += f" {proof.get('days')} working days"
    names = [*(proof.get("wrong") or ()), *(proof.get("missing") or ())]
    if proof.get("complete") is True:
        return count
    if not needs_days and proof.get("missing") == proof.get("wrong") == [] and (proof.get("loads") or 0) >= PROOF_LOADS:
        return f"{count}, enough for the App of /dev"
    if decided:
        return by_decision(proof, count, decided)
    raise Wrong(f"The proof is not complete: {count}" + (f". Open: {', '.join(names)}" if names else ""))


def rights(report, database, domain, at):
    if report.get("database") != database:
        raise Wrong(f"The report is of the database {report.get('database')}, not of {database}")
    if domain == "demand" and not report.get("pages"):
        raise Wrong("The report compared no page. For the demand history, give the report of tools.odoo_exit.page_rights")
    if domain != "demand" and domain not in (report.get("domains") or ()):
        raise Wrong(f"The report has no page of {NAMES[domain]}")
    taken = moment(report.get("taken"), timezone.utc)
    if not timedelta(0) <= at - taken <= RIGHTS_AGE:
        raise Wrong(f"The report is of {shown(taken)}. It must be of the last 24 hours before the cut")
    if not isinstance(report.get("differences"), list) or not report.get("users"):
        raise Wrong("The report compared no user")
    if report["differences"]:
        users = {found.get("user") for found in report["differences"]}
        raise Wrong(f"{len(report['differences'])} differences between RP and Odoo for {len(users)} users")
    return f"0 differences for {report['users']} users, {len(report.get('known') or ())} known ones, {shown(taken)}"


def equal_report(report, schema, name):
    if report.get("schema") != schema:
        raise Wrong(f"The file of --{name} is not a report of the demand: its schema is {report.get('schema')}, not {schema}")
    if report.get("equal") is not True:
        different = report.get("not_explained") if schema == HISTORY else report.get("different")
        raise Wrong(f"The report of --{name} says NOT EQUAL: {different}. No decision passes a difference")
    return report


def is_count(value):
    return type(value) is int and value > 0


def is_zero(value):
    return type(value) is int and value == 0


def equal_history(report):
    equal_report(report, HISTORY, "history")
    open_ones = {name: report.get(name) for name in ("not_explained", "two_times") if not is_zero(report.get(name))}
    if open_ones:
        raise Wrong(f"The report of --history says NOT EQUAL: {open_ones}. No decision passes a difference")
    loads, transfers = report.get("loads") or (), report.get("transfers") or ()
    applied = [load["apply"] for load in loads if load.get("apply")]
    rows = [sum(load.get(name) or 0 for load in applied) for name in ("rows_of_rp", "rows_of_odoo")]
    if not all(map(is_count, rows)):
        raise Wrong("The report of --history made no applied demand load of Odoo again and compared no row of one")
    count = f"{len(loads)} loads, {len(applied)} of them applied, and {len(transfers)} transfers of Odoo made again"
    return f"{count}, {rows[0]} rows in RP and {rows[1]} in Odoo, 0 differences without a reason"


def equal_month(report, at):
    equal_report(report, MONTH, "month")
    sides = [report.get(name) or {} for name in ("before", "after")]
    if not report.get("taken_over") or not report.get("whole") or [side.get("owner") for side in sides] != ["odoo", "rp"]:
        raise Wrong("The report of --month does not compare the whole month with the demand of Odoo and with that of RP")
    different, compared, after = (report.get(name) or {} for name in ("different", "compared", "compared_after"))
    if not different or not all(map(is_zero, different.values())):
        raise Wrong(f"The report of --month says NOT EQUAL: {different or 'no number'}. No decision passes a difference")
    if compared != after or not all(is_count(compared.get(name)) for name in MONTH_ROWS):
        raise Wrong(f"The report of --month does not have the same rows on both sides, or none: {compared} before, {after} after")
    made = moment(sides[1].get("made_at"), timezone.utc)
    if not timedelta(0) <= at - made <= REPORT_AGE:
        raise Wrong(f"The month of --month was calculated at {shown(made)}. It must be of the last 48 hours before the cut")
    month = str(sides[0].get("month"))[:7]
    return f"the {compared['forecasts']} forecasts of {month} are equal with the demand of Odoo and of RP, {compared['demand']} demand rows on both sides"


def has_code(domain, found):
    module, end = CODE[domain]
    if not isinstance(found, dict) or not {"state", "version"} <= set(found):
        raise Wrong(f"The App gave no state of the module {module}")
    if found["state"] in NOT_INSTALLED:
        return False
    if found["state"] != "installed":
        raise Wrong(f"The module {module} has the state {found['state']}")
    if end is None:
        return True
    if not re.fullmatch(r"[0-9]+(\.[0-9]+){4}", str(found["version"])):
        raise Wrong(f"The module {module} has the version {found['version']}")
    return tuple(map(int, found["version"].split("."))) < end


def backup(path, database, guard):
    pairs = read_pairs(path)
    missing = [name for name in ("NAME", "SIZE", "TIME") if not pairs.get(name)]
    if missing:
        raise Wrong(f"{path} has no line {missing[0]}=")
    name = pairs["NAME"].rpartition("/")[2]
    if not re.match(rf"{re.escape(database)}(?![a-z0-9_])", name):
        raise Wrong(f"The name of the backup {name} does not start with the database {database}")
    if not re.fullmatch(r"[1-9][0-9]*", pairs["SIZE"]):
        raise Wrong(f"The size of the backup is {pairs['SIZE']}, not a number of bytes above 0")
    taken = moment(pairs["TIME"])
    if taken > now() + timedelta(minutes=1):
        raise Wrong(f"The time of the backup, {shown(taken)}, is not over yet")
    if guard - taken > BACKUP_AGE:
        raise Wrong(f"The backup is of {shown(taken)}, more than 60 minutes before the guard. Make a new one")
    return {"name": pairs["NAME"], "size": int(pairs["SIZE"]), "time": shown(taken)}


def judged(code, report, needs_rows=False):
    rows = report.get("rows") or {}
    different = report.get("different")
    is_empty = needs_rows and not (is_zero(different) and is_count(rows.get("rp")))
    if code or different or is_empty or rows.get("rp") != rows.get("odoo"):
        alarms = " ".join((report.get("alarms") or {}).values())
        refused = report.get("refused_by_odoo")
        raise Wrong(
            f"RP and Odoo are not equal: {different} different, {rows.get('rp')} rows in RP and"
            f" {rows.get('odoo')} in Odoo, {refused} refused by Odoo. {alarms}".rstrip()
        )
    return f"0 different, {rows.get('rp')} rows on both sides, {report.get('on_the_way')} on their way"


def equal_events(found):
    different = {name: found.get(name) for name in ("changed", "added", "removed") if found.get(name)}
    if different or found.get("refused"):
        raise Wrong(f"The Season Events of RP and Odoo are not equal: {different or found['refused']}")
    return f"{found.get('same')} events the same"


def before_text(domain, at, minutes):
    name, start = NAMES[domain], at.strftime("%H:%M")
    return (
        f"{name} is read only from {start} for about {minutes} minutes. Save your work before {start}.\n"
        f"After that, the menu opens {name} in RP. The pages are: {PAGES[domain]}.\n"
        f"{ALL_PAGES[domain]}"
    )


def after_text(domain, address):
    return (
        f"{NAMES[domain]} is open again. The menu opens it in RP: {address}/app/\n"
        "Close the old page if you still have it open."
    )


def closing_text(domain):
    return f"{NAMES[domain]} goes back to Odoo. It is closed for about 15 minutes. Save your work now.{CLOSING.get(domain, '')}"


def back_text(domain):
    return f"{NAMES[domain]} is open again in Odoo. The menu opens it. Close the page of RP if you still have it open."
