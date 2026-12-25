import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

HOST = os.environ.get("RP_WEB_ORIGIN", "").removeprefix("https://")


def connect(dsn):
    while True:
        try:
            return psycopg.connect(dsn, connect_timeout=5)
        except psycopg.OperationalError:
            time.sleep(1)


def access(conn):
    names = os.environ["RP_HUB_SUBJECTS"].split(",")
    conn.execute("DELETE FROM kit_check.subject")
    conn.execute("INSERT INTO kit_check.subject SELECT unnest(%s::text[])", (names,))
    print("Users who may sign in:", len(names))


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(401 if self.headers.get("Host") == HOST else 403)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *arguments):
        pass


def main(action):
    if action == "serve":
        with connect(os.environ["RP_DSN"]) as conn:
            conn.execute("SELECT 1")
        ThreadingHTTPServer(("0.0.0.0", 8080), Answer).serve_forever()
    with connect(os.environ["RP_ADMIN_DSN"]) as conn:
        if action == "migrate":
            conn.execute("CREATE SCHEMA IF NOT EXISTS kit_check")
            conn.execute("CREATE TABLE IF NOT EXISTS kit_check.subject(name text)")
            conn.execute("CREATE TABLE IF NOT EXISTS kit_check.part(id int)")
            conn.execute("CREATE SCHEMA IF NOT EXISTS rp")
            conn.execute("CREATE TABLE IF NOT EXISTS rp.archive(hash text)")
            conn.execute("GRANT USAGE ON SCHEMA rp TO rp_app")
            conn.execute("GRANT SELECT ON rp.archive TO rp_app")
        access(conn)


if __name__ == "__main__":
    main(sys.argv[1])
