import os
import sys
from pathlib import Path

from psycopg.conninfo import make_conninfo


def main():
    password = Path(os.environ["SOURCE_PASSWORD_FILE"]).read_text().rstrip("\r\n")
    os.environ["RP_SOURCE_DSN"] = make_conninfo(
        host=os.environ["SOURCE_HOST"],
        port=os.environ["SOURCE_PORT"],
        user=os.environ["SOURCE_USER"],
        dbname=os.environ["SOURCE_DATABASE"],
        password=password,
    )
    os.execv(sys.executable, [sys.executable, "-m", "rp.refresh", *sys.argv[1:]])


if __name__ == "__main__":
    main()
