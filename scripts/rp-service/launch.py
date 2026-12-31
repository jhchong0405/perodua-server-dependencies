import os
import sys
from importlib.util import find_spec
from pathlib import Path

from psycopg.conninfo import make_conninfo

REFRESH = "rp.refresh"
NAMED = {
    "worker": "rp.forecast.worker",
    "guard": "tools.odoo_exit.domain_guard",
    "comparison": "rp.forecast.comparison",
    "proof": "rp.forecast.proof",
    "changes": "rp.interfaces.change_worker",
    "demand-load": "rp.interfaces.demand_load",
    "demand-comparison": "rp.forecast.demand_comparison",
    "day": "tools.odoo_exit.day_switch",
    "page-rights": "tools.odoo_exit.page_rights",
}


def chosen(arguments):
    if arguments and arguments[0] in NAMED:
        return NAMED[arguments[0]], arguments[1:]
    return REFRESH, arguments


def present(module):
    sys.path.insert(0, os.getcwd())
    try:
        return find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def main():
    module, arguments = chosen(sys.argv[1:])
    if module != REFRESH and not present(module):
        sys.exit(f"This release of RP does not have {module}.")
    password = Path(os.environ["SOURCE_PASSWORD_FILE"]).read_text().rstrip("\r\n")
    os.environ["RP_SOURCE_DSN"] = make_conninfo(
        host=os.environ["SOURCE_HOST"],
        port=os.environ["SOURCE_PORT"],
        user=os.environ["SOURCE_USER"],
        dbname=os.environ["SOURCE_DATABASE"],
        password=password,
    )
    os.execv(sys.executable, [sys.executable, "-m", module, *arguments])


if __name__ == "__main__":
    main()
