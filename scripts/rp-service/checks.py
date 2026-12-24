import base64
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

USAGE = """checks.py keys FILE
checks.py subjects FILE
checks.py hub-entry HOST PREFIX   (the present value on the standard input)
checks.py rows                    (the data of pg_restore on the standard input)
checks.py roles FILE [ROLE]...    (the roles that the server has)
"""
KEY_FILE_LIMIT = 64 * 1024
KEY_BITS = 2048
PRIVATE = {"d", "p", "q", "dp", "dq", "qi", "oth", "k"}
SUBJECT = re.compile(r"[1-9][0-9]{0,11}")
SUBJECT_LIMIT = 5000
CLIENT = "rp"
CLIENT_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
CLIENT_NAME = re.compile(r"[A-Za-z0-9 ._()-]{1,40}")
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
HOST_NAME = re.compile(rf"{LABEL}(\.{LABEL})+")
URI = re.compile(r"[A-Za-z0-9._~:/?=&%+-]{1,512}")
URI_KEYS = ("redirect_uri", "post_logout_redirect_uri", "backchannel_logout_uri")
COPY = re.compile(rb"COPY (.+?) (?:\(.*\))? ?FROM stdin;\n")
COPY_END = b"\\.\n"
ROLE = r"[a-z_][a-z0-9_]*"
ROLE_LINE = re.compile(rf"(?:CREATE|ALTER) ROLE ({ROLE})(?: .*)?;")
MEMBER_LINE = re.compile(rf"GRANT ({ROLE}) TO ({ROLE})(?: .*)?;")
EMPTY = (
    "The input is empty. Without a value the hub uses the clients in its code (WOM and TMS),"
    " and a value with only rp removes them. Give the full present value,"
    " or {} when the hub must have no other client."
)


def single(items):
    found = {}
    for key, value in items:
        if key in found:
            raise ValueError(f"{key} is in the JSON text two times: one of them would be lost.")
        found[key] = value
    return found


def load(text):
    return json.loads(text, object_pairs_hook=single)


def number(text):
    return int.from_bytes(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)), "big")


def usable(item):
    return (
        item.get("kty") == "RSA"
        and isinstance(item.get("kid"), str)
        and item["kid"] != ""
        and item.get("use", "sig") == "sig"
        and item.get("alg", "RS256") == "RS256"
        and number(item["n"]).bit_length() >= KEY_BITS
        and number(item["e"]) > 1
    )


def keys(path):
    data = Path(path).read_bytes()
    if len(data) > KEY_FILE_LIMIT:
        raise ValueError("The answer of the hub is larger than a key file.")
    found = load(data.decode())
    items = found.get("keys") if isinstance(found, dict) else None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("The answer of the hub is not a list of keys.")
    if any(PRIVATE & item.keys() for item in items):
        raise ValueError("The answer of the hub holds a private key.")
    count = sum(usable(item) for item in items)
    if not count:
        raise ValueError("The hub gives no RSA key for signatures.")
    return count


def subjects(path):
    names = Path(path).read_text().replace(",", " ").split()
    wrong = sum(not SUBJECT.fullmatch(name) for name in names)
    if wrong:
        raise ValueError(f"{wrong} entries of the file are not numbers of Odoo users.")
    if not names:
        raise ValueError("The file has no number of an Odoo user.")
    names = sorted(set(names), key=int)
    if len(names) > SUBJECT_LIMIT:
        raise ValueError(f"The file has more than {SUBJECT_LIMIT} numbers.")
    return ",".join(names)


def https(value):
    if not isinstance(value, str) or not URI.fullmatch(value):
        return False
    parts = urlsplit(value)
    try:
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.username is None
        and parts.password is None
        and port != 0
        and parts.netloc == parts.netloc.lower()
        and HOST_NAME.fullmatch(parts.hostname or "") is not None
    )


def check(client, entry):
    if not CLIENT_ID.fullmatch(client):
        raise ValueError(f"The client id {client!r} is not valid. The hub then accepts no client.")
    if not isinstance(entry, dict):
        raise ValueError(f"The entry {client} is not a JSON object. The hub then accepts no client.")
    name = entry.get("name", client.upper())
    if not isinstance(name, str) or not CLIENT_NAME.fullmatch(name):
        raise ValueError(f"The name of the entry {client} is not valid. The hub then accepts no client.")
    for key in URI_KEYS:
        if key == "backchannel_logout_uri" and not entry.get(key):
            continue
        if not https(entry.get(key)):
            raise ValueError(f"{key} of the entry {client} is not valid. The hub then accepts no client.")


def present(text):
    if not text.strip():
        raise ValueError(EMPTY)
    found = load(text)
    if not isinstance(found, dict):
        raise ValueError("The input is not a JSON object.")
    for client, entry in found.items():
        check(client, entry)
    return found


def merge(before, entry):
    return {**before, CLIENT: entry}


def hub_entry(host, prefix, text):
    before = present(text)
    home = f"https://{host}{prefix}"
    entry = {
        "name": "RP",
        "redirect_uri": f"{home}/uiux/api/handover/callback",
        "post_logout_redirect_uri": f"{home}/app/",
        "backchannel_logout_uri": f"{home}/uiux/api/handover/backchannel-logout",
    }
    check(CLIENT, entry)
    result = json.dumps(merge(before, entry), ensure_ascii=False)
    after = present(result)
    changed = sorted(name for name in before if after.get(name) != before[name])
    if changed:
        raise ValueError(
            "These entries of the input would be lost or changed: " + ", ".join(changed) + "."
        )
    return result


def rows(stream):
    found = {}
    name = None
    for line in stream:
        if name is None:
            if match := COPY.fullmatch(line):
                name = match[1].decode()
                found[name] = 0
        elif line == COPY_END:
            name = None
        else:
            found[name] += 1
    if name is not None:
        raise ValueError(f"The dump ends inside the table {name}.")
    if not found:
        raise ValueError("The dump has no table.")
    return "\n".join(f"{table} {found[table]}" for table in sorted(found))


def roles(path, present):
    wanted = []
    for line in Path(path).read_text().splitlines():
        match = ROLE_LINE.fullmatch(line) or MEMBER_LINE.fullmatch(line)
        if match and not set(match.groups()) <= set(present):
            wanted.append(line)
    if any("PASSWORD" in line for line in wanted):
        raise ValueError("The file of the roles holds a password.")
    return "\n".join(wanted)


def main(arguments):
    if len(arguments) == 2 and arguments[0] == "keys":
        return keys(arguments[1])
    if len(arguments) == 2 and arguments[0] == "subjects":
        return subjects(arguments[1])
    if len(arguments) == 3 and arguments[0] == "hub-entry":
        return hub_entry(arguments[1], arguments[2], sys.stdin.read())
    if arguments == ["rows"]:
        return rows(sys.stdin.buffer)
    if len(arguments) >= 2 and arguments[0] == "roles":
        return roles(arguments[1], arguments[2:])
    sys.stderr.write(USAGE)
    raise SystemExit(2)


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:]))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        sys.exit(f"ERROR: {error}")
