import json
import sys
from pathlib import Path


def main(arguments):
    ledger = Path(arguments[arguments.index("--ledger") + 1])
    events = json.loads(ledger.read_text()) if ledger.exists() else []
    if "add" in arguments:
        events.append(json.loads(Path(arguments[-1]).read_text()))
        ledger.write_text(json.dumps(events))
    print(json.dumps({"events": len(events)}))


if __name__ == "__main__":
    main(sys.argv[1:])
