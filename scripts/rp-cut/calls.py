import fcntl
import json
import os
import signal
import subprocess
from contextlib import contextmanager, suppress
from pathlib import Path
from time import monotonic, sleep
from typing import NamedTuple

import rules
from rules import Wrong

HERE = Path(__file__).resolve().parent
ROOT = Path("/")
PAUSE = 1.0
LATE, BUSY, DIFFERENT, USAGE = 124, 3, 4, 2
GRACE, LAST_GRACE = 100, 10
QUICK = 90
HIGH = 100
MARK = "RP-CUT "
ROLL_LOCKS = ("root/grey-oracle.lock", "root/uat.lock")
LOADS = "perodua-rp-loads"
RP_DATABASE = "rp"
PROJECT_LABEL = "label=com.docker.compose.project="
SERVICE_LABEL = "label=com.docker.compose.service="
FOLDER_LABEL = "label=com.docker.compose.project.working_dir="
NO_RUN = "label=com.docker.compose.oneoff=False"
SHELL = (
    'PGPASSWORD="$DB_PASSWORD" exec odoo shell -c /etc/odoo/odoo.conf -d "$DB_NAME" --db_host="$DB_HOST"'
    ' --db_port="$DB_PORT" --db_user="$DB_USER" --no-http --log-level=warn'
)
PLACE = '--no-password --host="$DB_HOST" --port="$DB_PORT" --username="$DB_USER" --dbname="$DB_NAME"'
DUMP = f'PGPASSWORD="$DB_PASSWORD" exec pg_dump --format=custom {PLACE}'
SIZE = f"""PGPASSWORD="$DB_PASSWORD" exec psql -X -A -t -q {PLACE} -c "SELECT current_database() || ' ' || pg_database_size(current_database())\""""
NO_LOG = "services:\n  odoo:\n    logging:\n      driver: none\n"
A_TABLE = " TABLE DATA public ir_module_module"
OFF = ("PERODUA_MAIL=off", "PERODUA_DEMO_SEED=none", "PERODUA_DEMO_PERSONAS=0")
NOISE = (" Container ", " Network ", "Container ", "Network ")


class Occupied(Wrong):
    pass


class Silent(Wrong):
    pass


class Stopped(BaseException):
    def __init__(self, number):
        super().__init__(number)
        self.number = number


class Answer(NamedTuple):
    code: int
    out: str
    err: str

    def last(self):
        lines = [
            line.strip()
            for text in (self.out, self.err)
            for line in text.splitlines()
            if line.strip() and not line.startswith(NOISE)
        ]
        return lines[-1][:500] if lines else "it printed no text"


class Runner:
    def __init__(self, folder):
        self.folder = folder
        self.held = []
        self.ending = False
        self.deadline = None

    def listen(self):
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, self.stop)

    def stop(self, number, _):
        if not self.ending:
            self.ending = True
            raise Stopped(number)

    def limit(self, seconds):
        self.deadline = monotonic() + seconds

    def is_late(self):
        return self.deadline is None or monotonic() >= self.deadline

    def left(self, seconds):
        return seconds if self.deadline is None else max(1, min(seconds, self.deadline - monotonic()))

    def rest(self, seconds):
        sleep(seconds * PAUSE)

    def __call__(self, name, words, seconds, text=""):
        try:
            return self.start(name, words, seconds, text)
        except OSError as error:
            raise Wrong(f"{words[0]} does not run: {error.strerror}") from error

    def start(self, name, words, seconds, text):
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        places = [self.folder / f"{name}.{kind}" for kind in ("out", "err")]
        child = None
        with open(places[0], "wb") as out, open(places[1], "wb") as err:
            try:
                child = subprocess.Popen(
                    [str(word) for word in words],
                    stdin=subprocess.PIPE,
                    stdout=out,
                    stderr=err,
                    start_new_session=True,
                    pass_fds=self.held,
                )
                child.communicate(text.encode(), self.left(seconds))
                code = child.returncode
            except subprocess.TimeoutExpired:
                self.end(child)
                code = LATE
            except BaseException:
                if child:
                    self.end(child)
                raise
        answer = Answer(code, *(place.read_text(errors="replace") for place in places))
        if code == LATE:
            return answer._replace(err=answer.err + f"\nThe limit of {round(seconds)} seconds is over\n")
        return answer

    def end(self, child):
        for number, grace in ((signal.SIGTERM, GRACE), (signal.SIGKILL, LAST_GRACE)):
            with suppress(ProcessLookupError):
                os.killpg(child.pid, number)
            with suppress(subprocess.TimeoutExpired):
                child.wait(grace)
                return


def lock_file(name):
    base = ROOT / "run/lock"
    return (base if base.is_dir() else ROOT / "run") / f"{name}.lock"


def take(path):
    handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fcntl.fcntl(handle, fcntl.F_DUPFD_CLOEXEC, HIGH)
    except BlockingIOError:
        return None
    finally:
        os.close(handle)


def is_free(path):
    if not path.exists():
        return True
    handle = take(path)
    if handle is None:
        return False
    os.close(handle)
    return True


def object_in(text):
    start, end = text.find("{"), text.rfind("}")
    if start >= 0:
        with suppress(ValueError):
            return json.loads(text[start : end + 1])
    raise Wrong("The answer holds no JSON object")


class Service:
    def __init__(self, run, folder, project):
        self.run = run
        self.folder = folder
        self.project = project

    def call(self, name, *words, seconds=QUICK, text=""):
        script = self.folder / "rp-service.sh"
        if not script.is_file():
            raise Silent(f"There is no RP service in {self.folder}")
        return self.run(name, ["bash", script, *words, "--project", self.project, "--dir", self.folder], seconds, text)

    def good(self, name, *words, seconds=QUICK, fine=(0,), text=""):
        while True:
            answer = self.call(name, *words, seconds=seconds, text=text)
            if answer.code in fine:
                return answer
            reason = f"rp-service.sh {' '.join(map(str, words))} ended with {answer.code}: {answer.last()}"
            if answer.code != BUSY:
                raise Wrong(reason)
            if self.run.is_late():
                raise Occupied(reason)
            self.run.rest(10)

    def guard(self, action, domain, wait=30):
        words = ["tool", "guard", action, "--domain", domain]
        if action != "state":
            words += ["--wait", wait]
        answer = self.good("guard", *words, seconds=wait + QUICK)
        found = [line.strip() for line in answer.out.splitlines() if line.strip() in ("on", "off")]
        if not found:
            raise Wrong(f"The guard gave no state: {answer.last()}")
        return found[-1]

    def question(self, name):
        return object_in(self.good(f"sql-{name}", "tool", "sql", name).out)

    def owner(self, domain):
        return {"owner": None, "since": None, **self.question("owner").get(domain, {})}

    def open_runs(self, domain="forecast"):
        if domain == "demand":
            found = self.question("demand")
            return found["runs"] + found["requests"]
        return self.question("runs")["open"]

    def waiting(self, domain="forecast"):
        found = self.question("demand" if domain == "demand" else "waiting")
        return found["waiting"], found["refused"]

    def highest(self, domain="forecast"):
        return self.question("demand")["number"] if domain == "demand" else self.question("number")["forecast"]

    def proof(self):
        return object_in(self.good("proof", "tool", "proof", "show").out)

    def day(self, words, seconds, *, held=False):
        script, lock = self.folder / "rp-service.sh", ["--with-roll-lock"] if held else []
        words = ["tool", "day", *lock, "--project", self.project, "--dir", self.folder, "--", *words]
        return self.run("day", ["bash", script, *words], seconds)

    def typed_plans(self, *known, seconds=2100):
        return object_in(self.good("typed-plans", "tool", "typed-plans", *known, seconds=seconds).out)

    def background(self, action, *names, seconds=900):
        return self.good("background", "background", action, *names, seconds=seconds)

    def targets(self, day):
        return self.good("targets", "tool", "targets", day, "check", seconds=2 * QUICK, fine=(0, DIFFERENT))

    def comparison(self, seconds, domain="forecast"):
        more = [] if domain == "forecast" else ["--domain", domain]
        answer = self.good("comparison", "tool", "comparison", *more, seconds=seconds, fine=(0, DIFFERENT))
        return rules.judged(answer.code, object_in(answer.out), needs_rows=domain == "demand")

    def refresh(self, seconds):
        return self.call("load", "refresh", "--no-calculate", "--with-roll-lock", seconds=seconds)

    def trial(self, seconds):
        return self.good("trial", "refresh", "--dry-run", seconds=seconds)

    def backup(self, seconds):
        return self.good("backup", "backup", "--with-roll-lock", seconds=seconds)

    def api(self, action):
        return self.good("api", "api", action, seconds=300)

    def close(self, domain):
        return self.good("close", "owner", domain, "odoo", seconds=300)

    def save_key(self, login, secret):
        return self.good("gateway-key", "gateway-key", text=f"{login}:{secret}\n")

    def prove_key(self, *words):
        answer = self.good("gateway", "tool", "gateway", *words, seconds=2 * QUICK, fine=(0, USAGE))
        if answer.code:
            raise Wrong(f"The RP service in {self.folder} is of an older kit. First run rp-service.sh update from this kit")
        return answer.out.strip().rpartition("\n")[2]

    def prove_adapter(self, *words):
        return self.good("adapter", "tool", "adapter", *words, seconds=2 * QUICK).out.strip().rpartition("\n")[2]

    def timer(self, action, name):
        return self.good("timer", "timer", action, name, seconds=300)

    def status(self):
        return self.good("status", "status", seconds=300).out

    def stop(self):
        return self.good("stop", "stop", seconds=300)

    @contextmanager
    def alone(self):
        while (handle := take(lock_file(self.project))) is None:
            if self.run.is_late():
                raise Occupied("Another command of rp-service.sh runs")
            self.run.rest(5)
        self.run.held.append(handle)
        try:
            yield
        finally:
            self.run.held.remove(handle)
            os.close(handle)

    def events(self, database, seconds, *, write=False):
        name, folder = f"perodua-rp-cut-{self.project}-events", self.folder
        words = ["docker", "compose", "--project-name", self.project, "--project-directory", folder]
        words += ["--env-file", folder / "compose.env", "--file", folder / "beside.yml", "--file", folder / "service.yml"]
        words += ["run", "--rm", "--no-deps", "-T", "--name", name, "--entrypoint", "python", "refresh", "-"]
        words += ["--odoo", database, "--rp", RP_DATABASE, *(["--apply"] if write else [])]
        with self.alone():
            self.run("clear", ["docker", "rm", "--force", name], QUICK)
            answer = self.run("events", words, seconds, (HERE / "events.py").read_text())
        if answer.code:
            raise Wrong(f"The return of the Season Events ended with {answer.code}: {answer.last()}")
        return object_in(answer.out)

    def containers(self, *services):
        found = []
        for service in services or ("",):
            words = ["docker", "ps", "--quiet", "--filter", PROJECT_LABEL + self.project]
            answer = self.run("containers", words + (["--filter", SERVICE_LABEL + service] if service else []), QUICK)
            if answer.code:
                raise Wrong(f"Docker does not answer: {answer.last()}")
            found += answer.out.split()
        return found

    def started(self, service):
        found = self.containers(service)
        if len(found) != 1:
            raise Wrong(f"RP does not run one container {service}")
        words = ["docker", "inspect", "--format", "{{.State.StartedAt}}", found[0]]
        return self.run("started", words, QUICK).out.strip()

    def halt(self, *services):
        if found := self.containers(*services):
            answer = self.run("halt", ["docker", "stop", "-t", "60", *found], 300)
            if answer.code:
                raise Wrong(f"Docker did not stop the containers: {answer.last()}")
        return len(found)

    def answers(self, settings):
        address = f"http://127.0.0.1:{settings['RP_PORT']}{settings['RP_PREFIX']}/uiux/api/session/me"
        words = ["curl", "--silent", "--output", "/dev/null", "--write-out", "%{http_code}", "--max-time", "5"]
        words += ["--noproxy", "*", "--header", f"Host: {settings['RP_HOST']}", address]
        return self.run("answer", words, 30).out.strip()


class App:
    def __init__(self, run, folder, database, project):
        self.run = run
        self.folder = folder
        self.database = database
        self.name = f"perodua-rp-cut-{project}"

    def container(self, *more):
        words = ["docker", "ps", *more, "--filter", FOLDER_LABEL + str(self.folder), "--filter", SERVICE_LABEL + "odoo"]
        words += ["--filter", NO_RUN, "--format", '{{.ID}} {{.Label "com.docker.compose.project"}}']
        answer = self.run("app", words, QUICK)
        found = [line.split() for line in answer.out.splitlines() if line.strip()]
        if answer.code or len(found) != 1 or len(found[0]) != 2:
            raise Wrong(f"The App in {self.folder} does not have one container odoo")
        return found[0]

    def image(self):
        words = ["docker", "inspect", "--format", "{{.Config.Image}} {{.State.StartedAt}}", self.container()[0]]
        found = self.run("image", words, QUICK).out.split()
        if len(found) != 2:
            raise Wrong(f"Docker does not show the image of the App in {self.folder}")
        return found

    def compose(self, *files):
        _, project = self.container("--all")
        self.run("clear", ["docker", "rm", "--force", self.name], QUICK)
        words = ["docker", "compose", "--project-name", project]
        for file in (self.folder / "compose.yml", *files):
            words += ["--file", file]
        return [*words, "run", "--rm", "--no-deps", "-T", "--name", self.name]

    def size(self):
        answer = self.run("app-size", [*self.compose(), "odoo", "bash", "-c", SIZE], QUICK)
        database, _, size = (answer.out.strip().rpartition("\n")[2]).partition(" ")
        if answer.code or database != self.database or not size.isdigit():
            raise Wrong(f"The App does not say the size of {self.database}: {answer.last()}")
        return int(size)

    def dump(self, file, seconds):
        no_log = file.with_name("no-log.yml")
        no_log.write_text(NO_LOG)
        answer = self.run("dump", ["bash", "-c", 'exec "$@" > "$0"', file, *self.compose(no_log), "odoo", "bash", "-c", DUMP], seconds)
        if answer.code:
            file.unlink(missing_ok=True)
            raise Wrong(f"The backup of {self.database} ended with {answer.code}: {answer.last()}")
        found = self.run("dump-list", ["bash", "-c", 'exec "$@" < "$0"', file, *self.compose(no_log), "odoo", "pg_restore", "--list"], 900)
        if found.code or A_TABLE not in found.out:
            raise Wrong(f"The backup {file} cannot be read back: {found.last()}")

    def ask(self, script, command, seconds, secret="", **request):
        text = (HERE / script).read_text()
        return self.send(f"SECRET = {secret!r}\n{text}" if secret else text, command, seconds, **request)

    def send(self, text, command, seconds, **request):
        words = self.compose()
        for value in (*OFF, "RP_CUT=" + json.dumps({"database": self.database, **request})):
            words += ["-e", value]
        answer = self.run(f"app-{request['action']}", [*words, "odoo", *command], seconds, text)
        for line in reversed(answer.out.splitlines()):
            if line.startswith(MARK):
                return json.loads(line[len(MARK) :])
        raise Wrong(f"The App gave no answer to {request['action']} (exit {answer.code}): {answer.last()}")

    def tables(self, action, domain, seconds=QUICK, **request):
        return self.ask("odoo_tables.py", ("python3", "-"), seconds, action=action, domain=domain, **request)

    def look(self, domain):
        return self.tables("look", domain)

    def account(self, domain, name):
        return self.tables("account", domain, account=name)

    def module(self, domain, name):
        return self.tables("module", domain, module=name)

    def number_above(self, domain, floor, gap):
        return self.tables("number", domain, floor=floor, gap=gap)

    def guard_off(self, domain, wait):
        return self.tables("guard_off", domain, wait + QUICK, wait=wait)

    def end_sessions(self, domain):
        return self.tables("end_sessions", domain)["ended"]

    def give(self, domain, owner, address, drop=False):
        command, more = ("bash", "-c", SHELL), {"drop": True} if drop else {}
        return self.ask("odoo_owner.py", command, 300, action="owner", domain=domain, owner=owner, address=address, **more)

    def take_key(self, name, login, secret):
        return self.ask("odoo_key.py", ("bash", "-c", SHELL), 300, secret, action="key", account=name, login=login)
