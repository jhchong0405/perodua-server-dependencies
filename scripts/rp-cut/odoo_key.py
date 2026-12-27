import json
import os

shell, secret = globals()["env"], globals()["SECRET"]
asked = json.loads(os.environ["RP_CUT"])
if shell.cr.dbname != asked["database"]:
    raise SystemExit("The App uses another database.")
account = shell.ref(asked["account"], raise_if_not_found=False)
if not account or account._name != "res.users" or not account.active or account.login != asked["login"]:
    raise SystemExit(f"The App has no active account {asked['login']}.")
try:
    account.password = secret
    shell.cr.commit()
except Exception as error:
    raise SystemExit(f"The App did not take the key ({type(error).__name__}).") from None
print("RP-CUT " + json.dumps({"login": asked["login"]}), flush=True)
