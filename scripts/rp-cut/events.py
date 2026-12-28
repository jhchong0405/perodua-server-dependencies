import os
import sys
from pathlib import Path
from runpy import run_module

from psycopg.conninfo import make_conninfo

os.environ["RP_SOURCE_DSN"] = make_conninfo(
    host=os.environ["SOURCE_HOST"],
    port=os.environ["SOURCE_PORT"],
    user=os.environ["SOURCE_USER"],
    dbname=os.environ["SOURCE_DATABASE"],
    password=Path(os.environ["SOURCE_PASSWORD_FILE"]).read_text().rstrip("\r\n"),
)
sys.argv[0] = "season_return"
run_module("tools.odoo_exit.season_return", run_name="__main__")
