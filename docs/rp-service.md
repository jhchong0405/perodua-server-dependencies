# RP service

The RP service shows the pages of RP from its own database, beside the App on the
App server. It reads only. Users open it at `https://stgiss.perodua.com.my/rp/`
and sign in through the hub in the App. A refresh each night copies the data of
the App into a new database and then puts that database into service.

| Part | Where |
| --- | --- |
| Folder | `/opt/perodua-rp` |
| Compose project | `perodua-rp`: `db`, `migrate`, `api`, `web`, and `refresh` while it runs. With `RP_WORKER=on` also `worker`, and beside it `changes` with `RP_CHANGES=on`, `jobs` with `RP_JOBS=on`, `timed` with `RP_TIMED=on` and `wom_people` with `RP_WOM_PEOPLE=on` |
| Port | `127.0.0.1:18762`, only for nginx on the same server |
| Timers | `perodua-rp-refresh.timer` (02:30 KL time, and 04:30 when the refresh of 02:30 is missing), `perodua-rp-keys.timer` (each 5 minutes). `perodua-rp-backup.timer` and `perodua-rp-alarms.timer` are off by default |
| Locks | One command of `rp-service.sh` for each service at a time. One `refresh`, `backup` or `restore` at a time on the server. `install`, `update`, `refresh`, `backup` and `restore` do not start while a roll holds `/root/grey-oracle.lock` or `/root/uat.lock` |

This page names the service of `/dev`. A second service for the App of `/uat` runs
beside it: see [A second service for /uat](#a-second-service-for-uat).

`rp-service.sh` asks no question and needs no typed secret. Each command that
changes something takes `--dry-run`. The exit codes are 0 (done), 1 (error),
2 (usage) and 3 (another command, a load of the other service or a roll runs).
`tool comparison` also has 4 (a difference).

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

4. Copy the five lines of `/tmp/release.env` into `scripts/rp-service/release.env`
   and commit the kit.

`RP_ORACLE_QUERIES` has the digest of each demand query (`rp_pos_demand_*`) in the
Oracle adapter of the commit, with the database link `ENTGP2`. RP reads Oracle only when
the running adapter has the same queries. Keep this line when you merge two kit branches.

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
| `RP_SOURCE_DATABASE`, `RP_COMPANY` | The database and the company that the refresh reads. The database must be the `DB_NAME` of the App in `RP_APP_DIR` |
| `RP_DB_MEMORY` | The memory limit of the database, 4g or more. With as many rows as `/dev`, a refresh needs more than 1 GB in its step `documents`. Above the limit the kernel stops the database: the refresh fails, the pages keep the old data, and they are away for some seconds |
| `RP_REFRESH_MEMORY` | The memory limit of a refresh: 3g for a new service. A service of an older kit keeps its saved value, 2g. Raise it with `update --config FILE` |
| The other `_MEMORY` lines | The memory limit of each container |
| `RP_REFRESH_TIME` | The time of the refresh, KL time. The timer starts again 2 hours later |
| `RP_REFRESH_LIMIT` | The longest time of a refresh in whole minutes, 5 to 600 (default 60). A refresh that runs longer is stopped. A service with a proof of the forecasts (`reports/forecast-proof.json`) needs 120, because the proof is a part of the refresh. The end of a refresh and `status` warn when it used more than three quarters of the limit |
| `RP_REFRESH_WITHOUT` | The page sets that each refresh leaves out, with one space between the names. Empty (default): all sets. See [Leave out page sets](#leave-out-page-sets) |
| `RP_FREE_DISK` | The free space that the disk must have before a refresh, a backup, a restore and a pull. Below it the command stops |
| `RP_BACKUP_TIME` | The time of the backup, KL time, when its timer is on (default 01:00). The timer starts again 2 hours later |
| `RP_BACKUP_KEEP` | The number of backup files that stay, 1 to 365 (default 7) |
| `RP_WORKER` | `on` or `off` (default). See [The worker](#the-worker) |
| `RP_WORKER_MEMORY` | The memory limit of the worker (default 1g) |
| `RP_GATEWAY_URL` | The address of the Gateway of the App in the network of the App: `http://odoo:8069/perodua/api/v1`. Empty by default |
| `RP_ADAPTER_URL` | The address of the Oracle adapter of this App by the name of its container, such as `http://perodua-oracle-adapter2:8793`. Empty (default): RP reads nothing from Oracle. See [The Oracle adapter](#the-oracle-adapter) |
| `RP_CHANGES` | `on` or `off` (default). `on` runs the container `changes`: it reads the changes of the App at once and compares the records of both sides. It needs the worker |
| `RP_CHANGES_MEMORY` | The memory limit of `changes` (default 384m) |
| `RP_JOBS` | `on` or `off` (default). `on` runs the container `jobs`: the interface jobs of RP and the queue of its Gateway. It needs the worker. A job works only when RP owns its domain |
| `RP_JOBS_MEMORY` | The memory limit of `jobs` (default 384m) |
| `RP_TIMED` | `on` or `off` (default). `on` runs the container `timed`: the work of RP that has a time. It needs the worker |
| `RP_TIMED_MEMORY` | The memory limit of `timed` (default 384m) |
| `RP_WOM_PEOPLE` | `on` or `off` (default). `on` runs the container `wom_people`: it sends the users of RP to WOM. It needs the worker and `RP_WOM_ENDPOINT` |
| `RP_PEOPLE_MEMORY` | The memory limit of `wom_people` (default 256m) |
| `RP_WOM_ENDPOINT` | The address of WOM, the same as in the App: `https://HOST/api`. Empty by default. See [WOM](#wom) |
| `RP_RPPC_MODE` | `off`, `mock` or empty (default). The mode of the interface to the RPPCs in `jobs` and `timed` |
| `RP_POWER_RANGE`, `RP_BATCH_RANGE` | The own numbers of RP, `FROM-TO`, for POWER and for the batches to Oracle. Empty by default. `rp-day.sh` gives them to an owner day |

When the server has no memory left, the kernel stops the containers of this
service before the App. The database has at most 2 CPUs and the refresh 1 CPU.

The database makes its two passwords at its first start and keeps them in Docker
volumes. Only the refresh container, the worker, `changes`, `jobs`, `timed` and `wom_people` have a way out of the
networks of the service. Only the first three read the password file of the App, mounted read only.

## 3. First refresh

```bash
df -h /var/lib/docker
sudo bash rp-service.sh refresh --dry-run
sudo bash rp-service.sh refresh
sudo bash rp-service.sh refresh
sudo bash rp-service.sh status
df -h /var/lib/docker
```

The second refresh shows the usual size: from then on the live and the previous
database are both on the disk. A refresh holds two more databases while it runs.
Set `RP_FREE_DISK` to more than the space that these two need. With as many rows as `/dev`
one database has about 1.3 GB, a service keeps about 4.5 GB, and a refresh takes about
2.6 GB more while it runs.

The dry run loads and checks the data and then removes it. `status` must show
`Refresh:  done`. The report is `/opt/perodua-rp/reports/last.json`, and the report of
the last good refresh before it is `last.good.json`. When a step fails before the swap, the pages keep the data of the last good refresh. A warning about the report
file means that the refresh is complete and only its report is missing. A warning about
a stop after the swap means that the new data is live.

### Leave out page sets

A refresh loads the documents of the App in page sets and compares each page of them with the
App. A page set that no user of RP needs yet only makes the refresh longer. `RP_REFRESH_WITHOUT`
names the sets that a refresh leaves out:

```bash
echo 'RP_REFRESH_WITHOUT=stock export' | sudo tee /root/rp-sets.env
sudo bash rp-service.sh update --config /root/rp-sets.env --dry-run
sudo bash rp-service.sh update --config /root/rp-sets.env
sudo bash rp-service.sh refresh
```

- The names are those of the release. A wrong name stops `install` and `update` with the list of
  the right names. A set that needs a named one is left out too, and the message names it.
- The pages of these sets are closed in RP from the next refresh on. A user opens them in the
  App. The other pages do not change.
- `update` loads nothing by itself. The next refresh follows the setting: the nightly one, a
  refresh by hand, a dry run and the load of a cut.
- `refresh --all` loads all sets one time. The next refresh follows the setting again.
- `status` shows `Left out:` with the names, and it says when the running data is different.
- While RP owns a domain, its sets stay. The forecasts need `planning` and `partners`, and the
  demand history needs `parts`, with the sets that these three need: `lookups` and `parts`.
  `update` and each refresh ask for the owner and refuse such a name. A refresh asks the App too,
  because a cut changes the owner there first. Without an answer of one of the two, a refresh with
  this setting does not start: correct the cause, or run `refresh --all`. `update` loads nothing,
  so without an answer it keeps only the sets of the forecasts and of the demand history.
- For a domain that this kit does not know, the setting must be empty. This is also so when Odoo
  keeps the data of a domain and only its pages are in RP (owner `pages`).
- A cut stops when the last refresh closed pages that were open before. After the first refresh
  with a new name, run a second one before a cut.

## 4. Publish the pages

The live nginx file has changes that a person made by hand. First the table takes
these changes, without the line of RP. `apply` refuses the two in one step.

1. Make sure that `/etc/perodua-https/routes.conf` has the line
   `* timeout 2520`, and that each `/dev/` route has the option
   `snippet=perodua-dev-close`. The file `tests/fixtures/grey-routes-1222.conf` is
   the complete table of 2026-12-22.
2. Run `apply`. The nginx file changes only in its 6 generation lines.

   ```bash
   sudo bash https.sh apply
   ```

3. Add this line to the table:

   ```
   stgiss.perodua.com.my   /rp/   18762   http,rp
   ```

4. Run `apply` again.

   ```bash
   sudo bash https.sh apply
   ```

`apply` stops and names the lines when the live file has a change made by hand and
the new file is different. This is also true for lines that a person removed.
Correct the table then. Do not use `--discard-changes` for these lines.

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

The file replaces the full list. Each refresh loads the list again. The list is
for one hub: after a change of `RP_ISSUER` the script does not use it.

## 6. Hub entry

The hub reads its clients from the system parameter
`perodua_client_stable.oidc_clients` in the database of the App. One entry that
is not valid turns off all clients, so `hub-entry` makes the new value and writes
nothing.

1. Read the present value of the parameter and save it in the file
   `oidc_clients.before`. Keep this file: it is the way back.
2. Make the new value:

   ```bash
   sudo bash rp-service.sh hub-entry < oidc_clients.before > oidc_clients.after
   ```

3. Read the parameter again into the file `oidc_clients.now`, immediately before
   the write. Compare it:

   ```bash
   cmp oidc_clients.before oidc_clients.now
   ```

   When the files are different, somebody changed the parameter. Do not write.
   Start again with step 1.
4. Write `oidc_clients.after` into the parameter.
5. Sign in to WOM and to TMS once.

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

`update` keeps the saved settings. A service of an older kit has `RP_DB_MEMORY=1g`, and
`update` names it. Raise it in the same step:

```bash
echo RP_DB_MEMORY=4g | sudo tee /root/rp-memory.env
sudo bash rp-service.sh update --config /root/rp-memory.env
```

`update` reads `release.env` again. It also reads the web image of the App again:
run it after a roll that changes the web image. When the new release does not
start, the last good one runs again with its timers, and the command ends with 1.
When a refresh was missed while the service was stopped, the timer starts it
immediately after `update`, but not after `timer off`. The containers
have 900 seconds to start (`PERODUA_RP_UP` in the environment) and then 180
seconds to give the first answer (`PERODUA_RP_WAIT`).

A release that changed the RP database cannot go back to an older image on the
same data. In that case run `uninstall --purge --confirm perodua-rp`, `install`
with the old `release.env`, `refresh` and `allow`. Do not do this while RP owns a domain:
the purge removes its data, and `restore` then refuses the backup. First bring the domain back
(section 6 of [Give a domain to the RP service](rp-cut.md)).

## The worker

The worker calculates the forecast runs of RP, reads their inputs from the App, sends the
forecasts to the App and compares both sides each hour. It does this only when RP owns the
forecasts. While the App owns them, the worker waits and changes nothing.

With `RP_WORKER=off` the service is the same as without a worker.

### Switch it on

1. Make the key of the account of RP in the App:

   ```bash
   sudo bash rp-cut.sh key --domain forecast --project perodua-rp
   sudo bash rp-service.sh status
   ```

   The command writes a new key into Odoo and into the volume `gateway` of this service, and
   it proves the key. No person sees the key: see
   [The key of the Gateway](rp-cut.md#the-key-of-the-gateway). `status` must show
   `Gateway key: there`. A new key needs no restart.
2. Write a file with these two lines and update the service:

   ```
   RP_WORKER=on
   RP_GATEWAY_URL=http://odoo:8069/perodua/api/v1
   ```

   ```bash
   sudo bash rp-service.sh update --config FILE --dry-run
   sudo bash rp-service.sh update --config FILE
   sudo bash rp-service.sh timer on alarms
   ```

`update` stops before it changes anything when one of these is missing:

| Need | Reason |
| --- | --- |
| A release with a worker | The files or the image of an older release do not have it |
| `RP_GATEWAY_URL` | There is no default |
| The key | Run `rp-cut.sh key` |
| The `odoo` container of the App in `RP_APP_DIR` | The worker joins the own network of this App. The name `odoo` is only the App of this service there, so the service of `/dev` cannot reach the App of `/uat` |
| `RP_WORKER_MEMORY` of free memory | Each worker takes up to 1 GB more. Read it with `free -h` |

A new service needs `install` with `RP_WORKER=off` first.

`gateway-key` saves one line `login:password` from its standard input. `rp-cut.sh key` uses it.
`tool gateway` proves the saved key at each time, also without a worker.

The worker starts last. `stop`, `update`, `uninstall` and the last step of `restore` stop it
before the database. A refresh does not stop it: the worker waits by itself. When the worker
does not stay up after an `update`, the last good service runs again.

A roll of the App makes a new `odoo` container. The worker finds it again without a command.
To remove an App with its network, first switch the worker off.

### The Oracle adapter

The worker reads the demand history from Oracle through the Oracle adapter of its App. The
page Demand Loads needs it. With an empty `RP_ADAPTER_URL` this page names what is missing, and
all other pages work.

Oracle locks the shared account of the adapter after three refused logins, and only the
database administrator of the client opens it. So these commands ask Oracle nothing: `install`,
`update`, `status`, `alarms`, `adapter-key`, `tool adapter` and `tool demand-source`. They read
the version page of the adapter, which needs no login. Only `tool adapter oracle` opens Oracle,
one time, and only after the key and all queries are good. It never tries a refused login again.

First give the adapter an own key for RP (deploy note B-OXT4 of the application): a file beside
`serve_api.key`, mounted read only into the container of the adapter, and the setting
`ISS_SERVE_RP_API_KEY_FILE`. The key of the App does not open RP to Oracle: RP refuses it.

1. Write a file with this line. For the App of `/uat` the name is
   `http://perodua-oracle-adapter-uat:8793`.

   ```
   RP_ADAPTER_URL=http://perodua-oracle-adapter2:8793
   ```

2. Update the service:

   ```bash
   sudo bash rp-service.sh update --config FILE --dry-run
   sudo bash rp-service.sh update --config FILE
   sudo bash rp-service.sh status
   ```

   `update` finds the container of the adapter in the network of the App and the file of its key
   for RP. It copies the key into the volume `adapter`, only for the user of the containers, and
   proves it before the service changes. No command shows the key. `status` must show
   `Adapter:  set, answers`.
3. Open Oracle one time. The command shows the name of the database:

   ```bash
   sudo bash rp-service.sh tool adapter oracle
   ```

4. When RP owns the demand history, approve this database and the queries, one time for the HQ
   and one time for the RPPCs. `N` is the number of the Odoo user who approves. The user must
   have opened RP one time.

   ```bash
   sudo bash rp-service.sh tool demand-source hq --user N --database NAME
   sudo bash rp-service.sh tool demand-source rppc --user N --database NAME
   ```

   To replace an approval, add `--version` with the version of the present one.

A first `update` with the adapter stops before it changes the service when one of these is
missing:

| Need | Reason |
| --- | --- |
| `RP_WORKER=on` | Only the worker, and the timed jobs beside it, use the key |
| `RP_ORACLE_QUERIES` in `release.env` | It has the approved queries |
| The container of the address, in the network of the App in `RP_APP_DIR` | The service of `/dev` cannot take the adapter of `/uat` |
| The own key of RP in the adapter | The adapter must know RP as RP. It then permits only the write targets of RP |
| The same queries | A changed query needs a review and a new release |

A later `update` gives only a warning when the adapter is away: RP then reads nothing from
Oracle until the adapter answers. `status` shows the reason, and the timer of the alarms opens
the alarm `ADAPTER`.

When the queries of the adapter are not those of the running release, RP must not read with the
older approval in its database. So `update` holds the key back before the new worker starts, and
the timer of the alarms does the same at its next run. RP then has no key: the page Demand Loads
says that RP is not connected, and the alarm `ADAPTER` names the query. When the queries are the
same again, the timer of the alarms gives RP the key back without a restart. Without this timer,
run `adapter-key`.

An `update` that does not start leaves the adapter as it was: the last good release gets its
address and its key back. A new key of the same adapter stays, because the adapter does not take
the older one any more.

After the adapter has a new key, run `adapter-key`. RP needs no restart:

```bash
sudo bash rp-service.sh adapter-key
```

To take the adapter away, run `update --config FILE` with the line `RP_ADAPTER_URL=`. It also
removes the key from the volume. The key in the adapter does not change.

The volume `imports` holds the rows of Oracle for each Dry-run. It is not in the backup: the rows
are a copy of Oracle, and the database has the digest of each file, the plan and the result. A
restore on the same server keeps the volume. On a new server it is empty: Apply of an older
Dry-run then fails with `The capture is unavailable.`, and a new Dry-run reads the rows again.
RP removes no file of this volume. `uninstall --purge` removes it.

### WOM

`jobs`, `timed` and `wom_people` send to WOM with the key that the App has. RP takes it one time:

1. Write a file with the address of WOM as in the App, and update the service. The three containers must
   be off for this first time:

   ```
   RP_WOM_ENDPOINT=https://stgisswom.perodua.com.my/api
   ```

2. Take the key:

   ```bash
   sudo bash rp-service.sh wom-key --dry-run
   sudo bash rp-service.sh wom-key
   ```

`wom-key` reads the key in the App and writes it into the volume `wom`, only for the user of the containers.
No command, log or file shows it. It refuses when the App uses another WOM or has no key. When WOM has a new
key, run it again. RP needs no restart.

### Switch one container on or off

```bash
sudo bash rp-service.sh background on changes jobs timed --dry-run
sudo bash rp-service.sh background on changes jobs timed
sudo bash rp-service.sh background off timed
```

The other containers and the pages do not stop, and the choice stays after an update. A container that does
not stay up goes away again, and the settings are as before. The same is true when the command is stopped.
`background on` also starts a container that does not run although its setting says on. `rp-day.sh` uses these
commands.

### The program of the days

`tool day`, `tool day-file`, `tool rights`, `tool targets` and `tool typed-plans` are the parts of
[the switch days](rp-days.md). Use `rp-day.sh` for a day: it also makes the backups and holds the locks.

### Alarms

`timer on alarms` starts `perodua-rp-alarms.timer`. Each 5 minutes it reads the `ALARM` and
`CLEAR` lines of the worker and the last comparison. With `RP_CHANGES=on` and `RP_JOBS=on` it also reads their
lines, and with `RP_ADAPTER_URL` it asks the adapter for its version. It writes
`reports/alarms.json` and one line into the journal for each change:

```bash
sudo journalctl -u perodua-rp-alarms.service | grep -E 'ALARM|CLEAR'
```

`status` shows the open alarms. An alarm closes when the worker says so, or when the worker
does not repeat it for 2 hours. The codes `ROW`, `DECISION` and `APPLY` name one refused row
or decision: they are in the journal and under `events` in the file, and they do not stay open.

| Code | Meaning |
| --- | --- |
| `WORKER`, `CHANGES`, `JOBS`, `TIMED`, `WOM_PEOPLE` | The container of the worker, `changes`, `jobs`, `timed` or `wom_people` does not run |
| `ADAPTER` | RP cannot use the Oracle adapter. The text has the reason: see [The Oracle adapter](#the-oracle-adapter) |
| `SETTINGS`, `ACCOUNT` | The address or the key is wrong, or the account has no right |
| `SILENT` | The App does not answer |
| `LATE`, `QUEUE` | Changes wait for more than 5 minutes, or the App does not work on them |
| `REFUSED`, `HEAD`, `GAP` | The App refuses rows or batches, or a batch is missing |
| `DIFFERENT`, `UNKNOWN` | The comparison found a difference that needs a person |
| `COMPARE`, `UNREAD`, `FAULT`, `OWNER` | The worker cannot compare or send. Read its log |

### Commands for the day of a cut

`docs/rp-cut.md` has the steps. These commands ask no question, and each one that changes
something takes `--dry-run`. The result is on the standard output. All other lines are on
the standard error.

| Command | What it does |
| --- | --- |
| `refresh --no-calculate` | A refresh without the calculation of all forecasts after the swap |
| `refresh --with-roll-lock`, `backup --with-roll-lock` | For a caller that holds the lock of the rolls. The command checks that `/root/grey-oracle.lock` or `/root/uat.lock` is held at this moment. It cannot see who holds it: the caller takes both |
| `tool guard on\|off\|state --domain D [--wait N]` | Stops or permits the writes of the App on the tables of the domain `forecast`, `seasons` or `demand`. It prints `on` or `off` |
| `tool comparison [--last]` | Compares all forecasts of both sides, or shows the last report of the worker. It ends with 0 (equal), 4 (a difference, or the App refuses a change) or 1 (not compared) |
| `tool comparison --domain demand [--last]` | The same for the demand history: each row and each proof of a transfer |
| `tool proof show`, `tool proof add FILE` | Shows the proof of the forecasts, or adds the result of two copies |
| `tool gateway` | Asks the Gateway of the App for a batch that does not exist, with the saved key and then with a wrong key. It ends with 0 only when the App takes the first and refuses the second |
| `tool adapter` | Proves that the Oracle adapter knows the saved key as the key of RP and has the approved queries. It asks Oracle nothing |
| `tool adapter oracle` | The same, and then the adapter opens Oracle one time. It shows the name of the database |
| `tool demand-source hq\|rppc --user N --database NAME [--version N]` | Approves the database and the queries of the release for the demand loads. RP must own the demand history |
| `tool sql runs` | `{"open": 0, "names": []}`: the open runs of RP |
| `tool sql waiting` | `{"rows": 0, "codes": {}, "refused": 0, "waiting": 0, "decisions": 0}`: `waiting` is the sum of the rows and the decisions on their way to the App. `refused` and `codes` are the rows that the App refused |
| `tool sql owner` | `{"forecast": {"owner": "rp", "since": "2026-12-27T05:00:00Z"}}`: the owner of each domain in RP |
| `tool sql number` | `{"forecast": 500432}`: the highest number of a forecast in RP |
| `tool sql demand` | `{"runs": 0, "codes": {}, "number": 814220, "refused": 0, "waiting": 0, "requests": 0}`: the demand loads that run in RP, the requests of users that RP did not end, the changes on their way to the App, the refused rows, and the highest number |
| `api stop`, `api start` | Takes the pages of RP away and back. The worker goes on |
| `owner forecast odoo` | The way back: RP gives the forecasts back. It needs `api stop`, no open run, and no row that waits or that the App refused. It refuses while RP owns the demand history |
| `owner demand odoo` | The way back of the demand history. It needs `api stop`, no demand load that runs, no request of a user that waits, and no change that waits or that the App refused. It saves the demand loads of RP in `reports/demand-records-TIME.jsonl`, because the next refresh removes them. `rp-cut.sh back --domain demand` does all steps |
| `owner demand odoo --after-lost` | For a database of RP that comes back after `rp-cut.sh back --domain demand --rp-lost`. It saves the changes that the App did not get in the same file and takes them out of the queue, so that a refresh can run. It refuses while the App says that RP is the owner, and while the pages or the worker of RP run |

`tool sql`, `tool gateway` and `tool adapter` only read and need no lock. All other commands of this table end with 3 while
another command of the same service runs.

## Switch the refresh timer off and on

```bash
sudo bash rp-service.sh timer off
sudo bash rp-service.sh timer on
```

`timer off` stops only `perodua-rp-refresh.timer`. `install` and `update` keep this
choice until `timer on`, and `status` shows `off by choice`. The keys timer runs, and
`refresh` by hand works. When the timer missed a refresh, it starts one immediately
after `timer on`. When the service is stopped, `timer on` removes only the choice, and
`update` starts the timer.

Before a night roll, run `timer off` or `sudo systemctl stop perodua-rp-refresh.timer`.
After the roll, run `timer on`.

## Backup and restore

```bash
sudo bash rp-service.sh backup --dry-run
sudo bash rp-service.sh backup
sudo bash rp-service.sh restore FILE --dry-run
sudo bash rp-service.sh restore FILE
```

`backup` writes one file, `/opt/perodua-rp/backups/perodua-rp-DATE-TIME.tar.gz`. Only
root can read it. The newest `RP_BACKUP_KEEP` files stay. A failed backup removes no
older file. The file has:

| Part | Content |
| --- | --- |
| `database.dump`, `database.sql` | The RP database, and the statements that make a new one |
| `roles.sql` | The roles of the database server without their passwords. The passwords stay in the Docker volumes |
| `rows` | The number of rows of each table |
| `archives/` | The archives that the database names |
| `about`, `SHA256SUMS` | The project, the source database, the commit and the time; the hash of each part |

**While RP owns a domain, there is no restore.** It would lose the changes after the backup,
give numbers a second time and send old values to Odoo. So `restore` first asks Odoo and RP
for the owner of each domain. When one owner is not `odoo`, or when an answer is missing, it
names the owners and the right way, ends with 1 and changes nothing. `--dry-run` says the
same, and no option goes around it. The right way is in
[Give a domain to the RP service](rp-cut.md):

| Owner in Odoo | RP | The right way |
| --- | --- | --- |
| `rp` | Works, or can start again with `update` | Section 6: `rp-cut.sh back`. It brings the changes of RP to Odoo |
| `rp` | Cannot start again, or cannot be used | Section 7: `rp-cut.sh back --rp-lost`. The changes that Odoo did not get are lost |
| `odoo` | Says `rp` | Only step 1 and the last commands of section 7. The pages open last, because a refresh removes the changes that a user makes there |
| `odoo` | Does not run | Start only the database of RP, as in section 7. Then run `restore` again |
| No answer | Each state | Correct Odoo. Then run `restore` again |

`restore` takes the path of a file, or its name in the folder `backups`. It does these
steps:

1. It checks the hashes, the project and the source database of the file.
2. It loads the file into the new database `rp_restore` and compares the number of rows
   of each table.
3. It brings this database to the running release and loads the present user list. All
   users sign in again.
4. It puts the database into service as a refresh does. The data before the restore stays
   in the database `rp_previous` until the next refresh.

When a step fails, the pages keep the running data. `--dry-run` stops after step 3 and
removes the new database. Run it one time after the first backup: this is the proof that
the file can be used.

While all data of RP comes from Odoo, the next refresh replaces the restored data. To
keep the restored data for a time, run `timer off` before the restore.

The daily timer of the backup is off until RP has data of its own:

```bash
sudo bash rp-service.sh timer on backup
sudo bash rp-service.sh timer off backup
```

`install` and `update` keep this choice. `status` shows the time of the last good backup
and the number of files. The files are on the disk of the App server: copy one to another
server when the data must survive the loss of that disk. `uninstall --purge` keeps each
file in the folder `backups`, also a file with a name of your own. A new `install` in the
same folder and then `restore FILE` bring the data back, when Odoo owns each domain.

## A second service for /uat

`--project perodua-rp-uat` selects the second service in each command. It has nothing in
common with the first one but the images and the lock of the loads.

| | Service of `/dev` | Service of `/uat` |
| --- | --- | --- |
| Option | none | `--project perodua-rp-uat` |
| Folder, Compose project, networks, volumes, units, locks | `perodua-rp` | `perodua-rp-uat` |
| `RP_PREFIX` | `/rp` | `/uat-rp` |
| `RP_PORT` | 18762 | 18763 |
| `RP_ISSUER` | `https://stgiss.perodua.com.my/dev/uiux/api/oidc` | `https://stgiss.perodua.com.my/uat/uiux/api/oidc` |
| `RP_HUB_BASE` | `http://127.0.0.1:8110/dev` | `http://127.0.0.1:8111/uat` |
| `RP_APP_DIR` | `/opt/perodua-app-demo` | `/opt/perodua-app-uat` |
| `RP_SOURCE_DATABASE` | `perodua_oracle2` | `perodua_uat` |
| `RP_COMPANY` | 1 | 1 |
| Refresh | 02:30, again 04:30 | 03:30, again 05:30 |
| Backup, when it is on | 01:00, again 03:00 | 01:15, again 03:15 |
| `RP_FREE_DISK` | 10g | 15g |

These values are in the script. Only a different value needs a file with `--config FILE`.
The path has one segment (`/uat-rp`, not `/uat/rp`), because the application and the web
image take no other path.

A refresh, a backup or a restore of one service holds `/run/lock/perodua-rp-loads.lock`.
The other service does not start one in this time: a command ends with 3, and a timer
waits up to 15 minutes. Each service checks its own `RP_FREE_DISK` under this lock. So
both services need the correct limit.

### Before the install

1. Read the free disk space and the free memory: `df -h /var/lib/docker` and `free -h`.
   The second service has the same memory limits as the first one. Go on with 5 GB of
   available memory and 22.5 GB of free disk space or more: the limit of 15 GB, and the
   space that the service keeps and that its refresh takes.
2. Update the first service with this kit. Its names, its data and its settings do not
   change. Without this step the install of the second service stops, because the older
   script does not know the lock of the loads.

   ```bash
   cd scripts
   sudo bash rp-service.sh update --dry-run
   sudo bash rp-service.sh update
   sudo bash rp-service.sh status
   ```

3. Read the number of the company in the database of `/uat` (`id` of `res.company`).
   When it is not 1, put `RP_COMPANY=NUMBER` into a file and add `--config FILE` to the
   install.
4. Change the check of the roll chain that waits for a free refresh. It must also wait
   for the lock `/run/lock/perodua-rp-loads.lock`. This one lock covers both services.

### Install

1. Install the service. It starts its two timers.

   ```bash
   sudo bash rp-service.sh install --project perodua-rp-uat --dry-run
   sudo bash rp-service.sh install --project perodua-rp-uat
   sudo bash rp-service.sh timer off --project perodua-rp-uat
   ```

2. Load the data. Do this at a time without a roll and without a refresh of the first
   service.

   ```bash
   sudo bash rp-service.sh refresh --project perodua-rp-uat --dry-run
   sudo bash rp-service.sh refresh --project perodua-rp-uat
   df -h /var/lib/docker
   ```

3. Add this line to `/etc/perodua-https/routes.conf`, then run
   `sudo bash https.sh apply`. The lines of the other routes do not change.

   ```
   stgiss.perodua.com.my   /uat-rp/   18763   http,rp
   ```

4. Write the user numbers of the database of `/uat` into a file and load it. A number of
   `/dev` is a different person there.

   ```bash
   sudo bash rp-service.sh allow FILE --project perodua-rp-uat
   ```

5. Make the client in the hub of `/uat` (next section).
6. Do the checks of section 7 with `/uat-rp/`, `perodua-rp-uat` and port 18763. Read
   `status` of the first service again: nothing there changes.
7. Make a backup and try it:

   ```bash
   sudo bash rp-service.sh backup --project perodua-rp-uat
   sudo bash rp-service.sh restore NAME_OF_THE_FILE --project perodua-rp-uat --dry-run
   ```

8. Run `sudo bash rp-service.sh timer on --project perodua-rp-uat`.

### The client in the hub of /uat

The App of `/uat` has its own hub. Its clients are in the system parameter
`perodua_client_stable.oidc_clients` of the database `perodua_uat`. The release session
adds the client there. The parameter of `/dev` does not change.

| Value | Content |
| --- | --- |
| Client id | `rp` |
| `name` | `RP` |
| `redirect_uri` | `https://stgiss.perodua.com.my/uat-rp/uiux/api/handover/callback` |
| `post_logout_redirect_uri` | `https://stgiss.perodua.com.my/uat-rp/app/` |
| `backchannel_logout_uri` | `https://stgiss.perodua.com.my/uat-rp/uiux/api/handover/backchannel-logout` |

The client has no secret. Do the steps of section 6 with the parameter of `perodua_uat`
and this command:

```bash
sudo bash rp-service.sh hub-entry --project perodua-rp-uat < oidc_clients.before > oidc_clients.after
```

When it stops with `would be lost or changed: rp`, the parameter has the client of `/dev`,
for example because the database is a copy. Remove the entry `rp` from a copy of
`oidc_clients.before` and use this copy as the input.

### Way back of the second service

1. Write the saved `oidc_clients.before` into the parameter of `perodua_uat`.
2. Remove the `/uat-rp/` line from the table and run `sudo bash https.sh apply`.
3. Run `sudo bash rp-service.sh uninstall --project perodua-rp-uat --confirm perodua-rp-uat`.
   Add `--purge` to remove its data too. The images that the first service uses stay.

The first service does not change in these steps.

## Pages that RP closes

RP repeats rules of the App. Each refresh compares them with the App. When the App has a
newer rule, RP closes the pages of that rule, or it leaves out a value and the page says so.
All other pages stay open. This is no fault: the refresh ends with 0.

- The line `check done` of the refresh names the closed pages after `newer_rule=`. The part
  `rules` of the report names each rule and the reason.
- An App with the table `perodua_rule_digest` tells RP which rule changed. Without this table
  RP sees only the versions of the modules. Then a new version of a module closes all pages of
  its rules, also when no rule changed.
- A closed page is not in the menu. A saved address shows the card `Screen closed`. This card
  is in the web image of the App: an older image shows `Screen not on this site`. Run `update`
  after a roll that changes the web image.
- A later release of RP, which knows the newer rules, opens the pages again.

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

An older kit does not know `RP_REFRESH_LIMIT` and stops with `has an unknown key`.
Delete this line before you run `update` from an older kit:

```bash
sudo sed -i '/^RP_REFRESH_LIMIT=/d' /opt/perodua-rp/rp-service.env /opt/perodua-rp/.last-good/rp-service.env
```

An older kit also does not know the choice of `timer off`: its `update` starts the
refresh timer again.

`RP_BACKUP_TIME`, `RP_BACKUP_KEEP`, `RP_WORKER`, `RP_WORKER_MEMORY`, `RP_GATEWAY_URL`,
`RP_ADAPTER_URL`, `RP_CHANGES`, `RP_CHANGES_MEMORY`, `RP_JOBS`, `RP_JOBS_MEMORY`, `RP_TIMED`,
`RP_TIMED_MEMORY`, `RP_WOM_PEOPLE`, `RP_PEOPLE_MEMORY`, `RP_WOM_ENDPOINT`, `RP_RPPC_MODE`, `RP_POWER_RANGE`, `RP_BATCH_RANGE` and
`RP_REFRESH_WITHOUT` are in the saved settings only when they are not the default. Delete the lines that the older kit does
not know before you run its `update`. Before that, run `timer off alarms` and `update` with
`RP_ADAPTER_URL=`, `RP_CHANGES=off`, `RP_JOBS=off`, `RP_TIMED=off`, `RP_WOM_PEOPLE=off`, `RP_WOM_ENDPOINT=` and, for a kit without a worker, `RP_WORKER=off`
from this kit: an older script does not stop these containers and does not remove the key.
A `release.env` with `RP_ORACLE_QUERIES` also needs this kit or a later one. When the
first service goes back to an older kit, no load of the second service starts, because the
older script does not know the lock of the loads.

## Change from the hub on /dev to the hub on /uat

Do this only when one service must move. For a service on each App, use the second
service. Only the settings change. Write a file with these lines:

```
RP_ISSUER=https://stgiss.perodua.com.my/uat/uiux/api/oidc
RP_HUB_BASE=http://127.0.0.1:8111/uat
RP_APP_DIR=/opt/perodua-app-uat
RP_SOURCE_DATABASE=perodua_uat
```

1. Run `sudo bash rp-service.sh update --config FILE`. From now on nobody can sign
   in: the list of the hub on `/dev` is not used, because a number is a different
   person on `/uat`.
2. Run `sudo bash rp-service.sh refresh`.
3. Run `allow` with the user numbers of the other database.
4. Do step 6 for the parameter of the other database.

## When something is wrong

| `status` shows | Do |
| --- | --- |
| `Answer: 000` or `502` | `sudo docker logs` of the `api` container, then `update` |
| `Keys: none` or an old time | `sudo bash rp-service.sh keys`. The App must run |
| `Refresh: failed` | `sudo journalctl -u perodua-rp-refresh.service`, correct the cause, then `refresh` |
| `Refresh: failed`, and the journal has `The refresh ran longer than N minutes and was stopped.` | Read the last line in the message: it is the last step that ended. Correct the cause of the slow step, or set a higher `RP_REFRESH_LIMIT` with `update --config FILE`. Then run `refresh` |
| `The last refresh used N of the 60 minutes of RP_REFRESH_LIMIT` | Set a higher `RP_REFRESH_LIMIT` with `update --config FILE` before a longer refresh is stopped, or leave out page sets that nobody needs |
| `RP_REFRESH_WITHOUT=... cannot be used` | The message has the reason: a name that the release does not have, a set that a domain of RP needs, or no answer who owns each domain. Correct the cause, or the setting with `update --config FILE`. `refresh --all` loads all sets at once |
| `Refresh: failed`, and the message has `Run refresh again` | The refresh ended without a final report. Run `refresh`. After a good refresh, `status` shows the time of the data |
| The message has `could not be stopped` or `Docker does not answer` | Docker has a fault. Examine it with `sudo docker ps --all` and `sudo journalctl -u docker`, and correct it. Then run `refresh`: it removes the old container first |
| `Refresh:  done`, but a page is not in the menu | Read [Pages that RP closes](#pages-that-rp-closes) |
| `Refresh: skipped` | A roll or another command ran at that time. The timer starts again 2 hours after `RP_REFRESH_TIME`. When it is `skipped` again, run `refresh` |
| `Disk: The disk has ... MB free` | Free some space on the server. No refresh starts below `RP_FREE_DISK` |
| `Refresh: stopped before its end` | The server or the command stopped. Run `refresh` |
| `off by choice` at the refresh timer | Run `sudo bash rp-service.sh timer on` when the refresh must run each night again |
| `Users: 0` after a change of the hub | Run `allow` with the numbers of the new hub |
| The message has `of the other RP service runs` | Wait for the refresh, the backup or the restore of the other service. A timer starts again 2 hours after its first time |
| The message has `the script of an older kit` | Run `update` of the service in the named folder with this kit |
| The message has `belongs to the project` | Give the `--project` and the `--dir` of one service |
| `RP_WORKER is on` in a message of `update` | The message names what is missing: see [Switch it on](#switch-it-on) |
| `Worker:   on, and its container does not run` | `sudo docker logs` of the `worker` container, correct the cause, then `update` |
| `Alarms:   1 open` or more | Read the text under the line, and the table in [Alarms](#alarms) |
| `Adapter:  set, and RP cannot use it` | The line has the reason. `refuses the key`: run `adapter-key`; when it says the same, start the adapter again, because it reads its key only at its start. `is not the approved one`: the adapter has a changed query, and RP waits for a release that approves it. The key is held back until then. `answers again, and RP does not use it yet`: the queries are the approved ones again; wait for the timer of the alarms, or run `adapter-key`. `names no running container`: a roll made the adapter with another name, or it stopped |
| `Oracle refused the login of the adapter` | Do not repeat the command and do not start the adapter again. Tell the database administrator of the client |
| `Changes:` or `Jobs:` with `does not run` | `sudo docker logs` of this container, correct the cause, then `update` |
| `Pages:    away` | Somebody ran `api stop`. Run `sudo bash rp-service.sh api start` |
| `RP_REFRESH_LIMIT=60 is below 120` | Put `RP_REFRESH_LIMIT=120` into a file and run `update --config FILE` |
| `Backup: failed` | Read the message, or `sudo journalctl -u perodua-rp-backup.service`. Correct the cause, then run `backup`. The older files stay |
| `A restore needs the owner odoo` in a message of `restore` | RP owns a domain, or an answer is missing. The message names both owners and the right way |
| `Restore: failed` | The pages keep the data. The message names the step: a changed file, different rows, or a release that is older than the backup |
