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
command, the owner on both sides, the guard and the check. Exit codes: 0 done,
1 error or no cut, 2 usage, 3 another command or a roll runs, 4 `check` found a STOP.

## 1. Before

1. For `forecast`, the worker runs and `timer on alarms` is done: see
   [The RP service](rp-service.md).
2. Switch the daily backup of RP on: `rp-service.sh timer on backup --project P`.
   Make one backup.
3. In the night before the cut, make the rights report with the RP tools
   `tools/odoo_exit/odoo_rights.py` and `tools/odoo_exit/cut_rights.py`.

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
| `worker` | The worker runs, and the key of the Gateway is there |
| `owner`, `guard` | The owner is `odoo` on both sides, and the guard is off |
| `runs` | Odoo has no open forecast run and no open demand load |
| `load` | The last nightly load has 0 differences and closed no page |
| `proof` | The proof is complete. For `/dev`, 5 good loads in a row are sufficient |
| `rights` | The report is not older than 24 hours at the start, with 0 differences |
| `backups` | The timer is on, and the last good backup of RP is new |
| `disk`, `memory` | This server has room for one more load |
| `month` | Not one of the first three or last three working days of a month. The script does not know public holidays |
| `night`, `roll` | No nightly load or backup is near, and no roll runs |
| `trial` | A dry run of the load of this day is good. `check` makes it when there is none |

The dry run gives the closed time. `check` adds a reserve and prints the text for the
users. Send this text one hour before the start.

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

A difference stops the way back. Read it with `rp-service.sh tool comparison --last` and
correct it in RP. The next nightly load must show the owner `odoo` and 0 differences.

## 7. When RP does not run any more

Use this only when RP cannot start again, or when it runs with a restored backup. Odoo
refuses the reports of a restored RP.

1. If RP still runs, or a restored RP runs, stop it: `sudo bash rp-service.sh stop --project P`.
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

## 8. Season Events

The domain `seasons` is the pilot. These things are different:

- RP sends no report to Odoo while it is the owner. There are no points `worker`, `runs`
  and `proof`, and no steps for the report and the alarms.
- `back` writes the rows of RP into Odoo and closes RP in the same step. The pages of RP
  stay open for the other domains.
- After `back --rp-lost`, Odoo has the events of the day of the cut. All later changes
  are lost, so the users type them again.
