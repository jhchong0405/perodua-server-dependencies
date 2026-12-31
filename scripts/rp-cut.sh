#!/usr/bin/env bash
set +x
set -Eeuo pipefail
export LC_ALL=C
umask 077

SCRIPT_PATH=$(realpath -- "${BASH_SOURCE[0]}")
PROGRAM=${SCRIPT_PATH%/*}/rp-cut/cut.py
DOMAINS='forecast seasons demand' PROJECTS='perodua-rp perodua-rp-uat'
COMMAND='' DOMAIN='' PROJECT='' NON_INTERACTIVE=0 GIVEN=() PASSED=()

usage() {
    cat <<'HELP'
Usage, on the App server:
       sudo bash rp-cut.sh key    --domain D --project P [--dry-run]
       sudo bash rp-cut.sh check  --domain D --project P --rights FILE [--at HH:MM]
                                  [--history FILE --month FILE]
                                  [--owner-decision "TEXT"] [--dry-run]
       sudo bash rp-cut.sh cut    --domain D --project P --backup FILE
                                  [--owner-decision "TEXT"] [--dry-run]
       sudo bash rp-cut.sh abort  --domain D --project P [--dry-run]
       sudo bash rp-cut.sh back   --domain D --project P [--rp-lost] [--dry-run]
       sudo bash rp-cut.sh status --domain D --project P

Gives one domain of Odoo to the RP service, or brings it back.

--domain   forecast, seasons (Season Events) or demand (Demand History: the demand loads
           and Transfer Demand History). RP can own demand only while it owns forecast, so
           demand goes to RP after forecast and comes back before it.
--project  The RP service, as in rp-service.sh: perodua-rp (the App of /dev) or
           perodua-rp-uat (the App of /uat).

key        Makes the key with which RP signs in to the App, for the domain forecast. It
           writes the key into Odoo and into the volume of rp-service.sh. Then it proves
           the key: Odoo must take it and refuse a wrong one. No person sees the key. The
           same command again makes a new key on both sides. It refuses while RP owns
           the domain.
check      Reads each point that must be right before a cut, and prints one line for
           each point: GO or STOP, and the reason. It changes nothing. When all other
           points are GO, it makes a dry run of the load if there is none of this day.
           It prints the closed time and the text for the users.
           --rights FILE  The report of tools.odoo_exit.cut_rights. For demand: the report
                          of tools.odoo_exit.page_rights.
           --history FILE, --month FILE  Only for demand, on a copy with the real rows: the
                          report of tools.odoo_exit.demand_history, and the report of
                          tools.odoo_exit.demand_month compare. Both must say EQUAL and
                          name the rows that they compared. No decision passes a
                          difference.
           --at HH:MM     The planned start (default: in one hour).
           --owner-decision "TEXT"  The owner permits a cut at the turn of a month and
                          with a proof that is not complete. TEXT has 10 characters or
                          more and no line break. One good load is still necessary, and
                          no event may be wrong.
cut        Needs a check with GO of the last 12 hours, and waits for its start time.
           Odoo refuses changes of the domain, RP loads the rows and becomes the owner,
           and the users go to RP. Then it makes a backup of RP and compares both sides.
           When a step fails before RP is the owner, everything goes back by itself.
           After that, the script stops and prints the command that goes on.
           --backup FILE  Three lines about the backup of Odoo: NAME=, SIZE= (bytes)
                          and TIME= (with the offset, such as +0800).
           The owner decision comes from the check. The option is not necessary here: with
           another text the cut refuses.
abort      Ends a cut that is not complete: Odoo is the owner again. It refuses when RP
           is the owner already.
back       Brings the domain back to Odoo, on the same day or after weeks. RP first
           sends its last changes, and both sides must be equal. For forecast and
           demand the pages of RP are away during the last comparison.
           --rp-lost  RP does not run any more. Odoo goes on with the last rows that
                      RP sent. It refuses while RP answers.
status     Shows the last command with its steps, the owners, the guard and the check.

A command that was stopped goes on at the right step: start the same command again.
The state, the log and the text for the users are in /opt/perodua-rp-cut/P/D.

--dry-run  Prints what the command would do, and changes nothing.
--config FILE  The settings of the RP service, when its folder is lost.
--dir DIR, --rp-dir DIR  Other folders than /opt/perodua-rp-cut and /opt/P.
--non-interactive, or KIT_NON_INTERACTIVE=1 in the environment: accepted by every
           command. This script never asks a question.
Exit codes: 0 done; 1 error, or a cut that did not take place; 2 usage; 3 another
command or a roll runs; 4 check found a STOP.
HELP
}
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s (see: bash rp-cut.sh --help)\n' "$*" >&2; exit 2; }

COMMAND=${1:-}
[[ -n $COMMAND ]] || { usage >&2; exit 2; }
shift
case $COMMAND in -h|--help|help) usage; exit 0 ;; esac
while (($#)); do
    case $1 in
        --domain|--project|--dir|--rp-dir|--config|--backup|--rights|--history|--month|--at|--owner-decision)
            (($# >= 2)) || usage_error "Missing value for $1"
            [[ -n $2 ]] || usage_error "Empty value for $1"
            case $1 in
                --domain) DOMAIN=$2 ;;
                --project) PROJECT=$2 ;;
            esac
            GIVEN+=("$1") PASSED+=("$1" "$2")
            shift 2 ;;
        --rp-lost|--dry-run) GIVEN+=("$1") PASSED+=("$1"); shift ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        *) usage_error "Unknown argument: $1" ;;
    esac
done
case ${KIT_NON_INTERACTIVE:-} in
    ''|0) ;;
    1) NON_INTERACTIVE=1 ;;
    *) usage_error 'KIT_NON_INTERACTIVE must be 1 (never ask) or 0 (ask on a terminal).' ;;
esac
((NON_INTERACTIVE == 0)) || export KIT_NON_INTERACTIVE=1
allowed() {
    local option
    for option in "${GIVEN[@]}"; do
        [[ " --domain --project --dir --rp-dir --config $* " == *" $option "* ]] || usage_error "$option does not belong to $COMMAND"
    done
}
case $COMMAND in
    key) allowed --dry-run ;;
    check) allowed --rights --history --month --at --owner-decision --dry-run ;;
    cut) allowed --backup --owner-decision --dry-run ;;
    abort) allowed --dry-run ;;
    back) allowed --rp-lost --dry-run ;;
    status) allowed ;;
    *) usage_error "Unknown command: $COMMAND" ;;
esac
[[ -n $DOMAIN && $DOMAIN != *' '* && " $DOMAINS " == *" $DOMAIN "* ]] || usage_error "Give --domain with one of these: $DOMAINS"
[[ -n $PROJECT && $PROJECT != *' '* && " $PROJECTS " == *" $PROJECT "* ]] || usage_error "Give --project with one of these: $PROJECTS"
[[ $EUID -eq 0 ]] || die 'Run with sudo or as root.'
command -v docker > /dev/null || die 'Docker is required: sudo bash install-dependencies.sh --role app'
command -v curl > /dev/null || die 'curl is required: sudo apt-get install curl'
if ! command -v python3 > /dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    die 'Python 3.11 or later is required: sudo apt-get install python3'
fi
exec python3 -B "$PROGRAM" "$COMMAND" "${PASSED[@]}"
