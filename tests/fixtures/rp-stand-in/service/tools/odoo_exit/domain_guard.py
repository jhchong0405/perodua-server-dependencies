import argparse
import os

import psycopg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("on", "off", "state"))
    parser.add_argument("--domain", required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--wait", type=int, default=60)
    options = parser.parse_args()
    with psycopg.connect(os.environ["RP_SOURCE_DSN"], connect_timeout=5) as conn:
        if conn.info.dbname != options.database:
            raise ValueError("Select the intended database.")
        conn.execute("CREATE TABLE IF NOT EXISTS kit_guard(domain text)")
        if options.action != "state":
            conn.execute("DELETE FROM kit_guard WHERE domain=%s", (options.domain,))
        if options.action == "on":
            conn.execute("INSERT INTO kit_guard VALUES (%s)", (options.domain,))
        found = conn.execute("SELECT EXISTS(SELECT FROM kit_guard WHERE domain=%s)", (options.domain,)).fetchone()[0]
    print("on" if found else "off")


if __name__ == "__main__":
    main()
