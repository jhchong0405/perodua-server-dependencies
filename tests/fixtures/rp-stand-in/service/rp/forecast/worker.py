import argparse
import base64
import os
import signal
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import psycopg


def say(*words):
    print(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S}Z", *words, file=sys.stderr, flush=True)


def databases():
    for name in ("RP_ADMIN_DSN", "RP_DSN", "RP_SOURCE_DSN"):
        with psycopg.connect(os.environ[name], connect_timeout=5) as conn:
            conn.execute("SELECT 1")


def send():
    key = Path(os.environ["RP_GATEWAY_KEY"]).read_text().strip()
    request = urllib.request.Request(
        os.environ["RP_GATEWAY_URL"] + "/batches",
        data=b"{}",
        headers={"Authorization": "Basic " + base64.b64encode(key.encode()).decode()},
    )
    with urllib.request.urlopen(request, timeout=5) as reply:
        reply.read()


def main():
    argparse.ArgumentParser(description="Stand-in of the worker").parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    databases()
    say("The run worker of rp works.")
    silent = False
    while True:
        try:
            databases()
            send()
        except (OSError, psycopg.Error) as error:
            if not silent:
                say("ALARM forecast-feed SILENT:", f"Odoo does not answer ({type(error).__name__}).")
            silent = True
        else:
            if silent:
                say("CLEAR forecast-feed SILENT")
            silent = False
        time.sleep(1)


if __name__ == "__main__":
    main()
