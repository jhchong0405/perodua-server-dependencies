# Give a domain to the RP service

`rp-cut.sh` moves one domain from Odoo to the RP service, and brings it back. The
release session starts it on the App server. It asks no question and does not wait
for a person. The owner names the day.

| Name | Value |
| --- | --- |
| `D` | `forecast`, or `seasons` (Season Events) |
| `P` | `perodua-rp` (the App of `/dev`) or `perodua-rp-uat` (the App of `/uat`) |
| `rp-cut.sh X` below | `sudo bash rp-cut.sh X --domain D --project P` |
| Folder | `/opt/perodua-rp-cut/P/D`: `log`, `state.json`, `check.json`, `text-for-users.txt`, and the output of each call in `calls` |

`--dry-run` shows the steps and changes nothing. `rp-cut.sh status` shows the last
command, the owner on both sides, the guard and the check. `rp-cut.sh key` makes the key of
the forecasts, see [The key](#the-key-of-the-gateway). Exit codes: 0 done,
1 error or no cut, 2 usage, 3 another command or a roll runs, 4 `check` found a STOP.

## 1. Before

1. For `forecast`, make [the key](#the-key-of-the-gateway) first. Then the worker runs and
   `timer on alarms` is done: see [The RP service](rp-service.md).
2. Switch the daily backup of RP on: `rp-service.sh timer on backup --project P`.
   Make one backup.
3. In the night before the cut, make the rights report, as below. Make it again after a
   change of a role.

### The key of the Gateway

RP sends the forecasts to Odoo with the account `rp-forecast`. This account has no password
until this command makes one. Run it after the `update` of the RP service with this kit and a
release that has a worker, and before `RP_WORKER=on`:

```bash
sudo bash rp-cut.sh key --domain forecast --project P --dry-run
sudo bash rp-cut.sh key --domain forecast --project P
```

The command makes a random key on this server. It writes the key into Odoo, then into the
volume of the RP service. Then it proves the key: Odoo must take the saved key and refuse a
wrong one. The last line has the result. No person sees the key, and no file outside the
volume holds it. A new key needs no restart.

| Line | What changed | What you do |
| --- | --- | --- |
| `No key was made. Nothing was changed` | Nothing | Correct the cause that the line names |
| `odoo: FAILED` | Odoo can have the new key. RP has the old one | The same command again |
| `rp: FAILED` | Odoo has the new key. RP can have the old one | The same command again |
| `proof: FAILED` | Both sides have the new key. Odoo refuses it, or the Gateway does not answer | Correct the cause that the line names, then the same command again |

Each run makes a new key on both sides, and nothing else is necessary. After a killed run,
the command says `BUSY` until the last program of that run is at its end. The command refuses
while RP owns the domain, because RP sends with the present key. To read if the present key
works, run `sudo bash rp-service.sh tool gateway --project P`. For a new key, first bring the
domain back with section 6.

The proof reads one batch that does not exist, so it makes no batch and changes no forecast.
Each sign-in leaves its usual traces at the account in Odoo: the sign-in time, and one wrong
key until the next correct one. After 10 wrong keys in 15 minutes, Odoo refuses each key of
the account for 15 minutes.

### The rights report

The report compares the rights of each user in Odoo and in RP. It changes nothing. Put
these lines into a file and run it with `sudo bash FILE`. For `/dev`, `P` is `perodua-rp`
and `A` is `/opt/perodua-app-demo`.

```bash
set -euo pipefail
umask 077
P=perodua-rp-uat A=/opt/perodua-app-uat D=forecast
E=()
R=/opt/$P/reports T=$(date +%Y%m%d-%H%M%S)
N=$(docker ps --filter "label=com.docker.compose.project.working_dir=$A" --filter label=com.docker.compose.service=odoo \
    --filter label=com.docker.compose.oneoff=False --format '{{.Label "com.docker.compose.project"}}')
rp() {
    docker compose --project-name "$P" --project-directory "/opt/$P" --env-file "/opt/$P/compose.env" \
        --file "/opt/$P/beside.yml" --file "/opt/$P/service.yml" run --rm --no-deps -T "$@" < /dev/null
}
exec 9>> "/run/lock/$P.lock"
flock --wait 900 9

rp --entrypoint cat refresh /srv/tools/odoo_exit/odoo_rights.py \
    | docker compose --project-name "$N" --file "$A/compose.yml" run --rm --no-deps -T odoo bash -c \
        'PGPASSWORD="$DB_PASSWORD" exec odoo shell -c /etc/odoo/odoo.conf -d "$DB_NAME" --db_host="$DB_HOST" --db_port="$DB_PORT" --db_user="$DB_USER" --no-http --log-level=warn' \
        > "$R/rights-odoo-$T.json"
chown 10001:10001 "$R/rights-odoo-$T.json"

rp --entrypoint python refresh -m tools.odoo_exit.cut_rights --domain "$D" \
    --odoo "/reports/rights-odoo-$T.json" --report "/reports/rights-$T.json" "${E[@]}"
```

The first command reads Odoo, and the second one asks RP. The file for `--rights` is
`/opt/P/reports/rights-TIME.json`. The file ends with 0 (no difference), 4 (a difference) or
1 (an error, or another command of `rp-service.sh` ran for 15 minutes). Each difference
names the number of a user. Correct the role in Odoo, then make a new report.

The owner or the release can name accounts that have no role and need no Forecast. Do not
change these accounts. Put the numbers of exactly these accounts into `E`, with the first day
from which none of them signed in:

```bash
E=(--no-forecast 101 --no-forecast 102 --not-signed-in-since 2026-12-01)
```

An account of this list that signs in, or another account without a role, is a difference.

## 2. Check

On the day of the cut, more than one hour before the start:

```bash
sudo bash rp-cut.sh check --domain D --project P --rights REPORT --at 18:00
```

Each point gives one line with `GO` or `STOP`, and the reason:

| Point | GO when |
| --- | --- |
| `state` | No earlier command is open |
| `service`, `app` | RP answers, and the App has the release that can give a domain away |
| `worker` | The worker runs, and the proof of [the key](#the-key-of-the-gateway) is good now: Odoo takes the saved key and refuses a wrong one. `--dry-run` makes no sign-in, so it does not prove the key |
| `owner`, `guard` | The owner is `odoo` on both sides, and the guard is off |
| `runs` | Odoo has no open forecast run and no open demand load |
| `load` | The last nightly load has 0 differences and closed no page. A page that the release closes by its own list, because Odoo has a newer rule, is no stop: the line names it |
| `proof` | The proof is complete. For `/dev`, 5 good loads in a row are sufficient. See also [An owner decision](#an-owner-decision) |
| `rights` | The report is not older than 24 hours at the start, with 0 differences |
| `backups` | The timer is on, and the last good backup of RP is new |
| `disk`, `memory` | This server has room for one more load |
| `month` | Not one of the first three or last three working days of a month. The script does not know public holidays. See also [An owner decision](#an-owner-decision) |
| `night`, `roll` | No nightly load or backup is near, and no roll runs |
| `trial` | A dry run of the load of this day is good. `check` makes it when there is none |

The dry run gives the closed time. `check` adds a reserve and prints the text for the
users. Send this text one hour before the start.

### An owner decision

The owner can permit a cut at the turn of a month and before the proof is complete. Give his
words to `check`:

```bash
sudo bash rp-cut.sh check --domain D --project P --rights REPORT --at 18:00 --owner-decision "TEXT"
```

`TEXT` has 10 characters or more and no line break.

| Point | With a decision |
| --- | --- |
| `month` | `GO`. The line has the day and the decision |
| `proof` | `GO` with one good load or more in a row and no wrong event. The line has the missing events, the number of working days and the decision. A wrong event, no good load, or a proof that cannot be read is a `STOP` |
| All others | No change |

`check` saves the text in `check.json` and in the log. `cut` takes it from there, writes it
into `state.json` and needs no option. With another text, `cut` refuses. `status` shows it.
A new check needs the option again.

One decision is for one cut. The check is used when its cut starts, also when this cut goes
back by itself or with `back`. A cut that stopped goes on with its decision. For another cut,
make a new check with the decision.

The first load of all, and the first load after a release of RP with a migration, are not good
loads for the proof: there is no earlier load of the same release. The next load can be good.

## 3. Cut

1. Make the backup of the Odoo database, or use the backup of a roll. It must be from
   the last 60 minutes before the start.
2. Write three lines about it into a file. The name starts with the name of the
   database, the size is in bytes, and the time has its offset:

   ```text
   NAME=/path/DATABASE-before-the-cut.dump
   SIZE=2720885635
   TIME=2026-12-15 17:30:00 +0800
   ```

3. Start the cut. It waits until the time that the users know:

   ```bash
   sudo bash rp-cut.sh cut --domain D --project P --backup FILE
   ```

The cut needs a check with `GO` of the last 12 hours, with the same releases. It reads
both again at the start time. It holds the locks of the rolls. It then does these
steps: nightly load off, guard on, owner `rp` in Odoo, load, pages open, nightly load
on, report of RP in Odoo, backup of RP, comparison, alarms on. At the end it prints the
second text for the users.

**Why there is no second backup of Odoo after the guard.** After the guard, no user can
change the domain in Odoo. The cut itself writes only the guard and the owner record
there. The load copies all rows of the domain into RP and compares them, and the
backup of RP follows immediately. The way back never restores Odoo: a restore would
also remove the work of all other pages. A change that a user saves between the backup
and the guard is in Odoo and in RP. It is not in the backup file. When the Odoo
database itself is lost after the cut, restore the last backup as after each roll.

## 4. Look at the pages with the real roles

The script cannot sign in. Do these lines after the cut:

1. Open the page from the menu of Odoo. The address is that of RP.
2. A planner changes one record in RP. For `forecast`, read the same value in Odoo.
3. For `forecast`, an approver approves one part. Odoo shows it as approved.
4. For `forecast`, a planner runs one part. The run ends with Completed.

When one of these is wrong and cannot be corrected, use section 6.

## 5. When a step fails

| Situation | What the script does | What you do |
| --- | --- | --- |
| A step fails before RP is the owner | It tries the load one more time if the time permits. Then everything goes back by itself, with exit 1 | Send the text of `text-for-users.txt`. Correct the cause, then start with `check` |
| A step fails after RP is the owner | It stops. The users work in RP | Correct the cause, then `rp-cut.sh cut`. It goes on at this step |
| RP does not say if it is the owner | It asks for 3 minutes and stops with the guard on. Nobody can change the domain | When RP answers: `rp-cut.sh cut`. When RP stays away: section 7 |
| The guard or the owner in Odoo changed while a cut was stopped | It starts no load. Everything goes back, or the text names the command for the guard | Do what the text says |
| The script was stopped or killed | The state file has the step | The same command again |
| The state file cannot be written | `cut` and `back` start no new step. `abort` and `back --rp-lost` go on | Make room on the disk, then do what the text says |
| A load ran while a way back was stopped, and RP is the owner again | `back` starts again at its first step | Nothing |
| You want to stop a cut | - | `sudo kill -TERM PID` (the number is in `/run/lock/perodua-rp-cut-P.lock`), then `rp-cut.sh abort` |

`abort` makes Odoo the owner again. It refuses when RP is the owner already, also when RP is
an older copy with an owner record of an earlier cut. It ends the load of the cut, and it waits
for a load that no cut started. The owner is never `odoo` while the guard is on.

## 6. Way back

The way back is the same on the day of the cut and weeks later. Tell the users first:
`rp-cut.sh back --dry-run` prints the text.

```bash
sudo bash rp-cut.sh back --domain D --project P
```

For `forecast`, it waits for the open runs and for the rows that RP still sends. Then it
takes the pages of RP away, compares both sides, and closes the domain in RP. It puts
the numbers of Odoo above those of RP, and Odoo is the owner again. The pages are closed
for some minutes. When a step fails before RP is closed, the pages of RP open again and
RP stays the owner. A cut that was open before it is open again: go on with it when the
cause is corrected. After that point, the same command goes on. When RP stays away in the
middle of a way back, use section 7.

For `forecast` and `demand`, `back`, also with `--rp-lost` or `--dry-run`, first reads if this version of Odoo still has
the code of the domain. When the code is not there any more, or the answer cannot be read, it stops and changes nothing:
first start the image from before the deletion with its upgrade, then run the same command again.

A difference stops the way back. Read it with `rp-service.sh tool comparison --last` and
correct it in RP. The next nightly load must show the owner `odoo` and 0 differences.

## 7. When RP does not run any more

Use this only when RP cannot start again, or when section 6 cannot use its data. While RP
works, use section 6. Here the changes that Odoo did not get are lost, and also all changes
of Season Events since the cut.

Do not restore a backup of RP: `rp-service.sh restore` refuses while RP owns a domain, because
the changes after the backup would be lost, numbers would come a second time, and old values
would go to Odoo. This section and its last commands replace the restore.

1. If RP still runs, stop it: `sudo bash rp-service.sh stop --project P`.
   Step 2 refuses while RP answers.
2. Bring the domain back without RP:

   ```bash
   sudo bash rp-cut.sh back --domain D --project P --rp-lost
   ```

3. If the folder of the RP service is lost and the script has no saved settings, add
   `--config FILE` with the settings of the service. The script refuses the settings of the
   other service.

Odoo goes on with the last rows that RP sent. The script prints the time of the last
report and the number of rows that waited then. Ask the users for the changes after it.
The new numbers of Odoo start 1,000,000 higher, so that no number of RP comes again.

RP still has its old owner record. With this record its pages take changes, and the next
load removes them. So first start only the database of RP, then load, and open the pages last:

```bash
sudo docker compose --project-name P --project-directory /opt/P --env-file /opt/P/compose.env \
    --file /opt/P/beside.yml --file /opt/P/service.yml up --detach --no-deps db
sudo bash rp-service.sh refresh --project P
sudo bash rp-service.sh update --project P
```

For the domain `demand`, do these commands in place of those:

```bash
sudo docker compose --project-name P --project-directory /opt/P --env-file /opt/P/compose.env \
    --file /opt/P/beside.yml --file /opt/P/service.yml up --detach --no-deps db
sudo bash rp-service.sh owner demand odoo --after-lost --project P
sudo bash rp-service.sh refresh --project P
sudo bash rp-service.sh update --project P
```

The second command saves the changes that Odoo did not get, the demand loads and the requests of the users in
`/opt/P/reports/demand-records-TIME.jsonl`, and takes them out of the queue of RP. Without it the load refuses
while such a change is there. Give the file to the users who own the demand history: they make these changes
again in Odoo.

When Odoo owns the domain already and only RP says `rp`, there is nothing to bring back, and
`back` refuses. Then do only step 1 and these last commands.

The changes of the demand history that wait in RP do not stop `back --rp-lost`: Odoo drops them, and only this
command may do that.

## 8. Season Events

The domain `seasons` is the pilot. These things are different:

- RP sends no report to Odoo while it is the owner. There are no points `worker`, `runs`
  and `proof`, and no steps for the report and the alarms.
- `back` writes the rows of RP into Odoo and closes RP in the same step. The pages of RP
  stay open for the other domains.
- After `back --rp-lost`, Odoo has the events of the day of the cut. All later changes
  are lost, so the users type them again.

## 9. Demand History

The domain `demand` is the demand history of Forecast: the pages Demand Loads and Transfer Demand History. RP can
own it only while it owns the forecasts. So `demand` goes to RP after `forecast`, and comes back before it.

Before the check:

1. RP has the Oracle adapter: `RP_ADAPTER_URL` is set, and `rp-service.sh tool adapter` ends with 0.
2. The account `rp-forecast` of the App has the kind `rp.demand.rows`.
3. On a copy with the real rows: `tools.odoo_exit.demand_history --report`, and `tools.odoo_exit.demand_month make`
   two times (owner odoo, then owner rp) and `compare --report`. Both reports must say EQUAL and have the form
   `rp.demand-history/2` and `rp.demand-month/2`. The check also reads their numbers: a report that compared no
   applied load, no forecast or not the same rows on both sides stops the cut.
4. The report of `tools.odoo_exit.page_rights` of the last 24 hours. The report of `cut_rights` has no page of this
   domain.
5. No demand load is open in the App. A Draft counts too.

```text
sudo bash rp-cut.sh check --domain demand --project P --rights RIGHTS --history HISTORY --month MONTH --at HH:MM
sudo bash rp-cut.sh cut   --domain demand --project P --backup FILE
sudo bash rp-cut.sh back  --domain demand --project P
```

- An owner decision passes the turn of a month. It never passes a report that is not equal.
- The cut compares each demand row and each proof of a transfer after the load. Read the last comparison with
  `rp-service.sh tool comparison --domain demand --last`. The alarms tell a later difference as `demand-feed`.
- After the cut, `rp-service.sh tool demand-source hq` and `rppc` approve the Oracle database. The first Dry-run
  needs this.
- The way back uses no backup. RP ends its demand loads and the requests of the users and sends its last changes.
  Then all pages of RP are away for some minutes, Forecast too, so that no change comes after the last
  comparison. RP gives the domain back only when nothing waits, both sides are equal and the last report in Odoo
  says that nothing is open. The pages of RP come back immediately after that, and the App goes on above the
  numbers of RP.
- The demand loads of RP do not go to the App, and the next load removes them. The way back saves them, the drafts
  too, in `/opt/P/reports/demand-records-TIME.jsonl`. A person makes a draft again in the App.
- After the way back, make a new Dry-run in the App before the next Apply.
- `back --domain forecast` refuses while RP owns the demand, and until one good load ran after the demand went back.
