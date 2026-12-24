import hashlib
import json
import os
import sys

import psycopg
from psycopg import sql

MARK = {"schema": "rp.refresh-database/1", "live": "rp", "kind": "viewer", "run": "stand-in"}


def main(arguments):
    report = arguments[arguments.index("--report") + 1]
    with psycopg.connect(os.environ["RP_SOURCE_DSN"], connect_timeout=5) as source:
        try:
            rows = source.execute("SELECT id FROM part ORDER BY id").fetchall()
        except psycopg.Error as error:
            print("copy failed", type(error).__name__, flush=True)
            return 1
    content = json.dumps(rows).encode()
    digest = hashlib.sha256(content).hexdigest()
    with open(os.path.join(os.environ["RP_ARCHIVE_ROOT"], digest + ".sqlite"), "wb") as file:
        file.write(content)
    if "--dry-run" not in arguments:
        with psycopg.connect(os.environ["RP_ADMIN_DSN"]) as conn:
            conn.execute("DELETE FROM kit_check.part")
            conn.cursor().executemany("INSERT INTO kit_check.part VALUES (%s)", rows)
            conn.execute("DELETE FROM rp.archive")
            conn.execute("INSERT INTO rp.archive VALUES (%s)", (digest,))
            conn.execute(sql.SQL("COMMENT ON DATABASE rp IS {}").format(sql.Literal(json.dumps(MARK))))
    with psycopg.connect(os.environ["RP_DSN"]) as conn:
        conn.execute("SELECT 1")
    with open(report, "w") as file:
        json.dump({"rows": len(rows), "arguments": arguments}, file)
    print("copy done rows=%d" % len(rows), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
