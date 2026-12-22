# RP service

The RP service shows the pages of RP from its own database, beside the App on the
App server. It reads only. Users open it at `https://stgiss.perodua.com.my/rp/`
and sign in through the hub in the App. A refresh each night copies the data of
the App into a new database and then puts that database into service.

| Part | Where |
| --- | --- |
| Folder | `/opt/perodua-rp` |
| Compose project | `perodua-rp`: `db`, `migrate`, `api`, `web`, and `refresh` while it runs |
| Port | `127.0.0.1:18762`, only for nginx on the same server |
| Timers | `perodua-rp-refresh.timer` (02:30 KL time), `perodua-rp-keys.timer` (each 5 minutes) |
| Locks | One command of `rp-service.sh` at a time. `install`, `update` and `refresh` do not start while a roll holds `/root/grey-oracle.lock` or `/root/uat.lock` |

`rp-service.sh` asks no question and needs no typed secret. Each command that
changes something takes `--dry-run`. The exit codes are 0 (done), 1 (error),
2 (usage) and 3 (another command or a roll runs).

## 1. Make the images (on the Mac)

The commit of the application must be on `origin/master`.

1. Copy the files of the commit into the kit:

   ```bash
   bash scripts/rp-image.sh files COMMIT
   ```

2. Commit the files in the kit when they changed.
3. Check, then build and push:

   ```bash
   bash scripts/rp-image.sh build COMMIT --dry-run
   bash scripts/rp-image.sh build COMMIT > /tmp/release.env
   ```

4. Copy the four lines of `/tmp/release.env` into `scripts/rp-service/release.env`
   and commit the kit.

The push uses the saved Docker login of the Mac. The three images are the service,
the refresh and the database (PostgreSQL 16). The web image is not built: the
service uses the web image that the App runs.

## 2. Install (on the App server)

Get the kit with the new `release.env` on the server. Root needs the saved
pull-only login to the registry, as for a roll.

1. Read what the command will do:

   ```bash
   cd scripts
   sudo bash rp-service.sh install --dry-run
   ```

2. Install:

   ```bash
   sudo bash rp-service.sh install
   ```

The defaults are the values of the hub on `/dev`. For other values, copy
`rp-service.env.example` to a file, change the lines, and add `--config FILE`.
The script saves the settings in `/opt/perodua-rp/rp-service.env`.

| Setting | Meaning |
| --- | --- |
| `RP_HOST`, `RP_PREFIX` | The public host name and the path of the pages |
| `RP_PORT` | The port on `127.0.0.1` |
| `RP_ISSUER` | The public address of the hub, which ends with `/uiux/api/oidc` |
| `RP_HUB_BASE` | The same hub on this server, for the public keys |
| `RP_APP_DIR` | The folder of the App: its web image, its database host and its password file |
| `RP_SOURCE_DATABASE`, `RP_COMPANY` | The database and the company that the refresh reads |
| `RP_DB_MEMORY` and the other `_MEMORY` lines | The memory limit of each container |
| `RP_REFRESH_TIME` | The time of the refresh, KL time |

The database makes its two passwords at its first start and keeps them in Docker
volumes. The refresh container is the only one with a way to the database server
of the App. It reads the password file of the App, mounted read only.

## 3. First refresh

```bash
sudo bash rp-service.sh refresh --dry-run
sudo bash rp-service.sh refresh
sudo bash rp-service.sh status
```

The dry run loads and checks the data and then removes it. `status` must show
`Refresh:  done`. The report is `/opt/perodua-rp/reports/last.json`. When a step
fails, the pages keep the data of the last good refresh. A warning about the report
file means that the refresh is complete and only its report is missing.

## 4. Publish the pages

1. Add this line to `/etc/perodua-https/routes.conf`:

   ```
   stgiss.perodua.com.my   /rp/   18762   http,rp
   ```

2. The live nginx file has changes that a person made by hand. The table now
   holds them. Make sure that the table has the line `* timeout 2520`, and that
   each `/dev/` route has the option `snippet=perodua-dev-close`. The file
   `tests/fixtures/grey-routes-1222.conf` is the complete table of 2026-12-22.
3. Run:

   ```bash
   sudo bash https.sh apply
   ```

`apply` stops and names the lines when the new file would lose a change made by
hand. Correct the table then. Do not use `--discard-changes` for these lines.

The option `rp` keeps the path, limits a request body to 64 KB, and turns off the
access log of the sign-out address of the hub on each host of the table, because
that address holds a token.

## 5. Allow list

A user signs in only when the list has the user's number in Odoo (the `id` of
`res.users`). Before the first list, nobody can sign in.

1. Write the numbers into a file, one on each line.
2. Run:

   ```bash
   sudo bash rp-service.sh allow FILE --dry-run
   sudo bash rp-service.sh allow FILE
   ```

The file replaces the full list. Each refresh loads the list again.

## 6. Hub entry

The hub reads its clients from the system parameter
`perodua_client_stable.oidc_clients` in the database of the App. One entry that
is not valid turns off all clients, so `hub-entry` makes the new value and writes
nothing.

1. Read the present value of the parameter and save it in the file
   `oidc_clients.before`. Keep this file: it is the way back.
2. Make the new value:

   ```bash
   bash rp-service.sh hub-entry < oidc_clients.before > oidc_clients.after
   ```

3. Write `oidc_clients.after` into the parameter.
4. Sign in to WOM and to TMS once.

The command stops when the input is empty, when an entry is not valid, or when an
entry would be lost or changed. When the parameter does not exist, the hub uses
the WOM and TMS entries of its code. Then write these entries as the input first,
or WOM and TMS lose their sign-in.

## 7. Checks after the install

| Check | Expected |
| --- | --- |
| `sudo bash rp-service.sh status` | `Answer: 401`, one key or more, the number of users, `Refresh: done`, two active timers |
| `https://stgiss.perodua.com.my/rp/` | The pages of RP |
| `https://stgiss.perodua.com.my/rp/v1/` | 404 |
| `https://stgiss.perodua.com.my/dev/app/` | A redirect to `/uat/app/`, as before |
| `docker ps --filter label=com.docker.compose.project=perodua-rp` | Only `web` has a port, on `127.0.0.1` |
| Sign in with a user of the list | The page opens |
| Sign in with another user | The sign-in is refused |
| Sign out, then search the nginx logs for `id_token_hint` | No line of the sign-out |

## Update

```bash
sudo bash rp-service.sh update --dry-run
sudo bash rp-service.sh update
```

`update` reads `release.env` again. It also reads the web image of the App again:
run it after a roll that changes the web image. When the new release does not
start, the last good one runs again and the command ends with 1. The containers
have 900 seconds to start (`PERODUA_RP_UP` in the environment) and then 180
seconds to give the first answer (`PERODUA_RP_WAIT`).

A release that changed the RP database cannot go back to an older image on the
same data. In that case run `uninstall --purge --confirm perodua-rp`, `install`
with the old `release.env`, `refresh` and `allow`.

## Way back

Do the steps from the outside to the inside.

1. Write the saved `oidc_clients.before` into the parameter of the hub.
2. Remove the `/rp/` line from the table and run `sudo bash https.sh apply`.
3. Stop or remove the service:

   | To | Run |
   | --- | --- |
   | Stop it and start it later with `update` | `sudo bash rp-service.sh stop` |
   | Remove it and keep the data and the user list | `sudo bash rp-service.sh uninstall --confirm perodua-rp` |
   | Remove it with its data | `sudo bash rp-service.sh uninstall --purge --confirm perodua-rp` |

The App and its database do not change in any of these steps.

## Change from the hub on /dev to the hub on /uat

Only the settings change. Write a file with these lines:

```
RP_ISSUER=https://stgiss.perodua.com.my/uat/uiux/api/oidc
RP_HUB_BASE=http://127.0.0.1:8111/uat
RP_APP_DIR=/opt/perodua-app-uat
RP_SOURCE_DATABASE=perodua_uat
```

1. Run `sudo bash rp-service.sh update --config FILE`.
2. Run `sudo bash rp-service.sh refresh`.
3. Run `allow` with the user numbers of the other database: a number is a
   different person there.
4. Do step 6 for the parameter of the other database.

## When something is wrong

| `status` shows | Do |
| --- | --- |
| `Answer: 000` or `502` | `sudo docker logs` of the `api` container, then `update` |
| `Keys: none` or an old time | `sudo bash rp-service.sh keys`. The App must run |
| `Refresh: failed` | `sudo journalctl -u perodua-rp-refresh.service`, correct the cause, then `refresh` |
| `Refresh: skipped` | A roll ran at that time. Run `refresh` after the roll |
| `Refresh: stopped before its end` | The server or the command stopped. Run `refresh` |
