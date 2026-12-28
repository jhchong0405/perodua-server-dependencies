import json
import os
import sys

import psycopg


def rows(name, table):
    with psycopg.connect(os.environ[name], connect_timeout=5) as conn:
        return {number for (number,) in conn.execute(f"SELECT id FROM {table}")}


def main():
    different = len(rows("RP_ADMIN_DSN", "kit_check.part") ^ rows("RP_SOURCE_DSN", "part"))
    print(json.dumps({"different": different, "arguments": sys.argv[1:]}))
    return 2 if different else 0


if __name__ == "__main__":
    sys.exit(main())
