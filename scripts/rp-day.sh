#!/usr/bin/env bash
set +x
set -Eeuo pipefail
export LC_ALL=C
umask 077

SCRIPT_PATH=$(realpath -- "${BASH_SOURCE[0]}")
FOLDER=${SCRIPT_PATH%/*} NON_INTERACTIVE=0 PASSED=()

usage() {
    cat <<'HELP'
Usage, on the App server:
       sudo bash rp-day.sh days   --project P
       sudo bash rp-day.sh check  DAY... --project P [--at HH:MM] [OPTION]... [--dry-run]
       sudo bash rp-day.sh go     DAY... --project P [--at HH:MM] [OPTION]... [--apply]
       sudo bash rp-day.sh abort  DAY... --project P [--apply]
       sudo bash rp-day.sh back   DAY... --project P [OPTION]... [--apply]
       sudo bash rp-day.sh status DAY... --project P
       sudo bash rp-day.sh open   [DAY]... --project P

Runs one switch day of the way from Odoo to RP, or its way back. It makes the backups,
the steps in the shell of Odoo and the locks itself, and calls the program of the days
(tools.odoo_exit.day_switch) in the refresh image. Without --apply, go, abort and back
change nothing.

DAY        A page day (A1 to A13, OA1 to OA5, FA1, FA3): the menu of Odoo opens these pages
           in RP. More than one page day goes in one switch, with one load. Or one owner
           day (B1, B2, B3, B4, BF, B5, B6): RP owns the data. An owner day goes alone.
--project  The RP service, as in rp-service.sh: perodua-rp (the App of /dev) or
           perodua-rp-uat (the App of /uat).

days       Lists the days, their domains and what comes before each of them.
check      Reads each point that must be right, and prints one line for each point: GO or
           STOP, and the reason. It takes the rights of Odoo itself. It prints the closed
           time and the text for the users. go uses its options for 12 hours.
go         Starts the containers that the day needs, switches the nightly load off, runs
           the day and makes everything ready again. When the day does not take place,
           everything goes back by itself. When RP owns the data already, it stops, and
           the same command goes on at that step.
abort      Ends a go that is not complete, while RP does not own the data. It refuses a day
           that RP has already.
back       Brings the day back to Odoo. Bring the days back in the opposite order. The
           containers of RP that finish documents of RP stay on. For B1 it first writes the
           values that users typed in an MVP in RP into a file, and names the file.
status     Shows the last command with its steps, the day and the containers. While a
           command runs, it shows the last lines of it.
open       Shows the open documents of each owner day in Odoo and in RP.

--apply    Does it. --dry-run is the same as no --apply. For check, --dry-run saves nothing.
--at HH:MM The start time that the users know. go waits for it.

Options of the day, one value each. The file options are files on this server:
  --owner-decision "TEXT"  --sends "TEXT"  --power-range FROM-TO  --batch-range FROM-TO
  --receipts FOLDER  --rights FILE  --backups FILE
  page days: --leave-out PAGE,PAGE  --looked FILE   back of a page day: --page PAGE
  B5 and B6: --contacts take|leave  --compared FILE
  B6: --issuer ADDRESS  --passwords take|new  --second-step take|leave
      --accept-settings "TEXT"  --door "TEXT"  --names FILE  --role-file FILE
  back of B5 and B6: --chosen FILE  --closed "TEXT"  --made FILE  --odoo-report FILE
The number ranges come from RP_POWER_RANGE and RP_BATCH_RANGE of the settings when they
are not given. The script makes --rights, --backups, --names, --role-file and
--odoo-report itself. Words after -- go to the program of the days unchanged. --apply is not one of them.

The state, the log, the backups of Odoo and the text for the users are in
/opt/perodua-rp-day/P/DAY.
--dir DIR, --rp-dir DIR  Other folders than /opt/perodua-rp-day and /opt/P.
--non-interactive, or KIT_NON_INTERACTIVE=1 in the environment: accepted by every
           command. This script never asks a question.
Exit codes: 0 done; 1 error, or a day that did not take place (open: Odoo still has open
documents); 2 usage; 3 another command or a roll runs; 4 a point says STOP; 5 it waits
for a person: do what the last lines say, then run the same command again.
HELP
}
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s (see: bash rp-day.sh --help)\n' "$*" >&2; exit 2; }

(($#)) || { usage >&2; exit 2; }
case $1 in -h|--help|help) usage; exit 0 ;; esac
while (($#)); do
    case $1 in
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        --) PASSED+=("$@"); break ;;
        *) PASSED+=("$1"); shift ;;
    esac
done
case ${KIT_NON_INTERACTIVE:-} in
    ''|0) ;;
    1) NON_INTERACTIVE=1 ;;
    *) usage_error 'KIT_NON_INTERACTIVE must be 1 (never ask) or 0 (ask on a terminal).' ;;
esac
((NON_INTERACTIVE == 0)) || export KIT_NON_INTERACTIVE=1
[[ $EUID -eq 0 ]] || die 'Run with sudo or as root.'
command -v docker > /dev/null || die 'Docker is required: sudo bash install-dependencies.sh --role app'
command -v curl > /dev/null || die 'curl is required: sudo apt-get install curl'
if ! command -v python3 > /dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    die 'Python 3.11 or later is required: sudo apt-get install python3'
fi
export PYTHONPATH=$FOLDER/rp-cut
exec python3 -B "$FOLDER/rp-day/day.py" "${PASSED[@]}"
