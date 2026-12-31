# The switch days from Odoo to RP

`rp-day.sh` runs one switch day, or its way back, on the App server. It is for the release
person. `P` is `perodua-rp` for `/dev` and `perodua-rp-uat` for `/uat`.

| Day | What it does | Closed time |
| --- | --- | --- |
| Page days `A1` to `A13`, `OA1` to `OA5`, `FA1`, `FA3` | The menu of Odoo opens these pages in RP. Odoo keeps the data. More than one page day can go in one switch | None |
| Owner days `B1`, `B2`, `B3`, `B4`, `BF`, `B5`, `B6` | RP owns the data. Each one goes alone, in this order | One load and about 10 minutes |

`sudo bash rp-day.sh days --project P` lists all days, their domains and what comes before each day.

`rp-cut.sh` stays the script for Forecast, Season Events and Demand History.

## 1. One time for each server, before the first day

1. Write a file with these lines:

   ```
   RP_REFRESH_WITHOUT=
   RP_CHANGES=on
   RP_WOM_ENDPOINT=https://stgisswom.perodua.com.my/api
   RP_POWER_RANGE=FROM-TO
   RP_BATCH_RANGE=FROM-TO
   ```

   The two ranges are the own numbers of RP. They must not touch the numbers of Odoo, and `/dev` and
   `/uat` have different ones. The check of the day names a range that is wrong.
2. When `RP_JOBS` is on already, switch it off for the next two steps:
   `sudo bash rp-service.sh background off jobs --project P`.
3. Save the settings, and take the key of WOM from the App. No command shows the key:

   ```bash
   sudo bash rp-service.sh update --config FILE --project P
   sudo bash rp-service.sh wom-key --project P
   ```

4. Switch `jobs` on again if step 2 switched it off: `background on jobs`.
5. Load all page sets, and read the end of the load. The check of a day reads the report of the last good load,
   and says STOP when that load left a page set out:

   ```bash
   sudo bash rp-service.sh refresh --project P
   sudo bash rp-service.sh timer on backup --project P
   sudo bash rp-service.sh status --project P
   ```

## 2. The Oracle tables of a day

RP may write only to the Oracle tables in the list of the adapter. Do this one time for each evening,
with the last owner day of that evening. The list of a day also has the tables of the days before it.

1. `sudo bash rp-service.sh tool targets B2 --project P --dry-run` proves the list in the image of the
   adapter, without a network and without a login. It writes nothing.
2. The same command without `--dry-run` writes the list into a file beside the key of RP, such as
   `rp_api.targets`.
3. Make the container of the adapter again, with one option more: `--env-file` and this file.
4. `sudo bash rp-service.sh tool targets B2 check --project P` asks the running adapter.

These commands write nothing to Oracle. A table that `ISS_WRITES_TARGETS` of the adapter does not have
stops step 1.

## 3. One evening

Do each step on `/dev` in the day, before 17:00 KL. Read the result. Then do the same on `/uat` after the
run of 17:00 KL.

| Evening | Days |
| --- | --- |
| 1 | The page days in the day. Then `B1`, `B2` |
| 2 | `B3`, `B4`, `BF` |
| 3 | `B5`, `B6` |

For each day:

1. Run the check. It takes the rights of Odoo itself and changes nothing. It needs 15 to 25 minutes, and
   the users work in this time:

   ```bash
   sudo bash rp-day.sh check B1 --project P --at 18:00 --sends "WORDS OF THE OWNER"
   ```

   Each line says GO or STOP with the reason. A STOP ends the command with exit code 4.
2. Send the text that the check prints to the users, one hour before the start.
3. Start the day. It uses the options of the check, and waits for the start time:

   ```bash
   sudo bash rp-day.sh go B1 --project P --at 18:00 --apply
   ```

   It starts the containers of the day, switches the nightly load off, makes the check again, closes the
   pages, loads, makes the backup of both databases and gives the data to RP.
4. Read the exit code:

   | Code | What to do |
   | --- | --- |
   | 0 | The day is done |
   | 1 or 4 with "The day did not take place" | Odoo works as before. Correct the cause and start again |
   | 1 with "The day stops at the step" | Correct the cause. The same command goes on at this step |
   | 3 | A roll or another command runs. Start again after its end |
   | 5 | A person must do the last line. Then run the same command, with the option that the line names |

5. Send the text that the command prints to the users.
6. Do one document of each kind with the account of a real role, and read it in both systems.

In a second terminal, `sudo bash rp-day.sh status B1 --project P` shows the last lines of the running day.

After `go` starts, a check of 15 to 25 minutes comes before the pages close. So the text for the users
gives a time from and to, and the length of the closed time.

## 4. The text for the users

`check`, `go` and `back` print it and save it in `/opt/perodua-rp-day/P/DAY/text-for-users.txt`.

- Owner day, before: `These pages take no change for about 30 minutes between 18:00 and 18:55: Goods in.`
- Owner day, after: `These pages take changes again: Goods in.`
- Page day, before: `After 18:00 the menu opens these pages in RP: ...`

## 5. The way back

Bring the days back in the opposite order. The first command shows the steps, the second does them:

```bash
sudo bash rp-day.sh back B1 --project P
sudo bash rp-day.sh back B1 --project P --apply
```

- A day that is not complete, while RP does not own the data: `abort` in place of `back`. `abort` refuses a day
  that RP has already, and also page days that the menu opens in RP already.
- No way back uses a backup. The numbers of Odoo go on above those of RP.
- RP finishes the documents that a user made in RP. While such documents of any owner day are open, `jobs` and
  `timed` stay on, and the command names the later command that stops them.
- `sudo bash rp-day.sh open B1 --project P` shows the open documents on both sides. Exit code 1 means that
  Odoo still has open documents of its own.

| Day | Before and during its way back |
| --- | --- |
| Page day | Nothing. `--page PAGE` brings only one page back |
| `B1` | The values that users typed in an MVP in RP do not go to Odoo. The script writes them into a file before it changes anything, and again when a value changed until the end of the day. Its last lines and the log name the files. A person enters the values in Odoo |
| `B2`, `B3`, `B4`, `BF` | Nothing. The script gives the number series back in the shell of Odoo |
| `B5` | A person enters the changes of `B5-changes.csv` in Odoo and selects the records that Odoo sends: `--chosen FILE` |
| `B6` | Close the sign-in of both systems: `--closed "WORDS"`. Let the web tier send the partner messages to Odoo: `--door "WORDS"`. An account that exists only in RP needs `--made FILE` |

The files of the program are in `/opt/P/reports/days`. The path `/reports/days` in a line of the program is
this folder.

The typed values of `B1` are in `/opt/P/reports/day-files/typed-plans-TIME.jsonl.gz`. Each line has the name of a
table of RP and one row as JSON: the plans, their lines, the allowances, the opening balances of a month and of
a day, the notes and the reasons for no IDDI. The script reads the file again before it goes on. When the file
is not complete, nothing goes back. The script deletes no such file.

## 6. The last day, B6

- The nightly load ends. `go B6` leaves its timer off, and `back B6` switches it on.
- `go B6` starts `wom_people`, which sends the users to WOM. `back B6` stops it first.
- This kit has no container for the sign-in site of RP (`rp.compat.sign_in_hub_site`) and for
  `sign_out_sender`. The release needs them before `B6`. Without them, do not start `B6`.
- The web tier must send `/perodua/api/v1/` to RP at the step `door`. The command waits with exit code 5.
  Do it, then run the same command with `--door "WHO DID IT AND WHEN"`.
- The reporting views come from the command `integrations.reporting.from_rp` in the image of the App. The
  step `views` of the program names it.

## 7. What the script does by itself

| Need of the program | What the script does |
| --- | --- |
| The rights of Odoo | Runs the script of `page_rights` in the shell of Odoo and compares the answer |
| A backup of both databases | `pg_dump` of the App with a proof that it can be read, and a backup of RP |
| A step of `odoo_back.py` | Runs it in the shell of Odoo with the file of RP |
| The number series | Gives them back in the shell of Odoo |
| The typed values before the way back of `B1` | `rp-service.sh tool typed-plans` writes them into a file and reads it again |
| `--names` and `--role-file` of `B6` | Runs the two scripts in the shell of Odoo |

The backups of Odoo are in `/opt/perodua-rp-day/P/DAY/backups`. The script never deletes them. Remove an old
one when its day is accepted. The check says how much room the next one needs.

A command that was stopped goes on at the right step: start the same command again. The state, the log and
the answers of all programs are in `/opt/perodua-rp-day/P/DAY`. Only root can read them.
