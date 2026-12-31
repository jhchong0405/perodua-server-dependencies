import json
import os
import sys
import tempfile
from pathlib import Path

given, shell = globals()["GIVEN"], globals()["env"]
if shell.cr.dbname != given["database"]:
    raise SystemExit("The App uses another database.")
with tempfile.TemporaryDirectory() as folder:
    place = Path(folder)
    for name, text in given["files"].items():
        (place / name).parent.mkdir(parents=True, exist_ok=True)
        (place / name).write_text(text, encoding="utf-8")
    os.environ.update({name: str(place / file) for name, file in given["places"].items()})
    os.environ.update(given["words"])
    sys.path.insert(0, folder)
    exec(compile(given["program"], "rp-day", "exec"), {"env": shell, "__name__": "__main__"})
    answer = place / given["answer"]
    print("RP-CUT " + json.dumps({"text": answer.read_text(encoding="utf-8")}), flush=True)
