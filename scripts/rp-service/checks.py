import base64
import gzip
import json
import os
import re
import secrets
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import urlsplit

USAGE = """checks.py keys FILE
checks.py subjects FILE
checks.py hub-entry HOST PREFIX   (the present value on the standard input)
checks.py rows                    (the data of pg_restore on the standard input)
checks.py roles FILE [ROLE]...    (the roles that the server has)
checks.py gateway-key             (one line login:password on the standard input)
checks.py gateway-proof URL FILE  (the address of the Gateway and the saved key)
checks.py adapter-key             (one line with the key of the Oracle adapter on the standard input)
checks.py adapter-proof URL FILE QUERIES [oracle]
checks.py queries hq|rppc QUERIES (the approved queries of one kind of demand load)
checks.py day-targets DAY         (in the refresh image: what RP writes to Oracle from this owner day on)
checks.py targets-try CONFIG      (in the image of the adapter, without a network: does it take the list)
checks.py targets-proof URL FILE TARGETS
checks.py wom-key                 (one line with the key of WOM on the standard input)
checks.py wom-place               (in the refresh image: the address of WOM in the App)
checks.py wom-token               (in the refresh image: the key of WOM in the App, for wom-key only)
checks.py typed-plans FILE [DIGEST] (all rows of the MVPs of RP into FILE, in the container refresh)
checks.py owners                  (the owner of each domain in the App, in the container refresh)
checks.py left-out NAMES OWNED      (in the refresh image: the page sets that a load leaves out, the domains of RP)
checks.py left-out-text FOLDER NAMES (the folder of the reports)
checks.py alarms-since FILE
checks.py alarms-text FILE
checks.py alarms FILE NEW STATE LOG COMPARISON [KIT [DEMAND]]
"""
KEY_FILE_LIMIT = 64 * 1024
KEY_BITS = 2048
PRIVATE = {"d", "p", "q", "dp", "dq", "qi", "oth", "k"}
SUBJECT = re.compile(r"[1-9][0-9]{0,11}")
SUBJECT_LIMIT = 5000
CLIENT = "rp"
CLIENT_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
CLIENT_NAME = re.compile(r"[A-Za-z0-9 ._()-]{1,40}")
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
HOST_NAME = re.compile(rf"{LABEL}(\.{LABEL})+")
URI = re.compile(r"[A-Za-z0-9._~:/?=&%+-]{1,512}")
URI_KEYS = ("redirect_uri", "post_logout_redirect_uri", "backchannel_logout_uri")
COPY = re.compile(rb"COPY (.+?) (?:\(.*\))? ?FROM stdin;\n")
COPY_END = b"\\.\n"
ROLE = r"[a-z_][a-z0-9_]*"
ROLE_LINE = re.compile(rf"(?:CREATE|ALTER) ROLE ({ROLE})(?: .*)?;")
MEMBER_LINE = re.compile(rf"GRANT ({ROLE}) TO ({ROLE})(?: .*)?;")
ACCOUNT_LIMIT = 1024
ACCOUNT = re.compile(r"[^:\x00-\x1f\x7f]+:[^\x00-\x1f\x7f]+")
NO_BATCH = "/batches/0"
NO_BATCH_CODE = "GATEWAY.BATCH_NOT_FOUND"
REFUSED = 401
ANSWER_SECONDS = 30
ANSWER_LIMIT = 64 * 1024
VERSION_LIMIT = 4 * 1024 * 1024
ADAPTER_KEY = re.compile(r"[\x21-\x7e]{32,}")
READS = "oracle-direct/1"
UNAPPROVED, WITH_DIFFERENCE = 5, 4
CHANNELS = ("norm", "stkmon", "camp")
DEMAND = {"hq": "rp_pos_demand_", "rppc": "rp_pos_demand_centre_"}
LOCKED = (
    "Do not ask again, and do not start the adapter again: after three refused logins"
    " the account is locked, and only the database administrator of the client opens it."
)
OWNERS = "public.perodua_domain_owner"
WOM_TOKEN = re.compile(r"[A-Za-z0-9._~+/=-]{12,}")
WOM_SETTING = "SELECT value FROM public.ir_config_parameter WHERE key = %s"
WOM_PLACE, WOM_WORD = "perodua_integration.endpoint.WOM", "perodua_integration.auth_token.WOM"
TYPED_PLANS = (
    "mvp_allowance_plan",
    "mvp_allowance",
    "mvp_opening",
    "mvp_opening_day",
    "mvp_plan",
    "mvp_line",
    "mvp_commitment",
    "plan_note",
    "plan_iddi_month",
    "plan_iddi_part",
    "plan_iddi_below",
    "iddi_stop_note",
)
ROWS_AT_ONCE = 10_000
NEEDED = {
    "forecast": {
        "planning": "it has the forecast runs of the App, and the check of a refresh stops without it",
        "partners": "a calculation reads the company of a supplier contact in it",
    },
    "demand": {"parts": "the page Transfer Demand History shows its part supersessions"},
    "seasons": {},
}
SWAPPED = "swapped"
OWNED = {"": "RP owns", "+": "RP has the pages of", "?": "There is no answer who owns"}
ALARMS = "rp.alarms/1"
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{9}Z ")
ALARM = re.compile(r"(\S+) \S+ \S+ (ALARM|CLEAR) ([a-z-]+) ([A-Z]+(?: [A-Z]+)*)(?:: ?(.*))?")
SECOND = len("2026-01-01T00:00:00")
EVENTS = ("ROW", "DECISION", "APPLY")
COMPARED = ("DIFFERENT", "UNKNOWN")
FEED, DEMAND_FEED = "forecast-feed", "demand-feed"
WORKER = ("kit", "WORKER")
EVENTS_KEPT = 20
REPEATED = timedelta(hours=2)
CLOCK = "%Y-%m-%d %H:%M:%S %z"
EMPTY = (
    "The input is empty. Without a value the hub uses the clients in its code (WOM and TMS),"
    " and a value with only rp removes them. Give the full present value,"
    " or {} when the hub must have no other client."
)


class Unapproved(ValueError):
    pass


class Different(ValueError):
    pass


def single(items):
    found = {}
    for key, value in items:
        if key in found:
            raise ValueError(f"{key} is in the JSON text two times: one of them would be lost.")
        found[key] = value
    return found


def load(text):
    return json.loads(text, object_pairs_hook=single)


def number(text):
    return int.from_bytes(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)), "big")


def usable(item):
    return (
        item.get("kty") == "RSA"
        and isinstance(item.get("kid"), str)
        and item["kid"] != ""
        and item.get("use", "sig") == "sig"
        and item.get("alg", "RS256") == "RS256"
        and number(item["n"]).bit_length() >= KEY_BITS
        and number(item["e"]) > 1
    )


def keys(path):
    data = Path(path).read_bytes()
    if len(data) > KEY_FILE_LIMIT:
        raise ValueError("The answer of the hub is larger than a key file.")
    found = load(data.decode())
    items = found.get("keys") if isinstance(found, dict) else None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("The answer of the hub is not a list of keys.")
    if any(PRIVATE & item.keys() for item in items):
        raise ValueError("The answer of the hub holds a private key.")
    count = sum(usable(item) for item in items)
    if not count:
        raise ValueError("The hub gives no RSA key for signatures.")
    return count


def subjects(path):
    names = Path(path).read_text().replace(",", " ").split()
    wrong = sum(not SUBJECT.fullmatch(name) for name in names)
    if wrong:
        raise ValueError(f"{wrong} entries of the file are not numbers of Odoo users.")
    if not names:
        raise ValueError("The file has no number of an Odoo user.")
    names = sorted(set(names), key=int)
    if len(names) > SUBJECT_LIMIT:
        raise ValueError(f"The file has more than {SUBJECT_LIMIT} numbers.")
    return ",".join(names)


def https(value):
    if not isinstance(value, str) or not URI.fullmatch(value):
        return False
    parts = urlsplit(value)
    try:
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.username is None
        and parts.password is None
        and port != 0
        and parts.netloc == parts.netloc.lower()
        and HOST_NAME.fullmatch(parts.hostname or "") is not None
    )


def check(client, entry):
    if not CLIENT_ID.fullmatch(client):
        raise ValueError(f"The client id {client!r} is not valid. The hub then accepts no client.")
    if not isinstance(entry, dict):
        raise ValueError(f"The entry {client} is not a JSON object. The hub then accepts no client.")
    name = entry.get("name", client.upper())
    if not isinstance(name, str) or not CLIENT_NAME.fullmatch(name):
        raise ValueError(f"The name of the entry {client} is not valid. The hub then accepts no client.")
    for key in URI_KEYS:
        if key == "backchannel_logout_uri" and not entry.get(key):
            continue
        if not https(entry.get(key)):
            raise ValueError(f"{key} of the entry {client} is not valid. The hub then accepts no client.")


def present(text):
    if not text.strip():
        raise ValueError(EMPTY)
    found = load(text)
    if not isinstance(found, dict):
        raise ValueError("The input is not a JSON object.")
    for client, entry in found.items():
        check(client, entry)
    return found


def merge(before, entry):
    return {**before, CLIENT: entry}


def hub_entry(host, prefix, text):
    before = present(text)
    home = f"https://{host}{prefix}"
    entry = {
        "name": "RP",
        "redirect_uri": f"{home}/uiux/api/handover/callback",
        "post_logout_redirect_uri": f"{home}/app/",
        "backchannel_logout_uri": f"{home}/uiux/api/handover/backchannel-logout",
    }
    check(CLIENT, entry)
    result = json.dumps(merge(before, entry), ensure_ascii=False)
    after = present(result)
    changed = sorted(name for name in before if after.get(name) != before[name])
    if changed:
        raise ValueError(
            "These entries of the input would be lost or changed: " + ", ".join(changed) + "."
        )
    return result


def rows(stream):
    found = {}
    name = None
    for line in stream:
        if name is None:
            if match := COPY.fullmatch(line):
                name = match[1].decode()
                found[name] = 0
        elif line == COPY_END:
            name = None
        else:
            found[name] += 1
    if name is not None:
        raise ValueError(f"The dump ends inside the table {name}.")
    if not found:
        raise ValueError("The dump has no table.")
    return "\n".join(f"{table} {found[table]}" for table in sorted(found))


def roles(path, present):
    wanted = []
    for line in Path(path).read_text().splitlines():
        match = ROLE_LINE.fullmatch(line) or MEMBER_LINE.fullmatch(line)
        if match and not set(match.groups()) <= set(present):
            wanted.append(line)
    if any("PASSWORD" in line for line in wanted):
        raise ValueError("The file of the roles holds a password.")
    return "\n".join(wanted)


def one_line(stream, form, problem):
    data = stream.read(ACCOUNT_LIMIT + 1)
    try:
        lines = data.decode().splitlines()
    except UnicodeDecodeError:
        lines = []
    if len(data) > ACCOUNT_LIMIT or len(lines) != 1 or not form.fullmatch(lines[0]):
        raise ValueError(problem)
    return lines[0]


def gateway_key(stream):
    return one_line(stream, ACCOUNT, "The input is not one line login:password.")


def asked(name, root, path, sign_in, limit):
    place = urlsplit(root)
    connection = HTTPConnection(place.hostname, place.port, timeout=ANSWER_SECONDS)
    try:
        connection.request("GET", place.path + path, headers={"Accept": "application/json", "Authorization": sign_in})
        reply = connection.getresponse()
        text = reply.read(limit)
    except (OSError, HTTPException) as error:
        raise ValueError(f"The {name} at {root} does not answer ({type(error).__name__}).") from error
    finally:
        connection.close()
    try:
        found = json.loads(text)
    except ValueError:
        found = None
    return reply.status, found if isinstance(found, dict) else {}


def gateway_answer(root, account):
    sign_in = "Basic " + base64.b64encode(account.encode()).decode()
    status, found = asked("Gateway", root, NO_BATCH, sign_in, ANSWER_LIMIT)
    return status, found.get("code")


def gateway_proof(root, path):
    with open(path, "rb") as file:
        account = gateway_key(file)
    login = account.partition(":")[0]
    status, code = gateway_answer(root, account)
    if status == REFUSED:
        raise ValueError(f"Odoo refuses the saved key of {login} (HTTP {status}).")
    if (status, code) != (404, NO_BATCH_CODE):
        shown = f"HTTP {status} {code or ''}".rstrip()
        raise ValueError(f"The Gateway at {root} answers {shown} to the saved key of {login}, in place of HTTP 404 {NO_BATCH_CODE}.")
    status, _ = gateway_answer(root, f"{login}:{secrets.token_hex(32)}")
    if status != REFUSED:
        raise ValueError(f"The Gateway at {root} does not refuse a wrong key of {login}: it answers HTTP {status}.")
    return f"Odoo takes the saved key of {login} and refuses a wrong key."


def adapter_key(stream):
    return one_line(stream, ADAPTER_KEY, "The key of the adapter is not one line of 32 or more characters without a space.")


def approved(text):
    return dict(item.split(":") for item in text.split(","))


def queries(kind, text):
    names, known = [DEMAND[kind] + channel for channel in CHANNELS], approved(text)
    if missing := [name for name in names if name not in known]:
        raise ValueError("The release approves no query " + ", ".join(missing) + ".")
    return json.dumps({name: known[name] for name in names}, sort_keys=True)


def named_queries(root, version, text):
    there = {row["name"]: str(row.get("sqlSha256")) for row in version.get("datasets") or ()}
    for name, digest in approved(text).items():
        if name not in there:
            raise Unapproved(f"The adapter at {root} has no query {name}. RP reads nothing.")
        if there[name] != digest:
            raise Unapproved(
                f"The query {name} of the adapter at {root} is not the approved one:"
                f" {there[name][:12]} in place of {digest[:12]}. RP reads nothing before a release approves it."
            )
    return len(approved(text))


def opened(root, sign_in):
    status, found = asked("adapter", root, "/v1/health", sign_in, ANSWER_LIMIT)
    if found.get("status") == "login_refused":
        raise ValueError(
            f"Oracle refused the login of the adapter ({found.get('oracleCode')}, {found.get('refusedAt')}). {LOCKED}"
        )
    if status != 200 or found.get("status") != "ok":
        raise ValueError(f"The adapter at {root} does not open Oracle: HTTP {status} {found.get('status') or 'without a status'}.")
    return f" Oracle opens: the database is {found['database']}."


def adapter_version(root, path):
    with open(path, "rb") as file:
        sign_in = "Bearer " + adapter_key(file)
    status, version = asked("adapter", root, "/v1/version", sign_in, VERSION_LIMIT)
    if status == REFUSED:
        raise ValueError(f"The adapter at {root} refuses the key that RP has (HTTP {status}).")
    if status != 200 or version.get("contract") != READS:
        raise ValueError(f"The adapter at {root} answers HTTP {status} {version.get('contract') or 'without a contract'}, in place of HTTP 200 {READS}.")
    writes = version.get("writes") or {}
    if writes.get("caller") != CLIENT:
        raise ValueError(f"The adapter at {root} knows this key as the key of another system, not of RP.")
    return sign_in, version, writes


def adapter_proof(root, path, wanted, more=None):
    sign_in, version, writes = adapter_version(root, path)
    count = named_queries(root, version, wanted)
    said = (
        f"The adapter {version.get('adapter')} knows the key of RP and has the {count} approved queries."
        f" RP may write to: {', '.join(writes.get('targets') or ()) or 'nothing'}."
    )
    return said + (opened(root, sign_in) if more else "")


def targets_proof(root, path, wanted):
    _, version, writes = adapter_version(root, path)
    names, found = wanted.split(","), writes.get("targets") or []
    if missing := [name for name in names if name not in found]:
        raise Different(f"The adapter {version.get('adapter')} at {root} does not let RP write to: {', '.join(missing)}.")
    more = [name for name in found if name not in names]
    return f"RP may write to: {', '.join(names)}." + (f" The adapter also has, for a later day: {', '.join(more)}." if more else "")


def day_targets(name):
    from rp.interfaces.oracle import door
    from tools.odoo_exit import day_checks
    from tools.odoo_exit.day_plan import DAYS, RP

    days = [day for day in DAYS.values() if day.owner == RP]
    known = [day.name for day in days]
    if name not in known:
        raise ValueError(f"This release has no owner day {name}. Its owner days are: {' '.join(known)}.")
    codes = dict.fromkeys(code for day in days[: known.index(name) + 1] for code in day_checks.jobs_of(day))
    return ",".join(door.targets([code for code in codes if code in door.TARGETS]))


def targets_try(config):
    from iss_oracle_adapter.callers import load_rp_caller
    from iss_oracle_adapter.errors import ConfigError
    from iss_oracle_adapter.serve import load_serve_config
    from iss_oracle_adapter.writer import load_write_config

    place = config or None
    try:
        caller = load_rp_caller(load_serve_config(place).api_key, place)
        writes = load_write_config(place)
    except ConfigError as error:
        raise ValueError(str(error)) from error
    if caller is None:
        raise ValueError("The adapter has no own key for RP.")
    if not writes.enabled:
        raise ValueError("The adapter writes nothing at all: its setting ISS_WRITES_ENABLED is off.")
    if missing := [name for name in caller.targets if name not in writes.targets]:
        raise ValueError(f"The setting ISS_WRITES_TARGETS of the adapter does not have: {', '.join(missing)}.")
    return f"The adapter takes the list: {', '.join(caller.targets)}. This proof has no network and no login."


def in_app(work, problem):
    import psycopg

    place = {
        "host": os.environ["SOURCE_HOST"],
        "port": os.environ["SOURCE_PORT"],
        "user": os.environ["SOURCE_USER"],
        "dbname": os.environ["SOURCE_DATABASE"],
        "password": Path(os.environ["SOURCE_PASSWORD_FILE"]).read_text().rstrip("\r\n"),
    }
    try:
        with psycopg.connect(**place, connect_timeout=ANSWER_SECONDS) as conn:
            conn.read_only = True
            return work(conn)
    except psycopg.Error as error:
        raise ValueError(f"{problem}: {error}") from error


def owners_of(conn):
    if conn.execute(f"SELECT to_regclass('{OWNERS}')").fetchone()[0] is None:
        return None
    found = conn.execute(f"SELECT domain, owner FROM {OWNERS} ORDER BY domain").fetchall()
    return "\n".join(f"{domain} {owner}" for domain, owner in found) or None


def owners():
    return in_app(owners_of, "The database of the App does not say who owns each domain")


def wom_setting(key, missing):
    row = in_app(lambda conn: conn.execute(WOM_SETTING, (key,)).fetchone(), "The database of the App does not give its settings of WOM")
    value = (row[0] or "").strip() if row else ""
    if not value:
        raise ValueError(missing)
    return value


def wom_place():
    return wom_setting(WOM_PLACE, "The App has no address of WOM. Set it on the page Integrations of Odoo first.")


def wom_token():
    return wom_setting(WOM_WORD, "The App has no key of WOM. Save it in Odoo first: RP sends nothing to WOM without a key.")


def wom_key(stream):
    return one_line(stream, WOM_TOKEN, "The key of WOM is not one line of 12 or more letters, digits and . _ ~ + / = -.")


class Rows:
    def __init__(self):
        self.count, self.total = dict.fromkeys(TYPED_PLANS, 0), 0

    def add(self, line):
        self.count[line.partition(" ")[0]] += 1
        self.total = (self.total + int.from_bytes(sha256(line.encode()).digest())) % 2**256

    def digest(self):
        text = json.dumps([self.count, self.total], sort_keys=True)
        return sha256(text.encode()).hexdigest()


def absent_plans(conn):
    return [table for table in TYPED_PLANS if conn.execute("SELECT to_regclass(%s)", (f"rp.{table}",)).fetchone()[0] is None]


def plan_lines(conn, tables):
    for table in tables:
        with conn.cursor(name=f"typed_{table}") as reader:
            reader.itersize = ROWS_AT_ONCE
            for (text,) in reader.execute(f"SELECT row_to_json(t)::text FROM rp.{table} t"):
                yield f"{table} {text}"


def rows_of(lines):
    found = Rows()
    for line in lines:
        found.add(line)
    return found


def written(lines, file):
    for line in lines:
        file.write(line + "\n")
        yield line


def saved_plans(part):
    import psycopg

    try:
        with psycopg.connect(os.environ["RP_ADMIN_DSN"], application_name="rp typed plans") as conn:
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            conn.read_only = True
            conn.execute("SET LOCAL row_security = off")
            absent = absent_plans(conn)
            tables = [table for table in TYPED_PLANS if table not in absent]
            with gzip.open(part, "wt", encoding="utf-8", newline="\n") as file:
                return rows_of(written(plan_lines(conn, tables), file)), absent
    except psycopg.Error as error:
        raise ValueError(f"RP does not give the rows of its MVPs: {error}") from error


def typed_plans(name, before=None):
    part = Path(f"{name}.part")
    try:
        live, absent = saved_plans(part)
        with gzip.open(part, "rt", encoding="utf-8", newline="\n") as file:
            kept = rows_of(line.removesuffix("\n") for line in file)
        rows, digest = sum(kept.count.values()), kept.digest()
        if digest != live.digest():
            raise ValueError(f"The file has {rows} rows and RP has {sum(live.count.values())}, or they are not the same.")
        if digest != before:
            part.rename(name)
    finally:
        part.unlink(missing_ok=True)
    found = {"file": None if digest == before else name, "rows": rows, "digest": digest, "tables": kept.count, "absent": absent}
    return json.dumps(found)


def without_need(domains, names):
    absent = {name: {name} for name in names}
    for domain in domains:
        lost = [need for need in domain.needs if need in absent]
        if domain.name not in absent and lost:
            absent[domain.name] = set().union(*(absent[need] for need in lost))
    return absent


def left_out(given, owned):
    from tools.odoo_exit import carry

    names = list(dict.fromkeys(given.split()))
    if unknown := [name for name in names if name not in carry.ORDER]:
        raise ValueError(f"This release has no page set {', '.join(unknown)}. Its page sets are: {' '.join(carry.ORDER)}.")
    absent = without_need(carry.find(), names)
    for mark in owned.split():
        owner = mark.rstrip("+?")
        said = f"{OWNED[mark.removeprefix(owner)]} {owner}"
        if owner not in NEEDED:
            raise ValueError(f"{said}, and this kit does not know the page sets that it needs. Use an empty RP_REFRESH_WITHOUT.")
        for name, reason in NEEDED[owner].items():
            if name in absent:
                cause = " ".join(sorted(absent[name], key=carry.ORDER.index))
                raise ValueError(f"{said}, and {owner} needs the page set {name}: {reason}. Take {cause} out of the setting.")
    others = [name for name in absent if name not in names]
    return " ".join(names) + (f", and so also {' '.join(others)}" if others else "")


def loaded_domains(folder):
    for name in ("last.json", "last.good.json"):
        try:
            found = json.loads((Path(folder) / name).read_text())
        except (OSError, ValueError):
            continue
        if isinstance(found, dict) and found.get("state") == SWAPPED:
            return (found.get("documents") or {}).get("domains") or {}
    return {}


def left_out_text(folder, given):
    names, domains = given.split(), loaded_domains(folder)
    there = [name for name, entry in domains.items() if entry.get("state") == "off"]
    if domains and set(there) != {name for name in names if name in domains}:
        now = f"The running data is without {' '.join(there)}." if there else "The running data has all page sets."
        return f"{' '.join(names) or 'nothing'}, from the next refresh on. {now}"
    return " ".join(names) or None


def alarm_file(path):
    try:
        found = json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        found = {}
    return found if isinstance(found, dict) and found.get("schema") == ALARMS else {}


class Board:
    def __init__(self, items):
        self.open = {(item["name"], item["code"]): item for item in items}
        self.told = []

    def start(self, name, code, text, time):
        held = self.open.get((name, code))
        if held is None or held["text"] != text:
            self.told.append(f"ALARM {name} {code}: {text}")
        since = held["since"] if held else time
        self.open[name, code] = {"name": name, "code": code, "text": text, "since": since, "told": time}

    def stop(self, name, code):
        if self.open.pop((name, code), None):
            self.told.append(f"CLEAR {name} {code}")


def local(stamp):
    return datetime.fromisoformat(stamp[:SECOND] + "+00:00").astimezone().strftime(CLOCK)


def hear(board, lines):
    events = []
    for line in lines:
        match = ALARM.fullmatch(line)
        if not match or match[4] in COMPARED:
            continue
        stamp, kind, name, code, text = match.groups(default="")
        if code in EVENTS:
            events.append({"name": name, "code": code, "text": text, "time": local(stamp)})
            board.told.append(f"ALARM {name} {code}: {text}")
        elif kind == "CLEAR":
            board.stop(name, code)
        else:
            board.start(name, code, text, local(stamp))
    return events


def compare_alarms(board, name, compared, time):
    texts = compared.get("alarms") or {}
    for code in COMPARED:
        if code in texts:
            board.start(name, code, texts[code], time)
        else:
            board.stop(name, code)


def judge(before, state, lines, compared, now, kit=(), demand=None):
    time = now.strftime(CLOCK)
    board = Board(before.get("open", ()))
    after = before.get("read_to", "")
    fresh = [line for line in lines if STAMP.match(line) and line.split(" ", 1)[0] > after]
    events = hear(board, fresh)
    for name, found in ((FEED, compared), (DEMAND_FEED, demand)):
        if found is not None:
            compare_alarms(board, name, found, time)
    if state in ("off", "running"):
        board.stop(*WORKER)
    elif state != "busy":
        board.start(*WORKER, f"The container of the worker does not run ({state}).", time)
    for code, text in kit:
        if text:
            board.start("kit", code, text, time)
        else:
            board.stop("kit", code)
    for (name, code), item in list(board.open.items()):
        old = now - datetime.strptime(item["told"], CLOCK) >= REPEATED
        if state == "off" or state == "running" and old and code not in COMPARED:
            board.stop(name, code)
    return {
        "schema": ALARMS,
        "read": time,
        "read_to": max([after, *(line.split(" ", 1)[0] for line in fresh)]),
        "worker": state,
        "comparison": before.get("comparison") if compared is None else compared,
        **({"demand": kept} if (kept := before.get("demand") if demand is None else demand) else {}),
        "open": list(board.open.values()),
        "events": [*before.get("events", ()), *events][-EVENTS_KEPT:],
    }, board.told


def answered(path):
    return json.loads(Path(path).read_text() or "{}")


def alarms(path, target, state, log, compared, kit=os.devnull, demand=None):
    found, told = judge(
        alarm_file(path),
        state,
        Path(log).read_text(errors="replace").splitlines(),
        answered(compared),
        datetime.now().astimezone(),
        [line.split(" ", 1) for line in Path(kit).read_text().splitlines()],
        answered(demand) if demand else None,
    )
    Path(target).write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    return "\n".join(told) or None


def alarms_text(path):
    found = alarm_file(path)
    if not found:
        return "not read yet"
    lines = [f"{len(found['open'])} open, read {found['read']}"]
    lines += [f"          {item['code']} since {item['since']}: {item['text']}" for item in found["open"]]
    return "\n".join(lines)


def main(arguments):
    if len(arguments) == 2 and arguments[0] == "keys":
        return keys(arguments[1])
    if len(arguments) == 2 and arguments[0] == "subjects":
        return subjects(arguments[1])
    if len(arguments) == 3 and arguments[0] == "hub-entry":
        return hub_entry(arguments[1], arguments[2], sys.stdin.read())
    if arguments == ["rows"]:
        return rows(sys.stdin.buffer)
    if len(arguments) >= 2 and arguments[0] == "roles":
        return roles(arguments[1], arguments[2:])
    if arguments == ["gateway-key"]:
        return gateway_key(sys.stdin.buffer)
    if len(arguments) == 3 and arguments[0] == "gateway-proof":
        return gateway_proof(*arguments[1:])
    if arguments == ["adapter-key"]:
        return adapter_key(sys.stdin.buffer)
    if len(arguments) == 4 and arguments[0] == "adapter-proof" or len(arguments) == 5 and arguments[::4] == ["adapter-proof", "oracle"]:
        return adapter_proof(*arguments[1:])
    if len(arguments) == 3 and arguments[0] == "queries" and arguments[1] in DEMAND:
        return queries(*arguments[1:])
    if len(arguments) == 2 and arguments[0] == "day-targets":
        return day_targets(arguments[1])
    if len(arguments) == 2 and arguments[0] == "targets-try":
        return targets_try(arguments[1])
    if len(arguments) == 4 and arguments[0] == "targets-proof":
        return targets_proof(*arguments[1:])
    if arguments == ["wom-key"]:
        return wom_key(sys.stdin.buffer)
    if arguments == ["wom-place"]:
        return wom_place()
    if arguments == ["wom-token"]:
        return wom_token()
    if len(arguments) in (2, 3) and arguments[0] == "typed-plans":
        return typed_plans(*arguments[1:])
    if arguments == ["owners"]:
        return owners()
    if len(arguments) == 3 and arguments[0] == "left-out":
        return left_out(*arguments[1:])
    if len(arguments) == 3 and arguments[0] == "left-out-text":
        return left_out_text(*arguments[1:])
    if len(arguments) == 2 and arguments[0] == "alarms-since":
        return alarm_file(arguments[1]).get("read_to") or None
    if len(arguments) == 2 and arguments[0] == "alarms-text":
        return alarms_text(arguments[1])
    if len(arguments) in (6, 7, 8) and arguments[0] == "alarms":
        return alarms(*arguments[1:])
    sys.stderr.write(USAGE)
    raise SystemExit(2)


if __name__ == "__main__":
    try:
        if (answer := main(sys.argv[1:])) is not None:
            print(answer)
    except Unapproved as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(UNAPPROVED)
    except Different as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(WITH_DIFFERENCE)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        sys.exit(f"ERROR: {error}")
