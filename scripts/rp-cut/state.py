import json
import os
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import mkstemp

import rules
from rules import Wrong

SCHEMA = "rp.cut/1"
OPEN = ("running", "failed", "stopped")


def write(path, value):
    descriptor, name = mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as file:
            json.dump(value, file, indent=1)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class State:
    def __init__(self, folder):
        self.folder = folder
        self.path = folder / "state.json"
        self.data = rules.read_json(self.path) if self.path.exists() else {}
        if self.data and self.data.get("schema") != SCHEMA:
            raise Wrong(f"{self.path} is not a state file of rp-cut.sh")

    @property
    def command(self):
        return self.data.get("command")

    @property
    def result(self):
        return self.data.get("result")

    @property
    def facts(self):
        return self.data["facts"]

    def is_open(self):
        return self.result in OPEN

    def is_done(self, name):
        return self.data.get("steps", {}).get(name, {}).get("state") == "done"

    def is_begun(self, name):
        return name in self.data.get("steps", {})

    def save(self, *, is_necessary=False):
        try:
            write(self.path, self.data)
            return True
        except OSError as error:
            if is_necessary:
                raise Wrong(f"Cannot write {self.path}: {error.strerror}") from error
            print(f"WARNING: cannot write {self.path}: {error.strerror}", file=sys.stderr)
            return False

    def file_away(self):
        place = self.folder / "runs"
        with suppress(OSError):
            place.mkdir(mode=0o700, exist_ok=True)
            write(place / f"{self.data['run']}-{self.data['command']}.json", self.data)

    def begin(self, command, *, cause=None, before=None, **facts):
        begun = rules.now()
        if self.data:
            self.file_away()
        self.data = {
            "schema": SCHEMA,
            "command": command,
            "run": begun.strftime("%Y%m%d-%H%M%S"),
            "result": "running",
            "begun": rules.shown(begun),
            "ended": None,
            "cause": cause,
            "before": before,
            "pid": os.getpid(),
            "steps": {},
            "facts": facts,
        }
        self.save(is_necessary=command != "abort")

    def go_on(self):
        self.data.update(result="running", ended=None, pid=os.getpid())
        self.save()

    def note(self, **facts):
        self.facts.update(facts)
        return self.save()

    def put(self, data):
        self.data = data or {}
        if data:
            self.save()
        else:
            self.path.unlink(missing_ok=True)

    def step(self, name, state, found=None, seconds=None):
        held = self.data["steps"].setdefault(name, {"tries": 0})
        if state == "started":
            held.update(state=state, started=rules.shown(rules.now()), ended=None, tries=held["tries"] + 1)
        else:
            held.update(state=state, ended=rules.shown(rules.now()), seconds=seconds, found=found)
        can_go_blind = self.command == "abort" or self.facts.get("lost")
        self.save(is_necessary=state == "started" and not can_go_blind)

    def forget_steps(self, *names):
        for name in names or tuple(self.data["steps"]):
            self.data["steps"].pop(name, None)

    def end(self, result, cause=None):
        self.data.update(result=result, ended=rules.shown(rules.now()), cause=cause or self.data["cause"])
        return self.save()
