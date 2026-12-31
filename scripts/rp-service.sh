#!/usr/bin/env bash
set +x
set -Eeuo pipefail
export LC_ALL=C
umask 077
for name in "${!RP_@}"; do unset "$name"; done

SCRIPT_PATH=$(realpath -- "${BASH_SOURCE[0]}")
SCRIPT_DIR=${SCRIPT_PATH%/*}
SOURCE_DIR=$SCRIPT_DIR/rp-service
PROJECTS=(perodua-rp perodua-rp-uat)
PROJECT=${PROJECTS[0]}
DEPLOY_DIR='' SELECT='' SERVICE='the RP service'
UNIT_DIR=/etc/systemd/system
ROUTES_FILE=/etc/perodua-https/routes.conf
ROLL_LOCKS=(/root/grey-oracle.lock /root/uat.lock)
LOADS=perodua-rp-loads
IDENTITY=.rp-service
LAST_GOOD=.last-good
IMAGE_UID=10001
PLATFORM=linux/amd64
PULL_SECONDS=900
WAIT_SECONDS=${PERODUA_RP_WAIT:-180}
UP_SECONDS=${PERODUA_RP_UP:-900}
LIMIT=()
WITHOUT_REPORT=4 TOO_LONG=124 NO_ANSWER=2
MINUTE=${PERODUA_RP_MINUTE:-60} CALL_SECONDS=${PERODUA_RP_CALL:-90} END=0 LEAST=1 LAST_STEP='' LEFT=''
TIMER_WAIT=${PERODUA_RP_TIMER_WAIT:-900} TIMER_FRESH=10800 TIMER_AGAIN=2
UNFINISHED="SELECT format('DROP DATABASE %I', datname) FROM pg_database WHERE datconnlimit = -2 AND datname IN ('rp_scratch', 'rp_next', 'rp_retired') \\gexec"
LEFTOVER="SELECT 'DROP DATABASE rp_restore WITH (FORCE)' FROM pg_database WHERE datname = 'rp_restore' \\gexec"
NOBODY=999999999999
DB_NEEDS=4
API=/uiux/api
GATEWAY=http://odoo:8069/perodua/api/v1
ADAPTER=http://perodua-oracle-adapter2:8793
ADAPTER_KEY=ISS_SERVE_RP_API_KEY_FILE KEY_FOLDER=/run/rp/adapter ADAPTER_FILE=''
HELD_KEY=.key.held OLD_KEY=.key.old UNAPPROVED=5 PROOF=''
BACKGROUND=(worker changes jobs timed wom_people) WOM=https://stgisswom.perodua.com.my/api
BACKGROUND_KEYS='RP_CHANGES_MEMORY|RP_JOBS|RP_JOBS_MEMORY|RP_TIMED_MEMORY|RP_PEOPLE_MEMORY|RP_WOM_ENDPOINT|RP_RPPC_MODE'
LEDGER=forecast-proof.json PROOF_LIMIT=120
DIFFERENT=2 WITH_DIFFERENCE=4
DAY_FILES=day-files DAY_REST=60 PLANS_SECONDS=1800 TARGETS_SETTING=ISS_SERVE_RP_TARGETS
STEADY_SECONDS=${PERODUA_RP_STEADY:-10}
SETTINGS=(RP_HOST RP_PREFIX RP_PORT RP_ISSUER RP_HUB_BASE RP_APP_DIR RP_SOURCE_DATABASE RP_COMPANY
          RP_DB_MEMORY RP_API_MEMORY RP_WEB_MEMORY RP_MIGRATE_MEMORY RP_REFRESH_MEMORY RP_REFRESH_TIME RP_REFRESH_LIMIT
          RP_FREE_DISK RP_BACKUP_TIME RP_BACKUP_KEEP RP_WORKER RP_WORKER_MEMORY RP_GATEWAY_URL RP_ADAPTER_URL
          RP_CHANGES RP_CHANGES_MEMORY RP_JOBS RP_JOBS_MEMORY RP_REFRESH_WITHOUT RP_TIMED RP_TIMED_MEMORY
          RP_WOM_PEOPLE RP_PEOPLE_MEMORY RP_WOM_ENDPOINT RP_RPPC_MODE RP_POWER_RANGE RP_BATCH_RANGE)
LATER=(RP_BACKUP_TIME RP_BACKUP_KEEP RP_WORKER RP_WORKER_MEMORY RP_GATEWAY_URL RP_ADAPTER_URL
       RP_CHANGES RP_CHANGES_MEMORY RP_JOBS RP_JOBS_MEMORY RP_REFRESH_WITHOUT RP_TIMED RP_TIMED_MEMORY
       RP_WOM_PEOPLE RP_PEOPLE_MEMORY RP_WOM_ENDPOINT RP_RPPC_MODE RP_POWER_RANGE RP_BATCH_RANGE)
RP_HOST=stgiss.perodua.com.my RP_PREFIX=/rp RP_PORT=18762
RP_ISSUER=https://stgiss.perodua.com.my/dev/uiux/api/oidc RP_HUB_BASE=http://127.0.0.1:8110/dev
RP_APP_DIR=/opt/perodua-app-demo RP_SOURCE_DATABASE=perodua_oracle2 RP_COMPANY=1
RP_DB_MEMORY=4g RP_API_MEMORY=768m RP_WEB_MEMORY=128m RP_MIGRATE_MEMORY=512m RP_REFRESH_MEMORY=3g
RP_REFRESH_TIME=02:30 RP_REFRESH_LIMIT=60 RP_FREE_DISK=10g
RP_REFRESH_WITHOUT=
RP_BACKUP_TIME=01:00 RP_BACKUP_KEEP=7 UNSAVED=''
RP_WORKER=off RP_WORKER_MEMORY=1g RP_GATEWAY_URL=
RP_ADAPTER_URL=
RP_CHANGES=off RP_CHANGES_MEMORY=384m RP_JOBS=off RP_JOBS_MEMORY=384m
RP_TIMED=off RP_TIMED_MEMORY=384m RP_WOM_PEOPLE=off RP_PEOPLE_MEMORY=256m
RP_WOM_ENDPOINT=
RP_RPPC_MODE=
RP_POWER_RANGE=
RP_BATCH_RANGE=
RELEASE=(RP_COMMIT RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE RP_ORACLE_QUERIES)
RP_COMMIT='' RP_SERVICE_IMAGE='' RP_REFRESH_IMAGE='' RP_DB_IMAGE='' RP_WEB_IMAGE='' RP_ORACLE_QUERIES=''
SOURCE_HOST='' SOURCE_PORT='' SOURCE_USER='' APP_NETWORK=''
APP_FILES=(beside.yml beside.conf.template bootstrap.sql)
GENERATION=("${APP_FILES[@]}" service.yml launch.py checks.py release.env rp-service.sh rp-service.env compose.env)
UNITS=() TIMERS=()
CHOICE=refresh-timer-off BACKUP_CHOICE=backup-timer-on ALARMS_CHOICE=alarms-timer-on
RECORD=last-refresh BACKUPS=backups
BACKUP_FILES=(about database.dump database.sql roles.sql rows)
SWAP_ATTEMPTS=20
PIN='^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$'
QUERIES='^rp_[a-z0-9_]+:[0-9a-f]{64}(,rp_[a-z0-9_]+:[0-9a-f]{64})*$'
COMMAND='' CONFIG='' RELEASE_FILE='' CONFIRM='' PURGE=0 DRY_RUN=0 TIMER=0 NON_INTERACTIVE=0 NO_PULL=0
NO_CALCULATE=0 WITH_ROLL_LOCK=0 ALL_SETS=0 SETS='' SILENT=() USED='' DOMAIN='' GUARD_WAIT='' ONLY_LAST=0 AFTER_LOST=0 KEPT='' PERSON='' DATABASE='' OLDER=''
TEMP_DIR='' STAGE='' COPY='' LENT='' SAVED_KEY='' ONCE=0 UNDO=0 MADE=0 PAUSED=() STARTING=() NEW_ROLES=() ARGS=() GIVEN=() WORDS=()

usage() {
    cat <<HELP
Usage, on the App server:
       sudo bash rp-service.sh install [--config FILE] [--release FILE] [--dry-run]
       sudo bash rp-service.sh update [--config FILE] [--release FILE] [--dry-run]
       sudo bash rp-service.sh status
       sudo bash rp-service.sh refresh [--timer | --with-roll-lock] [--all] [--no-calculate] [--dry-run]
       sudo bash rp-service.sh backup [--timer | --with-roll-lock] [--dry-run]
       sudo bash rp-service.sh restore FILE [--dry-run]
       sudo bash rp-service.sh timer on|off [refresh|backup|alarms] [--dry-run]
       sudo bash rp-service.sh keys [--dry-run]
       sudo bash rp-service.sh allow FILE [--dry-run]
       sudo bash rp-service.sh hub-entry [--config FILE] < PRESENT_VALUE
       sudo bash rp-service.sh gateway-key [--dry-run] < FILE
       sudo bash rp-service.sh adapter-key [--dry-run]
       sudo bash rp-service.sh wom-key [--dry-run]
       sudo bash rp-service.sh background on|off NAME... [--dry-run]
       sudo bash rp-service.sh alarms [--dry-run]
       sudo bash rp-service.sh api stop|start [--dry-run]
       sudo bash rp-service.sh owner forecast|demand odoo [--dry-run]
       sudo bash rp-service.sh owner demand odoo --after-lost [--dry-run]
       sudo bash rp-service.sh tool guard on|off|state --domain DOMAIN [--wait N] [--dry-run]
       sudo bash rp-service.sh tool comparison [--domain demand] [--last]
       sudo bash rp-service.sh tool proof show
       sudo bash rp-service.sh tool proof add FILE [--dry-run]
       sudo bash rp-service.sh tool sql runs|waiting|owner|number|demand
       sudo bash rp-service.sh tool gateway [--dry-run]
       sudo bash rp-service.sh tool adapter [oracle] [--dry-run]
       sudo bash rp-service.sh tool demand-source hq|rppc --user N --database NAME [--version N] [--dry-run]
       sudo bash rp-service.sh tool targets DAY [check] [--dry-run]
       sudo bash rp-service.sh tool rights FILE
       sudo bash rp-service.sh tool day-file NAME FILE
       sudo bash rp-service.sh tool typed-plans [DIGEST]
       sudo bash rp-service.sh tool day [--with-roll-lock] -- COMMAND [DAY]... [OPTION]...
       sudo bash rp-service.sh stop [--dry-run]
       sudo bash rp-service.sh uninstall --confirm $PROJECT [--purge] [--dry-run]
Every command also takes --project NAME (default $PROJECT), --dir DIR (default
/opt/NAME) and --unit-dir DIR (default $UNIT_DIR).

install    Runs the RP service beside the App: the Compose project $PROJECT with
           a database, the API and a web container, on 127.0.0.1:$RP_PORT only. The
           images come by digest from rp-service/release.env. The web image is the
           one that the App in RP_APP_DIR runs. The database makes its passwords
           at its first start. Two timers start: the refresh each night and the
           public keys of the sign-in hub each 5 minutes. Until the first refresh
           the pages have no data, and until allow nobody can sign in.
update     The same on an installed service, with new images, settings or files. It
           also starts a stopped service. When the new release does not start, the
           last good one runs again. After timer off, install and update start only
           the timer of the keys. After a change of RP_ISSUER nobody can sign in
           until allow: the numbers of the users are other persons on another hub.
           With RP_WORKER=on the service also runs the worker: it calculates the
           forecast runs of RP and sends the forecasts to the App. It needs the key
           of gateway-key, the address RP_GATEWAY_URL and RP_WORKER_MEMORY of free
           memory. The worker starts last and stops before the database.
           With RP_ADAPTER_URL the worker also reads Oracle through the adapter of
           this App. The command takes the own key of RP from the file that the
           adapter reads, proves it, and compares the queries of the adapter with
           those that the release approves. It asks Oracle nothing. When the queries
           are not the same later, update and alarms hold the key back, and RP reads
           nothing from Oracle until they are the same again. An empty
           RP_ADAPTER_URL takes the key out of RP again. RP_CHANGES=on runs the
           reader of the changes of the App, and RP_JOBS=on runs the interface jobs of
           RP. RP_TIMED=on runs the timed worker, and RP_WOM_PEOPLE=on sends the users
           to WOM. All need the worker. RP_WOM_ENDPOINT is the address of WOM, the same
           as in the App, and wom-key gives RP the key of WOM. RP_POWER_RANGE and
           RP_BATCH_RANGE are the own numbers of RP (FROM-TO) for rp-day.sh.
           RP_REFRESH_WITHOUT names the page sets of the release that a refresh leaves
           out, such as "stock export". Their pages are then closed in RP, and the
           refresh is shorter. Empty, the default, loads all sets. The command refuses
           a name that the release does not have, and a set that a domain of RP needs.
           It loads nothing: the next refresh follows the setting.
--project  The service: ${PROJECTS[0]} (the App of /dev) or ${PROJECTS[1]} (the App of
           /uat). Each one has its own folder, containers, networks, volumes, database,
           port, timers, locks, users and settings. Without --config, an install takes
           the values of its App. Two services on one server need folders beside each
           other, such as the default ones.
--config   KEY=VALUE lines over the saved settings (see rp-service.env.example).
--release  Another file than rp-service/release.env.
status     The release, the address, the keys, the number of users, the worker, the
           Oracle adapter, the open alarms, the last refresh, the last good backup,
           the timers, the memory limits and the containers.
refresh    Loads a new RP database from the database of the App and puts it into
           service. The running data stays when a step fails. It does not start
           while a roll holds ${ROLL_LOCKS[0]} or ${ROLL_LOCKS[1]}, while
           a refresh, a backup or a restore of the other project runs, or when the
           disk has less free space than RP_FREE_DISK. A refresh that runs longer
           than RP_REFRESH_LIMIT minutes is stopped and counts as failed. The end of a
           refresh and status warn when it used more than three quarters of them.
           --all loads all page sets one time, in spite of RP_REFRESH_WITHOUT.
           --dry-run loads and checks the new database and then removes it: the
           pages do not change.
           --timer is for the nightly timer: it waits up to 15 minutes for another
           command, and it does nothing when the last good refresh ended less than
           $((TIMER_FRESH / 3600)) hours ago. The timer starts at RP_REFRESH_TIME and again $TIMER_AGAIN hours later.
           --no-calculate leaves out the calculation of all forecasts after the swap.
           --with-roll-lock is for a caller that holds the lock of the rolls itself.
           The command checks that one of the two locks is held, and goes on.
backup     Writes one file with the RP database, its roles without their passwords, and
           its archives into the folder $BACKUPS (mode 0700) of the service. It keeps
           the newest RP_BACKUP_KEEP files. It starts only when a refresh can start,
           and it has the same time limit. --timer is for the daily timer, which is
           off by default. --with-roll-lock is the same as for refresh.
restore    Takes one of these files, by its path or by its name in the folder $BACKUPS.
           It loads the file into a new database, compares the number of rows of each
           table, brings that database to the running release with the present user
           list, and then puts it into service as a refresh does. All users sign in
           again. The running data stays when a step fails. --dry-run stops before
           the swap and removes the new database. The next refresh replaces the
           restored data again. While RP owns a domain, a restore loses changes. So
           it first asks Odoo and RP for the owner of each domain. It refuses, also
           with --dry-run, when one owner is not odoo or when an answer is missing.
timer      off stops the nightly timer of the refresh and keeps this choice until
           timer on. The timer of the keys does not change. After on, the timer
           starts immediately when it missed a refresh. When the service is
           stopped, on removes only the choice, and update starts the timer.
           With backup, the command switches the daily timer of the backup.
           With alarms, it switches the timer that runs alarms each 5 minutes. It is
           off by default.
keys       Reads the public keys of the hub from the App on this server. A
           failure keeps the present file.
allow      Reads the numbers of the Odoo users who may sign in, separated by line
           ends, spaces or commas. The list replaces the present one.
hub-entry  Prints the new value of perodua_client_stable.oidc_clients: the present
           value from the standard input with the client rp. It writes nothing and
           stops when an entry of the input is not valid or would change. It needs no
           root on a computer without the service.
gateway-key
           Takes one line login:password from the standard input: the account of the
           App for the forecasts of RP. Only the user of the containers can read the
           file in the volume gateway. No command shows the key, and a new key needs
           no restart. rp-cut.sh key makes this key and gives it to this command.
adapter-key
           Takes the present key of RP again from the file that the adapter reads. Run
           it after the adapter has a new key. RP needs no restart, and no command
           shows the key.
wom-key    Takes the key of WOM from the App into the volume wom of RP. It refuses when
           RP_WOM_ENDPOINT is not the WOM of the App. No command shows the key, and a
           new key needs no restart.
background on starts the background containers NAME (changes, jobs, timed or
           wom_people), and off stops them. The other containers and the pages do not
           stop. The choice stays after an update. rp-day.sh uses it.
alarms     Reads the alarms of the worker and the last comparison one time, writes
           reports/alarms.json and prints one line for each change.
api        stop takes the pages of RP away, and start brings them back. The worker
           goes on.
owner      Gives the domain forecast back to odoo in the RP database. It needs api stop,
           no open run and no row that waits for the App or that the App refused. It
           refuses the forecasts while RP owns the demand history. With demand it gives
           the demand history back: it needs api stop too, no demand load may run, no
           request of a user may wait, and each change must be in the App. It saves the
           demand loads of RP in reports/demand-records-TIME.jsonl, because the next
           refresh removes them. Use rp-cut.sh back, which does all steps in their order.
           --after-lost is for a database of RP that comes back after rp-cut.sh back
           --rp-lost: it also saves the changes that the App did not get, and takes them
           out of the queue. It refuses while the App says that RP is the owner.
tool       guard       Stops or permits the writes of the App on the tables of one
                       DOMAIN (forecast, seasons or demand), or shows on or off. It
                       waits up to N seconds for the open transactions.
           comparison  Compares each forecast of RP and of the App, and ends with
                       $WITH_DIFFERENCE for a difference. --last shows the last report of the worker.
                       With --domain demand it compares each row and each proof of the
                       demand history.
           proof       Shows the proof of the forecasts, or adds the result FILE to it.
           sql         Prints one JSON line: the open runs of RP (runs), the rows that wait
                       for the App (waiting), the owner and the time of each domain (owner)
                       or the highest forecast number (number). It only reads. For the
                       demand history: its runs, the requests of users that wait, its waiting
                       and refused rows and its highest number (demand).
           gateway     Asks the Gateway of the App for a batch that does not exist, with the
                       saved key and then with a wrong key, from the network of the App. It
                       ends with 0 only when the App takes the first and refuses the second.
           adapter     Proves that the Oracle adapter knows the saved key as the key of RP and
                       has the approved queries. It asks Oracle nothing. With oracle, and only
                       after a good proof, the adapter opens Oracle one time and the command
                       shows the name of the database. It never tries a refused login again.
           demand-source
                       Approves the Oracle database NAME and the queries of this release for
                       the demand loads of the HQ (hq) or of the RPPCs (rppc), for the Odoo user
                       N. RP must own the demand history. --version replaces that version.
           targets     Writes the list of the Oracle tables that RP may write from the owner day
                       DAY on, with those of the days before it, into a file beside the key
                       of RP at the adapter. Before that it proves the list in the image and
                       with the settings of the adapter, without a network. With check it
                       asks the running adapter if it has the list, and ends with
                       $WITH_DIFFERENCE when a table is missing. Nothing is written to Oracle.
           rights      Compares the rights that the script of the page rights read in Odoo (FILE)
                       with those of RP, and ends with $WITH_DIFFERENCE for a difference.
           day-file    Gives one FILE, or the JSON files of a folder, to the program of the
                       days, as $DAY_FILES/NAME.
           typed-plans Writes all rows of the MVPs of RP, with the values that users typed, into
                       a new file in reports/$DAY_FILES and reads the file again. The last line
                       names the file, its rows and their digest. With the DIGEST of an earlier
                       file it writes a file only when the rows are not the same any more.
           day         Runs the program of the page days and the owner days. rp-day.sh uses it,
                       makes the backups and holds the locks. The exit code is that of the
                       program: 0 done, 4 a STOP, 5 it waits.
stop       Stops the containers and the timers. update starts them again.
uninstall  Removes the containers, the networks, the timers and the program files.
           The data, the user list and the settings stay. --purge removes them too,
           with the images that the other project does not use. The backups stay in
           each case.
--dry-run  Prints what the command would do, and changes nothing.
--non-interactive, or KIT_NON_INTERACTIVE=1 in the environment: accepted by every
           command. This script never asks a question.
KIT_NO_PULL=1 in the environment: install and update use only images that are on
           this server.
Exit codes: 0 done; 1 error; 2 usage; 3 another command, a load of the other
project or a roll runs; $WITH_DIFFERENCE tool comparison found a difference.
HELP
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s (see: bash rp-service.sh --help)\n' "$*" >&2; exit 2; }
busy() { printf 'BUSY: %s\n' "$*" >&2; exit 3; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
now() { date '+%Y-%m-%d %H:%M:%S %z'; }
how() { printf 'sudo bash rp-service.sh %s%s' "$1" "$SELECT"; }
cleanup() {
    ((ONCE == 0)) || remove_runs || warn 'A container of the RP service could not be stopped'
    ((MADE == 0)) || drop_restored || warn 'The database rp_restore stays on the disk. The next refresh or restore removes it'
    ((${#PAUSED[@]} == 0)) || wake_worker || warn "The worker does not run. Run: $(how update)"
    [[ -z $LENT ]] || rm -f -- "${LENT:?}"
    [[ -z $COPY ]] || rm -rf -- "${COPY:?}"
    ((UNDO == 0)) || mv -f -- "$STAGE/before.env" "$DEPLOY_DIR/compose.env"
    ((${#STARTING[@]} == 0)) || undo_background
    [[ -z $TEMP_DIR ]] || rm -rf -- "${TEMP_DIR:?}"
    [[ -z $STAGE ]] || rm -rf -- "${STAGE:?}"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

lock_file() {
    local base=/run/lock
    [[ -d $base ]] || base=/run
    printf '%s/%s.lock' "$base" "$1"
}
open_lock() {
    exec 9> "$(lock_file "$PROJECT")"
    flock -w "${1:-0}" 9
}
lock() { open_lock || busy 'Another rp-service.sh command runs now. Nothing was changed.'; }
roll_lock() {
    local file
    for file in "${ROLL_LOCKS[@]}"; do
        if [[ -e $file ]] && ! flock -n "$file" true; then
            printf '%s' "$file"
            return 0
        fi
    done
    return 1
}
no_roll() {
    local file
    if file=$(roll_lock); then busy "A roll holds $file. Nothing was changed."; fi
}
old_neighbour() {
    local name script
    for name in "${PROJECTS[@]}"; do
        script=${DEPLOY_DIR%/*}/$name/rp-service.sh
        if [[ $name != "$PROJECT" && -f $script ]] && ! grep -qF -- "$LOADS" "$script"; then
            printf 'The RP service in %s has the script of an older kit, and its refresh does not wait for this service. First update that service with this kit.' \
                "${script%/*}"
            return 0
        fi
    done
    return 1
}
neighbour_has() {
    local name
    for name in "${PROJECTS[@]}"; do
        [[ $name == "$PROJECT" ]] || ! grep -qsxF -- "$1" "${DEPLOY_DIR%/*}/$name/images" || return 0
    done
    return 1
}
give_up() {
    ((DRY_RUN)) || record "$1" "$2" "$3"
    (($3 != 3)) || busy "$4"
    die "$4"
}
take_lock() {
    local started
    if ((TIMER == 0)); then
        lock
        return 0
    fi
    started=$(now)
    ! open_lock "$TIMER_WAIT" || return 0
    if installed && ((DRY_RUN == 0)) && [[ $(last RESULT) != running ]]; then record skipped "$started" 3; fi
    busy "Another rp-service.sh command runs for a long time. $1"
}
hold_loads() {
    local text seconds=0
    ((TIMER == 0)) || seconds=$TIMER_WAIT
    if text=$(old_neighbour); then give_up failed "$1" 1 "$text $2"; fi
    exec 7>> "$(lock_file "$LOADS")"
    flock -w "$seconds" 7 || give_up skipped "$1" 3 "A refresh, a backup or a restore of the other RP service runs. $2"
    if text=$(roll_lock); then
        ((WITH_ROLL_LOCK)) || give_up skipped "$1" 3 "A roll holds $text. $2"
    elif ((WITH_ROLL_LOCK)); then
        give_up failed "$1" 1 "Nobody holds ${ROLL_LOCKS[*]} now, and --with-roll-lock needs a caller that holds the lock of the rolls. $2"
    fi
}
has_systemd() { [[ -d /run/systemd/system ]]; }

on() {
    case $1 in
        worker) [[ $RP_WORKER == on ]] ;;
        changes) [[ $RP_CHANGES == on ]] ;;
        jobs) [[ $RP_JOBS == on ]] ;;
        timed) [[ $RP_TIMED == on ]] ;;
        wom_people) [[ $RP_WOM_PEOPLE == on ]] ;;
    esac
}
profile_of() { if [[ $1 == wom_people ]]; then echo people; else echo "$1"; fi; }
memory_of() { if [[ $1 == wom_people ]]; then echo RP_PEOPLE_MEMORY; else echo "RP_${1^^}_MEMORY"; fi; }
worker_on() { on worker; }
adapter_on() { [[ -n $RP_ADAPTER_URL ]]; }
compose_in() {
    local directory=$1 name more=()
    shift
    if [[ $1 != run && $1 != exec ]]; then
        for name in "${BACKGROUND[@]}"; do ! on "$name" || more+=(--profile "$(profile_of "$name")"); done
    fi
    "${LIMIT[@]}" docker compose --project-name "$PROJECT" --project-directory "$directory" --env-file "$directory/compose.env" \
        --file "$directory/beside.yml" --file "$directory/service.yml" "${more[@]}" "$@"
}
compose() { compose_in "$DEPLOY_DIR" "$@"; }
project_items() { docker "$@" --filter "label=com.docker.compose.project=$PROJECT"; }
quick() {
    local code=0
    timeout -k 10 "$CALL_SECONDS" "$@" || code=$?
    ((code != 124 && code != 137)) || warn "Docker did not answer in $CALL_SECONDS seconds ($1 $2)"
    return "$code"
}
runs() { quick docker ps --all --quiet --filter label=com.docker.compose.oneoff=True --filter "label=com.docker.compose.project=$PROJECT"; }
containers() {
    quick docker ps "${@:2}" --quiet --filter "label=com.docker.compose.service=$1" --filter "label=com.docker.compose.project=$PROJECT"
}
background() {
    local name found
    for name in "${BACKGROUND[@]}"; do
        found=$(containers "$name" "$@") || return 1
        [[ -z $found ]] || printf '%s\n' "$found"
    done
}
stop_worker() {
    local found ids=()
    found=$(background "$@") || return 1
    [[ -n $found ]] || return 0
    mapfile -t ids <<< "$found"
    quick docker stop -t 30 "${ids[@]}" > /dev/null || return 1
    [[ ${1:-} != --all ]] || quick docker rm --force "${ids[@]}" > /dev/null
}
pause_worker() {
    local found
    found=$(background) || return 1
    [[ -z $found ]] || mapfile -t PAUSED <<< "$found"
    stop_worker
}
wake_worker() {
    local ids=("${PAUSED[@]}")
    PAUSED=()
    ((${#ids[@]} == 0)) || quick docker start "${ids[@]}" > /dev/null
}
life() {
    local id
    id=$(containers "$1" --all) || return 1
    [[ -n $id && $id != *$'\n'* ]] || return 1
    quick docker inspect --format '{{.State.Status}} {{.State.StartedAt}}' "$id"
}
lives() {
    local name found
    for name in "${BACKGROUND[@]}"; do
        on "$name" || continue
        found=$(life "$name") || return 1
        [[ $found == 'running '* ]] || return 1
        printf '%s\n' "$found"
    done
}
worker_steady() {
    local before
    before=$(lives) || return 1
    sleep "$STEADY_SECONDS"
    [[ $(lives) == "$before" ]]
}
remove_runs() {
    local found ids=()
    found=$(runs) || return 1
    [[ -n $found ]] || return 0
    mapfile -t ids <<< "$found"
    quick docker stop -t 60 "${ids[@]}" > /dev/null || true
    quick docker rm --force "${ids[@]}" > /dev/null || true
    found=$(runs) && [[ -z $found ]]
}
over() { ((END && SECONDS >= END)); }
till_end() {
    local left=$((END - SECONDS))
    ((left >= LEAST)) || left=$LEAST
    timeout --foreground -k 30 "$left" "$@"
}
until_end() {
    if [[ $2 == compose ]] && ((END - SECONDS > CALL_SECONDS)); then
        quick "$@"
        return
    fi
    till_end "$@"
}
run_state() { quick docker inspect --format '{{.State.Running}} {{.State.ExitCode}}' "$1" || true; }
stop_late() {
    local state
    state=$(run_state "$1")
    if [[ $state != "false "* ]]; then
        [[ -z $state ]] || LAST_STEP=$(quick docker logs --tail 1 "$1" 2>&1) || LAST_STEP=''
        quick docker stop -t 60 "$1" > /dev/null || true
        state=$(run_state "$1")
        [[ $state == "false 0" || $state == "false $WITHOUT_REPORT" ]] || return "$TOO_LONG"
    fi
    return "${state#false }"
}
run_once() {
    local code=1 id
    LEFT=''
    if ! remove_runs; then
        LEFT=before
        return 1
    fi
    ONCE=1
    if id=$(compose run --detach --no-deps -T "$@" < /dev/null); then
        id=${id##*$'\n'}
        if ! "${LIMIT[@]}" docker logs --follow "$id" || ! code=$("${LIMIT[@]}" docker wait "$id"); then
            code=1
            if over; then
                code=0
                stop_late "$id" || code=$?
            fi
        fi
    elif over; then
        code=$TOO_LONG
    fi
    remove_runs || LEFT=after
    ONCE=0
    return "$code"
}
drop_unfinished() {
    compose exec -T db psql --username rp_owner --dbname postgres --no-psqlrc --quiet --set ON_ERROR_STOP=1 <<< "$UNFINISHED"$'\n'"$LEFTOVER" \
        || warn 'The database did not remove what a stopped refresh left'
}
database_runs() {
    local found
    found=$(quick docker ps --quiet --filter label=com.docker.compose.service=db --filter "label=com.docker.compose.project=$PROJECT") || return "$NO_ANSWER"
    [[ -n $found ]]
}
need_database() {
    local code=0
    database_runs || code=$?
    ((code)) || return 0
    ((code != NO_ANSWER)) || give_up failed "$1" 1 "Docker does not answer: the $2 did not start. Correct Docker, then run $2 again."
    give_up failed "$1" 1 "The database of the RP service does not run: the $2 did not start. Run: $(how update)"
}

choose_project() {
    [[ $PROJECT != *' '* && " ${PROJECTS[*]} " == *" $PROJECT "* ]] || usage_error "--project must be one of these: ${PROJECTS[*]}"
    DEPLOY_DIR=${DEPLOY_DIR:-/opt/$PROJECT}
    if [[ $PROJECT != "${PROJECTS[0]}" ]]; then
        SELECT=" --project $PROJECT" SERVICE="the RP service $PROJECT"
        RP_PREFIX=/uat-rp RP_PORT=18763
        RP_ISSUER=https://stgiss.perodua.com.my/uat/uiux/api/oidc RP_HUB_BASE=http://127.0.0.1:8111/uat
        RP_APP_DIR=/opt/perodua-app-uat RP_SOURCE_DATABASE=perodua_uat
        RP_REFRESH_TIME=03:30 RP_FREE_DISK=15g RP_BACKUP_TIME=01:15
    fi
    UNSAVED=$(pairs "${LATER[@]}")
}
folder_project() {
    local name
    name=$(sed -n 's/^PROJECT=//p' "$DEPLOY_DIR/$IDENTITY")
    printf '%s' "${name:-${PROJECTS[0]}}"
}
identity() {
    printf 'DIR=%s\n' "$DEPLOY_DIR"
    [[ $PROJECT == "${PROJECTS[0]}" ]] || printf 'PROJECT=%s\n' "$PROJECT"
}
is_ours() {
    [[ -f $DEPLOY_DIR/$IDENTITY && $(sed -n 's/^DIR=//p' "$DEPLOY_DIR/$IDENTITY") == "$DEPLOY_DIR" && $(folder_project) == "$PROJECT" ]]
}
installed() { is_ours && [[ -f $DEPLOY_DIR/compose.env && -f $DEPLOY_DIR/rp-service.env ]]; }
open_deployment() {
    installed || die "There is no RP service in $DEPLOY_DIR. Run: $(how install)"
    read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"
    read_pairs "$DEPLOY_DIR/release.env" "${RELEASE[@]}"
    check_settings
}

read_pairs() {
    local file=$1 line key number=0
    shift
    [[ -f $file && -r $file ]] || die "Cannot read $file"
    while IFS= read -r line || [[ -n $line ]]; do
        number=$((number + 1))
        line=${line%$'\r'}
        [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
        [[ $line == *=* ]] || die "$file:$number is not a KEY=VALUE line"
        key=${line%%=*}
        [[ " $* " == *" $key "* ]] || die "$file:$number has an unknown key"
        printf -v "$key" '%s' "${line#*=}"
    done < "$file"
}

url_path() {
    local rest=${1#*://}
    [[ $rest != */* ]] || printf '/%s' "${rest#*/}"
}
problem() {
    local value=$2 label='[a-z0-9]([a-z0-9-]*[a-z0-9])?' number='^[1-9][0-9]{0,8}$'
    local host="^($label\\.)+$label\$" prefix='^/[a-z0-9][a-z0-9-]{0,30}$'
    local issuer="^https://($label\\.)+$label(:[0-9]{1,5})?(/[a-z0-9-]+)*$API/oidc\$"
    local base='^http://127\.0\.0\.1:[1-9][0-9]{0,4}(/[a-z0-9-]+)*$'
    local memory='^([1-9][0-9]{0,4})([mg])$' path='^/[A-Za-z0-9._/-]+$'
    local sets='^([a-z][a-z0-9_]{0,39}( [a-z][a-z0-9_]{0,39})*)?$'
    local wom="^(https://($label\\.)+$label(:[1-9][0-9]{0,4})?/api)?\$" range='^([1-9][0-9]{0,17})-([1-9][0-9]{0,17})$'
    local gateway="^(http://$label:[1-9][0-9]{0,4}/perodua/api/v1)?\$" adapter='^(http://[a-z][a-z0-9_-]{0,62}:([1-9][0-9]{0,4}))?$'
    case $1 in
        RP_HOST) [[ $value =~ $host ]] || echo 'a full host name in lower case' ;;
        RP_PREFIX) [[ $value =~ $prefix ]] || echo 'one path segment, such as /rp' ;;
        RP_PORT) [[ $value =~ $number ]] && ((value <= 65535)) || echo 'a port number, 1-65535' ;;
        RP_ISSUER) [[ $value =~ $issuer ]] || echo "the https address of the hub, which ends with $API/oidc" ;;
        RP_HUB_BASE)
            if [[ ! $value =~ $base ]]; then
                echo 'the address of the App on this server, such as http://127.0.0.1:8110/dev'
            elif [[ $(url_path "$value") != "$(url_path "${RP_ISSUER%"$API/oidc"}")" ]]; then
                echo 'an address with the same path as RP_ISSUER, or the keys come from another hub'
            fi ;;
        RP_APP_DIR) [[ $value =~ $path ]] || echo 'the folder of the App deployment' ;;
        RP_SOURCE_DATABASE) [[ $value =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || echo 'the name of a database' ;;
        RP_COMPANY) [[ $value =~ $number ]] || echo 'the number of a company in Odoo' ;;
        RP_*_MEMORY)
            if [[ ! $value =~ $memory ]]; then
                echo 'a memory size, such as 1g or 768m'
            elif [[ ${BASH_REMATCH[2]} == m ]] && ((BASH_REMATCH[1] < 64)); then
                echo 'at least 64m'
            fi ;;
        RP_FREE_DISK) [[ $value =~ $memory ]] || echo 'a size, such as 10g' ;;
        RP_REFRESH_LIMIT) [[ $value =~ $number ]] && ((value >= 5 && value <= 600)) || echo 'a number of whole minutes, 5-600' ;;
        RP_REFRESH_WITHOUT) [[ $value =~ $sets ]] || echo 'the names of page sets with one space between them, such as stock export, or empty' ;;
        RP_WORKER|RP_CHANGES|RP_JOBS|RP_TIMED|RP_WOM_PEOPLE) [[ $value =~ ^(on|off)$ ]] || echo 'on or off' ;;
        RP_WOM_ENDPOINT) [[ $value =~ $wom ]] || echo "the https address of WOM as in the App, such as $WOM, or empty" ;;
        RP_RPPC_MODE) [[ $value =~ ^(off|mock)?$ ]] || echo 'off, mock or empty' ;;
        RP_POWER_RANGE|RP_BATCH_RANGE)
            [[ -z $value ]] || { [[ $value =~ $range ]] && ((BASH_REMATCH[1] <= BASH_REMATCH[2])); } || echo 'two numbers FROM-TO, such as 500000-599999, or empty' ;;
        RP_ADAPTER_URL)
            [[ $value =~ $adapter ]] && ((${BASH_REMATCH[2]:-1} <= 65535)) \
                || echo "the address of the Oracle adapter by the name of its container, such as $ADAPTER" ;;
        RP_GATEWAY_URL) [[ $value =~ $gateway ]] || echo "the address of the Gateway in the network of the App, such as $GATEWAY" ;;
        RP_BACKUP_KEEP) [[ $value =~ $number ]] && ((value <= 365)) || echo 'a number of files, 1-365' ;;
        RP_REFRESH_TIME|RP_BACKUP_TIME) [[ $value =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || echo 'a time such as 02:30' ;;
    esac
}
check_settings() {
    local key reason
    for key in "${SETTINGS[@]}"; do
        reason=$(problem "$key" "${!key}")
        [[ -z $reason ]] || die "$key=${!key} cannot be used: it must be $reason"
    done
}

name_low_limit() {
    [[ ! -f $DEPLOY_DIR/reports/$LEDGER ]] || ((RP_REFRESH_LIMIT >= PROOF_LIMIT)) \
        || warn "RP_REFRESH_LIMIT=$RP_REFRESH_LIMIT is below $PROOF_LIMIT, and a refresh of this service also makes the proof of the forecasts. Above the limit the refresh is stopped, and the proof of that night is lost. Put RP_REFRESH_LIMIT=$PROOF_LIMIT into a file and run $(how update) --config FILE"
}
name_long_refresh() {
    local limit=$((RP_REFRESH_LIMIT * MINUTE))
    [[ $2 =~ ^[0-9]+$ ]] && (($2 * 4 > limit * 3)) || return 0
    warn "$1 used $((($2 + MINUTE - 1) / MINUTE)) of the $RP_REFRESH_LIMIT minutes of RP_REFRESH_LIMIT. A refresh that needs more is stopped, and the pages keep their old data. Put a higher RP_REFRESH_LIMIT (up to 600) into a file and run $(how update) --config FILE"
}
name_low_memory() {
    local size=${RP_DB_MEMORY%[mg]}
    [[ $RP_DB_MEMORY == *g ]] || size=$((size / 1024))
    ((size >= DB_NEEDS)) \
        || warn "RP_DB_MEMORY=$RP_DB_MEMORY is below ${DB_NEEDS}g. A refresh and some pages need more: the kernel then stops the database and the refresh fails. Put RP_DB_MEMORY=${DB_NEEDS}g into a file and run $(how "$COMMAND") --config FILE"
}

read_release() {
    local key
    [[ -d $SOURCE_DIR ]] || die "Run $COMMAND from the scripts folder of the kit: $SCRIPT_DIR has no folder rp-service"
    RELEASE_FILE=${RELEASE_FILE:-$SOURCE_DIR/release.env}
    read_pairs "$RELEASE_FILE" "${RELEASE[@]}"
    [[ $RP_COMMIT =~ ^[0-9a-f]{40}$ ]] || die "RP_COMMIT in $RELEASE_FILE is not a commit"
    for key in RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE; do
        [[ ${!key} =~ $PIN ]] || die "$key in $RELEASE_FILE is not an image with its digest. rp-image.sh on the Mac builds the images and prints the lines of this file"
    done
    [[ -z $RP_ORACLE_QUERIES || $RP_ORACLE_QUERIES =~ $QUERIES ]] || die "RP_ORACLE_QUERIES in $RELEASE_FILE is not a list of queries with their digests"
    (cd -- "$SOURCE_DIR" && sha256sum --quiet --strict --check files.sha256 > /dev/null 2>&1) \
        || die "The files of the application in $SOURCE_DIR do not have the hashes of files.sha256. Get the kit again"
}

app_value() {
    local found
    found=$(sed -nE "s/^[[:space:]]*$1:[[:space:]]*\"?([A-Za-z0-9_.:-]+)\"?[[:space:]]*\$/\\1/p" "$RP_APP_DIR/compose.yml" | sort -u)
    [[ -n $found && $found != *$'\n'* ]] || die "$RP_APP_DIR/compose.yml does not have one value of $1"
    printf '%s' "$found"
}
read_app() {
    local password=$RP_APP_DIR/secrets/db_password id name
    [[ -f $RP_APP_DIR/compose.yml ]] || die "RP_APP_DIR=$RP_APP_DIR is not the folder of an App: it has no compose.yml"
    SOURCE_HOST=$(app_value DB_HOST)
    SOURCE_PORT=$(app_value DB_PORT)
    SOURCE_USER=$(app_value DB_USER)
    name=$(app_value DB_NAME)
    [[ $name == "$RP_SOURCE_DATABASE" ]] || die "RP_SOURCE_DATABASE=$RP_SOURCE_DATABASE is not the database of the App in $RP_APP_DIR: that App uses $name"
    [[ -f $password && ! -L $password && -s $password ]] || die "$password is not the password file of the App"
    (($(stat -c '0%a' -- "$password") & 4)) \
        || die "The user $IMAGE_UID of the refresh container cannot read $password: the file of the App must have mode 0444 in a folder with mode 0700"
    id=$(app_containers web)
    [[ -n $id && $id != *$'\n'* ]] || die "The App in $RP_APP_DIR does not run one web container"
    RP_WEB_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$id")
    [[ $RP_WEB_IMAGE =~ $PIN ]] || die "The web container of the App runs $RP_WEB_IMAGE, which has no digest"
}

check_memory() {
    local name found free need=0 reason='' who names=() sizes=() off=()
    for name in "${BACKGROUND[@]}"; do
        on "$name" || continue
        found=$(containers "$name") || die 'Docker does not answer. Nothing was changed'
        [[ -z $found ]] || continue
        names+=("$name") sizes+=("$(memory_of "$name")") off+=("RP_${name^^}=off")
        found=${sizes[-1]} found=${!found}
        if [[ $found == *m ]]; then need=$((need + ${found%m})); else need=$((need + ${found%g} * 1024)); fi
    done
    ((need)) || return 0
    who="the containers ${names[*]} need"
    [[ ${names[*]} != worker ]] || who='the worker needs'
    free=$(free -k | awk '/^Mem:/ { print $7 }') || free=''
    if [[ ! $free =~ ^[0-9]+$ ]]; then
        reason='Cannot read the free memory of the server'
    elif ((free / 1024 < need)); then
        reason="The server has $((free / 1024)) MB of free memory, and $who $need MB more (${sizes[*]})"
    fi
    [[ -z $reason ]] || die "$reason. Nothing was changed. Free some memory, or use ${off[*]}"
}
volume_folder() { quick docker volume inspect --format '{{.Mountpoint}}' "${PROJECT}_$1" 2> /dev/null; }
has_key() {
    local folder
    folder=$(volume_folder "$1") || return 1
    [[ -n $folder && -s $folder/key ]]
}
gateway_key() { has_key gateway; }
wom_key() { has_key wom; }
make_key() { printf 'sudo bash rp-cut.sh key --domain forecast --project %s' "$PROJECT"; }
app_containers() {
    docker ps --quiet --filter "label=com.docker.compose.project.working_dir=$RP_APP_DIR" --filter label=com.docker.compose.oneoff=False \
        --filter "label=com.docker.compose.service=$1"
}
find_app_network() {
    local id project name alias found='' host=${RP_GATEWAY_URL#http://}
    host=${host%%:*}
    id=$(app_containers odoo)
    [[ -n $id && $id != *$'\n'* ]] || die "The App in $RP_APP_DIR does not run one odoo container. Nothing was changed"
    project=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$id")
    while read -r name alias; do
        [[ $alias == "$host" && $name != "$found" ]] || continue
        [[ $(docker network inspect --format '{{index .Labels "com.docker.compose.project"}}' "$name") == "$project" ]] || continue
        found=$name
    done < <(docker inspect --format '{{range $name, $net := .NetworkSettings.Networks}}{{range $net.Aliases}}{{$name}} {{.}}{{"\n"}}{{end}}{{end}}' "$id")
    [[ -n $found ]] || die "RP_GATEWAY_URL=$RP_GATEWAY_URL is not the App in $RP_APP_DIR: that App does not have the name $host in its own network. Use $GATEWAY. Nothing was changed"
    APP_NETWORK=$found
}
switch_of() { if [[ $1 == adapter ]]; then echo 'RP_ADAPTER_URL is set'; else echo "RP_${1^^} is on"; fi; }
off_of() { if [[ $1 == adapter ]]; then echo 'an empty RP_ADAPTER_URL'; else echo "RP_${1^^}=off"; fi; }
module_of() {
    case $1 in
        worker) echo rp.forecast.worker ;;
        changes) echo rp.interfaces.change_worker ;;
        jobs) echo rp.interfaces.runner ;;
        timed) echo rp.interfaces.timed_worker ;;
        wom_people) echo rp.interfaces.wom_people ;;
        adapter) echo rp.interfaces.oracle.door ;;
    esac
}
wanted() {
    local name
    for name in "${BACKGROUND[@]}"; do ! on "$name" || printf '%s\n' "$name"; done
    ! adapter_on || echo adapter
}
release_has() {
    if [[ $1 == adapter ]]; then grep -qF 'RP_ADAPTER_URL: ' "$SOURCE_DIR/beside.yml"; else grep -qx "  $1:" "$SOURCE_DIR/beside.yml"; fi
}
effect_of() {
    case $1 in
        worker) echo 'RP then calculates no run and sends no forecast to the App' ;;
        changes) echo 'The pages of RP then show the changes of the App after the next refresh' ;;
        jobs) echo 'RP then starts no interface job' ;;
        timed) echo 'RP then starts no timed job' ;;
        wom_people) echo 'WOM then gets no change of a user from RP' ;;
    esac
}
check_worker() {
    local name found lines=()
    if ! worker_on; then
        for name in "${BACKGROUND[@]:1}"; do ! on "$name" || lines+=("RP_${name^^}=off"); done
        ! adapter_on || lines+=(RP_ADAPTER_URL=)
        ((${#lines[@]} == 0)) || die "RP_WORKER is off, and these settings need the worker. Use RP_WORKER=on, or put these lines too into the file of --config: ${lines[*]}. Nothing was changed"
    fi
    for name in "${BACKGROUND[@]}"; do
        ! on "$name" || continue
        found=$(containers "$name") || die 'Docker does not answer. Nothing was changed'
        [[ -z $found ]] || warn "RP_${name^^}=off: this update stops the $name. $(effect_of "$name")"
    done
    worker_on || return 0
    for name in $(wanted); do
        release_has "$name" || die "The release ${RP_COMMIT:0:12} has no $name, and $(switch_of "$name"). Use a later release, or $(off_of "$name"). Nothing was changed"
    done
    [[ -n $RP_GATEWAY_URL ]] \
        || die "RP_WORKER is on, and RP_GATEWAY_URL is empty. Put RP_GATEWAY_URL=$GATEWAY into the file of --config. Nothing was changed"
    gateway_key \
        || die "RP_WORKER is on, and the key of the Gateway is missing. $(installed || printf 'First run %s with RP_WORKER=off. ' "$(how install)")Run: $(make_key). Nothing was changed"
    check_wom
    find_app_network
    check_memory
}
check_wom() {
    if [[ -z $RP_WOM_ENDPOINT ]]; then
        ! on wom_people || die "RP_WOM_PEOPLE is on, and RP_WOM_ENDPOINT is empty. Put RP_WOM_ENDPOINT=$WOM into the file of --config. Nothing was changed"
        return 0
    fi
    if ! on jobs && ! on timed && ! on wom_people; then return 0; fi
    wom_key || die "RP_WOM_ENDPOINT is set, and the key of WOM is missing. First save the address with these services off, then run: $(how wom-key). Nothing was changed"
}
check_worker_image() {
    local name
    for name in $(wanted); do
        docker run --rm --pull never --network none --entrypoint python "$RP_REFRESH_IMAGE" -m "$(module_of "$name")" --help > /dev/null 2> "$TEMP_DIR/worker.log" < /dev/null \
            || die "The image $RP_REFRESH_IMAGE has no $name, and $(switch_of "$name"): $(tail -n 1 "$TEMP_DIR/worker.log"). Use a later release, or $(off_of "$name"). The running service did not change"
    done
}
adapter_place() {
    local host=${RP_ADAPTER_URL#http://} found place target file=''
    host=${host%%:*}
    found=$(quick docker inspect --type container --format '{{.State.Status}}{{range $name, $net := .NetworkSettings.Networks}} {{$name}}{{end}}' "$host" 2> /dev/null) || found=''
    if [[ ${found%% *} != running ]]; then
        printf 'RP_ADAPTER_URL=%s names no running container of this server' "$RP_ADAPTER_URL"
        return 1
    elif [[ "$found " != *" $APP_NETWORK "* ]]; then
        printf 'The container %s of RP_ADAPTER_URL is not in the network %s of the App in %s: it is the adapter of another App' "$host" "$APP_NETWORK" "$RP_APP_DIR"
        return 1
    fi
    found=$(quick docker inspect --type container --format '{{range .Config.Env}}{{println .}}{{end}}' "$host" | sed -n "s/^$ADAPTER_KEY=//p") || found=''
    if [[ $found != /* ]]; then
        printf 'The adapter %s has no own key for RP: its setting %s is empty. Give the adapter this key first (deploy note B-OXT4)' "$host" "$ADAPTER_KEY"
        return 1
    fi
    while IFS='|' read -r target place; do
        case $found in
            "$target") file=$place ;;
            "$target"/*) file=${file:-$place/${found#"$target"/}} ;;
        esac
    done < <(quick docker inspect --type container --format '{{range .Mounts}}{{.Destination}}|{{.Source}}{{"\n"}}{{end}}' "$host")
    if [[ ! -f $file || -L $file || ! -s $file ]]; then
        printf 'The adapter %s reads the key of RP at %s, and this path is no file of this server' "$host" "$found"
        return 1
    fi
    printf '%s' "$file"
}
adapter_key_name() {
    local folder name
    folder=$(volume_folder adapter) && [[ -n $folder ]] || return 1
    for name in key "$HELD_KEY"; do
        [[ -s $folder/$name ]] || continue
        printf '%s' "$name"
        return 0
    done
    return 1
}
had_adapter() { grep -qsxF -- "RP_ADAPTER_URL=$RP_ADAPTER_URL" "$DEPLOY_DIR/rp-service.env" && adapter_key_name > /dev/null; }
check_adapter() {
    local found
    if ! adapter_on; then
        ! adapter_key_name > /dev/null || warn 'RP_ADAPTER_URL is empty: this update takes the key of the Oracle adapter out of RP. RP then reads nothing from Oracle'
        return 0
    fi
    [[ -n $RP_ORACLE_QUERIES ]] \
        || die "RP_ADAPTER_URL is set, and $RELEASE_FILE has no RP_ORACLE_QUERIES: nobody approved a query for this release. rp-image.sh on the Mac writes this line. Nothing was changed"
    if found=$(adapter_place); then
        ADAPTER_FILE=$found
    elif had_adapter; then
        warn "$found. This update keeps the saved key, and status shows when the adapter takes it"
    else
        die "$found. Nothing was changed"
    fi
}
adapter_proof() {
    quick docker run --rm --init -i --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
        --network "$APP_NETWORK" --volume "${PROJECT}_adapter:$KEY_FOLDER:ro" --entrypoint python "$RP_REFRESH_IMAGE" \
        - adapter-proof "$RP_ADAPTER_URL" "$KEY_FOLDER/$1" "$RP_ORACLE_QUERIES" "${@:2}" < "$CHECKS"
}
new_key_good() { adapter_proof .key.new; }
new_key() {
    local volume=$1 name=${PROJECT}_$1 folder
    quick docker volume create --label "com.docker.compose.project=$PROJECT" --label "com.docker.compose.volume=$volume" "$name" > /dev/null < /dev/null \
        || die "The volume $name was not made. The key was not saved."
    folder=$(volume_folder "$volume") || folder=''
    [[ -d $folder ]] || die "The folder of the volume $name is not on this server. The key was not saved."
    LENT=$folder/.key.new
    if rm -f -- "$LENT" && python3 "$CHECKS" "$volume-key" > "$LENT" && chown "$IMAGE_UID:$IMAGE_UID" -- "$LENT" && chmod 0400 -- "$LENT" \
        && "${2:-true}"; then
        return 0
    fi
    rm -f -- "$LENT"
    LENT=''
    return 1
}
use_new_key() {
    local folder=${LENT%/*}
    mv -f -- "$LENT" "$folder/key" || return 1
    LENT=''
    rm -f -- "$folder/$HELD_KEY"
}
save_key() { new_key "$@" && use_new_key; }
same_adapter_key() {
    local folder name
    folder=$(volume_folder adapter) && name=$(adapter_key_name) || return 1
    python3 "$CHECKS" adapter-key < "$ADAPTER_FILE" 2> /dev/null | cmp -s -- - "$folder/$name"
}
prove_adapter() {
    local name text
    PROOF=''
    name=$(adapter_key_name) || return 0
    PROOF=0
    adapter_proof "$name" 2> "$TEMP_DIR/adapter.log" || PROOF=$?
    ((PROOF)) || return 0
    text=$(tail -n 1 "$TEMP_DIR/adapter.log")
    text=${text#ERROR: }
    warn "RP cannot use the Oracle adapter now, and reads nothing from Oracle until it can: ${text%.}. status shows the reason"
}
move_adapter_key() {
    local name folder
    name=$(adapter_key_name) && folder=$(volume_folder adapter) || return 0
    case $1/$name in
        "$UNAPPROVED/key") mv -f -- "$folder/key" "$folder/$HELD_KEY" ;;
        "0/$HELD_KEY") mv -f -- "$folder/$HELD_KEY" "$folder/key" ;;
    esac
}
place_adapter_key() {
    local folder=${LENT%/*} name
    if [[ -z $LENT ]]; then
        move_adapter_key "$PROOF"
        return
    fi
    if name=$(adapter_key_name) && [[ ! -e $folder/$OLD_KEY ]]; then ln -- "$folder/$name" "$folder/$OLD_KEY" || return 1; fi
    use_new_key || return 1
    printf 'The key of the Oracle adapter is saved. Only the user %s of the containers can read it.\n' "$IMAGE_UID"
}
take_adapter_back() {
    local folder
    if [[ $RP_ADAPTER_URL != "$1" ]]; then
        if [[ -n $LENT ]]; then
            rm -f -- "$LENT"
            LENT=''
        elif folder=$(volume_folder adapter) && [[ -s $folder/$OLD_KEY ]]; then
            mv -f -- "$folder/$OLD_KEY" "$folder/key" || return 1
        fi
    fi
    ! adapter_on || [[ -n $LENT ]] || prove_adapter
}
give_adapter_key() {
    adapter_on || return 0
    if [[ -n $ADAPTER_FILE ]] && ! { had_adapter && same_adapter_key; }; then
        ! new_key adapter new_key_good < "$ADAPTER_FILE" || return 0
        had_adapter || die 'The key of the Oracle adapter was not saved (above), and the running service did not change.'
        warn "The adapter has a new key, and it does not take RP with it (above). The saved key stays, and status shows if the adapter takes that one. Correct the adapter, then run: $(how adapter-key)"
    fi
    prove_adapter
}
drop_adapter_key() {
    local folder
    folder=$(volume_folder adapter) && [[ -n $folder ]] || return 0
    rm -f -- "$folder/$OLD_KEY"
    ! adapter_on && adapter_key_name > /dev/null || return 0
    rm -f -- "$folder/key" "$folder/$HELD_KEY"
    printf 'The key of the Oracle adapter is not in RP any more.\n'
}
owned_by_rp() {
    local side
    SILENT=()
    for side; do
        if owners_in "$side" > "$TEMP_DIR/owners" 2>> "$TEMP_DIR/silent.log"; then
            awk '$2 != "odoo" { print $1 ($2 == "rp" ? "" : "+") }' "$TEMP_DIR/owners"
        else
            SILENT+=("$side")
            printf 'forecast?\ndemand?\n'
        fi
    done > "$TEMP_DIR/owned"
}
check_sets() {
    local code=0 sides
    owned_by_rp "$@"
    sides=${SILENT[*]}
    sides=${sides/ / and }
    if [[ $COMMAND == refresh ]] && ((${#SILENT[@]})); then
        cat "$TEMP_DIR/silent.log" >&2
        SETS="RP_REFRESH_WITHOUT=$RP_REFRESH_WITHOUT cannot be used now: there is no answer from $sides who owns each domain, and a domain of RP can need these page sets. Correct the cause (above) and run refresh again, or load all page sets: $(how 'refresh --all')."
        return 1
    fi
    SETS=$(quick docker run --rm --init -i --pull never --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
        --entrypoint python "$RP_REFRESH_IMAGE" - left-out "$RP_REFRESH_WITHOUT" "$(sort -u "$TEMP_DIR/owned" | tr '\n' ' ')" \
        < "$CHECKS" 2> "$TEMP_DIR/sets.log") || code=$?
    ((code)) || return 0
    SETS=$(tail -n 1 "$TEMP_DIR/sets.log")
    case $SETS in
        'ERROR: '*) SETS="RP_REFRESH_WITHOUT=$RP_REFRESH_WITHOUT cannot be used. ${SETS#ERROR: }" ;;
        *) SETS="RP_REFRESH_WITHOUT is set, and the image $RP_REFRESH_IMAGE does not say its page sets (${SETS:-no answer})." ;;
    esac
    return 1
}
check_new_sets() {
    local sides=()
    [[ -n $RP_REFRESH_WITHOUT ]] || return 0
    ! installed || sides=(RP)
    check_sets "${sides[@]}" || die "$SETS $1"
}
left_out() { python3 "$CHECKS" left-out-text "$DEPLOY_DIR/reports" "$RP_REFRESH_WITHOUT" || true; }
show_left_out() {
    local text
    text=$(left_out)
    [[ -z $text ]] || printf 'Left out: %s\n' "$text"
}
have_image() { docker image inspect "$1" > /dev/null 2>&1; }
pull_image() {
    ! have_image "$1" || return 0
    ((NO_PULL == 0)) || die "The image $1 is not on this server, and KIT_NO_PULL=1 does not pull it"
    printf 'Pulling %s\n' "${1%@*}"
    timeout -k 30 "$PULL_SECONDS" docker pull --quiet --platform "$PLATFORM" "$1" > "$TEMP_DIR/pull.log" 2>&1 < /dev/null \
        || die "The pull of $1 failed: $(tail -n 1 "$TEMP_DIR/pull.log"). When the registry wants a login, root on this server needs the pull account of the rolls"
}
disk_problem() {
    local root free need=${RP_FREE_DISK%[mg]}
    [[ $RP_FREE_DISK == *m ]] || need=$((need * 1024))
    root=$(quick docker info --format '{{.DockerRootDir}}') || root=''
    free=$(df -Pk -- "${root:-/}" "$@" | awk 'NR > 1 && $4 !~ /^[0-9]+$/ { bad = 1 } NR > 1 && (least == "" || $4 < least) { least = $4 } END { print bad ? "" : least }') || free=''
    if [[ ! $free =~ ^[0-9]+$ ]]; then
        printf 'Cannot read the free space of the disk'
    elif ((free / 1024 < need)); then
        printf 'The disk has %s MB free, and RP_FREE_DISK needs %s MB' "$((free / 1024))" "$need"
    fi
}
check_disk_for_pulls() {
    local image reason
    ((NO_PULL == 0)) || return 0
    for image in "$RP_DB_IMAGE" "$RP_SERVICE_IMAGE" "$RP_REFRESH_IMAGE" "$RP_WEB_IMAGE"; do
        have_image "$image" && continue
        reason=$(disk_problem)
        [[ -z $reason ]] || die "$reason. No image was pulled and nothing was changed. Free some space, or change RP_FREE_DISK"
        return 0
    done
}
list_images() {
    local file=$DEPLOY_DIR/images
    { [[ ! -f $file ]] || cat -- "$file"; printf '%s\n' "$RP_SERVICE_IMAGE" "$RP_REFRESH_IMAGE" "$RP_DB_IMAGE"; } | sort -u > "$file.new"
    mv -f -- "$file.new" "$file"
}
check_revision() {
    [[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$1") == "$RP_COMMIT" ]] \
        || die "The image $1 is not from the commit $RP_COMMIT of $RELEASE_FILE"
}

check_place() {
    local others
    others=$(project_items ps --all --format '{{.Label "com.docker.compose.project.working_dir"}}' | sort -u | grep -vxF -e "$DEPLOY_DIR" -e '' || true)
    [[ -z $others ]] || die "The Compose project $PROJECT runs from $others"
    [[ -z $(ss -ltnH "sport = :$RP_PORT") || -n $(project_items ps --quiet) ]] \
        || die "Another program uses the port $RP_PORT on this server"
}

saved_list() { [[ ! -f $DEPLOY_DIR/subjects ]] || sed -n "s/^$1=//p" "$DEPLOY_DIR/subjects"; }
own_list() { [[ $(saved_list RP_HUB_ISSUER) != "$RP_ISSUER" ]] || saved_list RP_HUB_SUBJECTS; }
users() {
    local list
    list=$(own_list)
    printf '%s\n' "${list:-$NOBODY}"
}
user_count() { own_list | tr ',' '\n' | grep -c . || true; }
with_list() { sed "s/^RP_HUB_SUBJECTS=.*/RP_HUB_SUBJECTS=$2/" "$1"; }
name_other_list() {
    local hub
    hub=$(saved_list RP_HUB_ISSUER)
    [[ -z $hub || $hub == "$RP_ISSUER" ]] \
        || warn "The saved list of users is for the hub $hub. It is not used for $RP_ISSUER, where a number is a different person: nobody can sign in until allow loads a new list"
}
pairs() {
    local key
    for key; do printf '%s=%s\n' "$key" "${!key}"; done
}
compose_values() {
    pairs RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE RP_WEB_IMAGE RP_PREFIX RP_SOURCE_DATABASE \
        RP_DB_MEMORY RP_API_MEMORY RP_WEB_MEMORY RP_MIGRATE_MEMORY RP_REFRESH_MEMORY
    printf '%s\n' "RP_WEB_ORIGIN=https://$RP_HOST" "RP_WEB_PORT=$RP_PORT" "RP_HUB_ISSUER=$RP_ISSUER" RP_HUB_CLIENT=rp \
        "RP_HUB_SUBJECTS=$(users)" "RP_HUB_KEYS_DIR=$DEPLOY_DIR/keys" "RP_SOURCE_HOST=$SOURCE_HOST" "RP_SOURCE_PORT=$SOURCE_PORT" \
        "RP_SOURCE_USER=$SOURCE_USER" "RP_SOURCE_PASSWORD_FILE=$RP_APP_DIR/secrets/db_password"
    ! worker_on || printf '%s\n' "RP_WORKER_MEMORY=$RP_WORKER_MEMORY" "RP_GATEWAY_URL=$RP_GATEWAY_URL" "RP_APP_NETWORK=$APP_NETWORK"
    ! adapter_on || pairs RP_ADAPTER_URL
    background_values
}
background_values() {
    ! on changes || pairs RP_CHANGES_MEMORY
    ! on jobs || pairs RP_JOBS RP_JOBS_MEMORY
    ! on timed || pairs RP_TIMED_MEMORY
    ! on wom_people || pairs RP_PEOPLE_MEMORY
    [[ -z $RP_WOM_ENDPOINT ]] || pairs RP_WOM_ENDPOINT
    [[ -z $RP_RPPC_MODE ]] || pairs RP_RPPC_MODE
}
saved_settings() { pairs "${SETTINGS[@]}" | grep -vxF -- "$UNSAVED"; }
new_stage() {
    STAGE=$DEPLOY_DIR/.stage
    rm -rf -- "${DEPLOY_DIR:?}/.stage"
    install -d -m 0700 -- "$STAGE"
}
stage() {
    local file
    new_stage
    for file in "${APP_FILES[@]}" service.yml launch.py checks.py; do
        install -m 0444 -- "$SOURCE_DIR/$file" "$STAGE/$file"
    done
    install -m 0444 -- "$RELEASE_FILE" "$STAGE/release.env"
    install -m 0755 -- "$SCRIPT_PATH" "$STAGE/rp-service.sh"
    saved_settings > "$STAGE/rp-service.env"
    compose_values > "$STAGE/compose.env"
    compose_in "$STAGE" --profile refresh config --quiet || die 'Docker Compose refuses the files of this release. The running service did not change.'
}
publish() {
    local file
    for file in "${GENERATION[@]}"; do mv -f -- "$STAGE/$file" "$DEPLOY_DIR/$file"; done
}

answer() {
    curl --silent --output /dev/null --write-out '%{http_code}' --max-time 5 --noproxy '*' --header "Host: $RP_HOST" \
        "http://127.0.0.1:$RP_PORT$RP_PREFIX$API/session/me" 2> /dev/null || true
}
wait_for_answer() {
    local end=$((SECONDS + WAIT_SECONDS))
    until [[ $(answer) == 401 ]]; do
        ((SECONDS < end)) || return 1
        sleep 2
    done
}
steady() {
    local end=$((SECONDS + WAIT_SECONDS))
    until worker_steady; do
        ((SECONDS < end)) || return 1
        sleep 2
    done
}
start() {
    local LIMIT=(timeout -k 30 "$UP_SECONDS")
    stop_worker --all || return 1
    place_adapter_key || return 1
    compose up --detach --no-build --force-recreate --remove-orphans < /dev/null || return 1
    wait_for_answer || return 1
    ! worker_on || steady
}
save_good() {
    local file good=$DEPLOY_DIR/$LAST_GOOD
    rm -rf -- "${good:?}.new"
    install -d -m 0700 -- "$good.new"
    for file in "${GENERATION[@]}"; do cp -p -- "$DEPLOY_DIR/$file" "$good.new/$file"; done
    rm -rf -- "${good:?}"
    mv -- "$good.new" "$good"
}
switch_back() {
    local file good=$DEPLOY_DIR/$LAST_GOOD changed=0 failed=$RP_ADAPTER_URL
    compose logs --no-color --tail 40 >&2 < /dev/null || true
    [[ -d $good ]] || die 'The RP service does not start (log above). Correct the cause, then run update.'
    for file in "${GENERATION[@]}"; do cmp -s -- "$good/$file" "$DEPLOY_DIR/$file" || changed=1; done
    ((changed)) || die 'The RP service does not start (log above). Correct the cause, then run update.'
    new_stage
    for file in "${GENERATION[@]}"; do cp -p -- "$good/$file" "$STAGE/$file"; done
    publish
    printf '%s\n' "$UNSAVED" > "$TEMP_DIR/defaults.env"
    read_pairs "$TEMP_DIR/defaults.env" "${SETTINGS[@]}"
    read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"
    RP_ORACLE_QUERIES=''
    read_pairs "$DEPLOY_DIR/release.env" "${RELEASE[@]}"
    read_keys
    take_adapter_back "$failed" || warn "The earlier key of the Oracle adapter did not come back. Run: $(how adapter-key)"
    start || die 'The new release does not start, and the last good one does not start again (logs above). See docs/rp-service.md, Way back.'
    drop_adapter_key
    install_units
    die 'The new release does not start (log above). The last good release runs again.'
}

again_time() { printf '%02d:%s' "$(((10#${1%:*} + TIMER_AGAIN) % 24))" "${1#*:}"; }
night_timer() {
    printf '%s\n' '[Unit]' "Description=$1" '' '[Timer]' \
        "OnCalendar=*-*-* $2:00 Asia/Kuala_Lumpur" "OnCalendar=*-*-* $(again_time "$2"):00 Asia/Kuala_Lumpur" \
        Persistent=true AccuracySec=1min '' '[Install]' WantedBy=timers.target
}
unit_text() {
    local run="ExecStart=/bin/bash $DEPLOY_DIR/rp-service.sh" options="$SELECT --dir $DEPLOY_DIR"
    case ${1#"$PROJECT-"} in
        refresh.service)
            printf '%s\n' '[Unit]' "Description=Load the data of $SERVICE from the App" 'Wants=network-online.target' \
                'After=network-online.target docker.service' '' '[Service]' Type=oneshot "$run refresh --timer$options" \
                SuccessExitStatus=3 ;;
        refresh.timer) night_timer "Load the data of $SERVICE each night" "$RP_REFRESH_TIME" ;;
        keys.service)
            printf '%s\n' '[Unit]' "Description=Read the public keys of the sign-in hub for $SERVICE" \
                'After=docker.service' '' '[Service]' Type=oneshot "$run keys$options" ;;
        keys.timer)
            printf '%s\n' '[Unit]' 'Description=Read the public keys of the sign-in hub each 5 minutes' '' '[Timer]' \
                'OnCalendar=*:0/5' AccuracySec=10s '' '[Install]' WantedBy=timers.target ;;
        backup.service)
            printf '%s\n' '[Unit]' "Description=Back up the data of $SERVICE" 'After=docker.service' '' '[Service]' Type=oneshot \
                "$run backup --timer$options" SuccessExitStatus=3 ;;
        backup.timer) night_timer "Back up the data of $SERVICE each night" "$RP_BACKUP_TIME" ;;
        alarms.service)
            printf '%s\n' '[Unit]' "Description=Read the alarms of the worker of $SERVICE" 'After=docker.service' '' '[Service]' \
                Type=oneshot "$run alarms$options" SuccessExitStatus=3 ;;
        alarms.timer)
            printf '%s\n' '[Unit]' "Description=Read the alarms of the worker of $SERVICE each 5 minutes" '' '[Timer]' \
                'OnCalendar=*:2/5' AccuracySec=10s '' '[Install]' WantedBy=timers.target ;;
    esac
}
refresh_off() { [[ -e $DEPLOY_DIR/$CHOICE ]]; }
backup_on() { [[ -e $DEPLOY_DIR/$BACKUP_CHOICE ]]; }
alarms_on() { [[ -e $DEPLOY_DIR/$ALARMS_CHOICE ]]; }
choose_units() {
    UNITS=("$PROJECT-refresh.service" "$PROJECT-refresh.timer" "$PROJECT-keys.service" "$PROJECT-keys.timer")
    TIMERS=("$PROJECT-refresh.timer" "$PROJECT-keys.timer")
    if backup_on; then
        UNITS+=("$PROJECT-backup.service" "$PROJECT-backup.timer")
        TIMERS+=("$PROJECT-backup.timer")
    fi
    if alarms_on; then
        UNITS+=("$PROJECT-alarms.service" "$PROJECT-alarms.timer")
        TIMERS+=("$PROJECT-alarms.timer")
    fi
}
write_units() {
    local unit
    install -d -m 0755 -- "$UNIT_DIR"
    for unit; do
        unit_text "$unit" > "$TEMP_DIR/$unit"
        install -m 0644 -- "$TEMP_DIR/$unit" "$UNIT_DIR/$unit"
    done
}
install_units() {
    local timers=("${TIMERS[@]}")
    ! refresh_off || timers=("${TIMERS[@]:1}")
    write_units "${UNITS[@]}"
    if has_systemd; then
        systemctl daemon-reload
        systemctl enable --quiet "${timers[@]}"
        systemctl restart "${timers[@]}"
    else
        warn "systemd does not run here: the timers are in $UNIT_DIR and do not start"
    fi
    ! refresh_off || printf 'The timer %s stays off by choice. To start it: %s\n' "${TIMERS[0]}" "$(how 'timer on')"
}
stop_timers() { ! has_systemd || systemctl disable --now --quiet "${TIMERS[@]}" 2> /dev/null || true; }

fetch_keys() (
    host=${RP_ISSUER#https://}
    exec 8> "$(lock_file "$PROJECT-keys")"
    if ! flock -w 60 8; then
        printf 'ERROR: Another command reads the public keys for more than 60 seconds\n' >&2
        return 1
    fi
    if ! curl --silent --show-error --fail --max-time 20 --max-filesize 65536 --noproxy '*' --header "Host: ${host%%/*}" \
        --output "$TEMP_DIR/jwks.json" "$RP_HUB_BASE$API/oidc/jwks" 2> "$TEMP_DIR/curl.log"; then
        printf 'ERROR: The App at %s does not give its public keys: %s\n' "$RP_HUB_BASE" "$(tail -n 1 "$TEMP_DIR/curl.log")" >&2
        return 1
    fi
    count=$(python3 "$CHECKS" keys "$TEMP_DIR/jwks.json") || return 1
    if ((DRY_RUN)); then
        printf 'DRY-RUN: the hub gives %s public keys. The key file did not change.\n' "$count"
        return 0
    fi
    install -m 0644 -- "$TEMP_DIR/jwks.json" "$DEPLOY_DIR/keys/.jwks.new" || return 1
    mv -f -- "$DEPLOY_DIR/keys/.jwks.new" "$DEPLOY_DIR/keys/jwks.json" || return 1
    printf 'Public keys of the hub: %s\n' "$count"
)
read_keys() { fetch_keys || warn "Nobody can sign in until the timer $PROJECT-keys.timer or the command keys reads the keys"; }

route_line() { printf '%s   %s/   %s   http,rp' "$RP_HOST" "$RP_PREFIX" "$RP_PORT"; }
route_listed() { grep -qsE "^[[:space:]]*${RP_HOST//./\\.}[[:space:]]+$RP_PREFIX/[[:space:]]+$RP_PORT([[:space:]]|\$)" "$ROUTES_FILE"; }

plan() {
    local image
    printf 'DRY-RUN: %s would:\n' "$COMMAND"
    printf '  use the folder %s and the Compose project %s\n' "$DEPLOY_DIR" "$PROJECT"
    for image in "$RP_DB_IMAGE" "$RP_SERVICE_IMAGE" "$RP_REFRESH_IMAGE" "$RP_WEB_IMAGE"; do
        printf '  %s %s\n' "$(if have_image "$image"; then echo use; else echo pull; fi)" "$image"
    done
    printf '  start db, migrate, api and web, with one port: 127.0.0.1:%s\n' "$RP_PORT"
    ! worker_on || printf '  start the worker with %s of memory, in the network %s of the App, for %s\n' "$RP_WORKER_MEMORY" "$APP_NETWORK" "$RP_GATEWAY_URL"
    ! on changes || printf '  start changes, the reader of the changes of the App, with %s of memory\n' "$RP_CHANGES_MEMORY"
    ! on jobs || printf '  start jobs, the interface jobs of RP, with %s of memory\n' "$RP_JOBS_MEMORY"
    ! on timed || printf '  start timed, the timed jobs of RP, with %s of memory\n' "$RP_TIMED_MEMORY"
    ! on wom_people || printf '  start wom_people, the users of RP for WOM, with %s of memory\n' "$RP_PEOPLE_MEMORY"
    [[ -z $RP_WOM_ENDPOINT ]] || printf '  use WOM at %s\n' "$RP_WOM_ENDPOINT"
    [[ -z $ADAPTER_FILE ]] || printf '  take the key of RP from %s, prove it at %s, and save it in the volume %s_adapter\n' "$ADAPTER_FILE" "$RP_ADAPTER_URL" "$PROJECT"
    printf '  write and start the timers %s in %s (refresh at %s KL, and at %s KL when it is still missing)\n' "${TIMERS[*]}" "$UNIT_DIR" \
        "$RP_REFRESH_TIME" "$(again_time "$RP_REFRESH_TIME")"
    ! refresh_off || printf '  keep the timer %s off, by choice\n' "${TIMERS[0]}"
    ! backup_on || printf '  back up at %s KL, and at %s KL when the backup is still missing\n' "$RP_BACKUP_TIME" "$(again_time "$RP_BACKUP_TIME")"
    ! alarms_on || printf '  read the alarms of the worker each 5 minutes\n'
    [[ -z $RP_REFRESH_WITHOUT ]] || printf '  leave out of each refresh: %s\n' "${SETS:-$RP_REFRESH_WITHOUT (these names are checked after the pull)}"
    printf 'Nothing was changed.\n'
}

cmd_deploy() {
    local image old
    lock
    no_roll
    if old=$(old_neighbour); then die "$old Nothing was changed."; fi
    if [[ $COMMAND == update ]]; then
        installed || die "There is no RP service in $DEPLOY_DIR. Run: $(how install)"
    elif installed; then
        die "There is an RP service in $DEPLOY_DIR. Run: $(how update)"
    elif ! is_ours && [[ -e $DEPLOY_DIR ]] && [[ ! -d $DEPLOY_DIR || -n $(ls -A -- "$DEPLOY_DIR") ]]; then
        die "$DEPLOY_DIR is not empty and not a folder of this script"
    fi
    if is_ours && [[ -f $DEPLOY_DIR/rp-service.env ]]; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    [[ -z $CONFIG ]] || read_pairs "$CONFIG" "${SETTINGS[@]}"
    check_settings
    read_release
    read_app
    check_place
    check_worker
    check_adapter
    check_disk_for_pulls
    name_low_memory
    name_low_limit
    name_other_list
    if ((DRY_RUN)); then
        ! have_image "$RP_REFRESH_IMAGE" || check_new_sets 'Nothing was changed'
        plan
        return 0
    fi
    install -d -m 0700 -- "$DEPLOY_DIR"
    is_ours || identity > "$DEPLOY_DIR/$IDENTITY"
    install -d -m 0755 -- "$DEPLOY_DIR/keys"
    install -d -m 0700 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$DEPLOY_DIR/archives" "$DEPLOY_DIR/reports"
    list_images
    for image in "$RP_DB_IMAGE" "$RP_SERVICE_IMAGE" "$RP_REFRESH_IMAGE" "$RP_WEB_IMAGE"; do pull_image "$image"; done
    check_revision "$RP_SERVICE_IMAGE"
    check_revision "$RP_REFRESH_IMAGE"
    check_worker_image
    check_new_sets 'The running service did not change'
    give_adapter_key
    stage
    publish
    read_keys
    start || switch_back
    save_good
    drop_adapter_key
    install_units
    printf 'The RP service of commit %s runs on http://127.0.0.1:%s%s/ (this server only).\n' "${RP_COMMIT:0:12}" "$RP_PORT" "$RP_PREFIX"
    [[ -f $DEPLOY_DIR/last-refresh ]] || printf 'Next: %s (the pages have no data yet)\n' "$(how refresh)"
    (($(user_count))) || printf 'Next: %s (nobody can sign in yet)\n' "$(how 'allow FILE')"
    route_listed || printf 'Next: add this line to %s, then run: sudo bash https.sh apply\n  %s\n' "$ROUTES_FILE" "$(route_line)"
    ! worker_on || alarms_on || printf 'Next: %s (nobody reads the alarms of the worker yet)\n' "$(how 'timer on alarms')"
    show_left_out
}

last() { [[ ! -f $DEPLOY_DIR/$RECORD ]] || sed -n "s/^$1=//p" "$DEPLOY_DIR/$RECORD"; }
record() {
    local file=$DEPLOY_DIR/$RECORD good ended
    ended=$(now)
    good=$(last GOOD)
    [[ $1 != "done" ]] || good=$ended
    printf 'RESULT=%s\nSTARTED=%s\nENDED=%s\nEXIT=%s\nGOOD=%s\n' "$1" "$2" "$ended" "$3" "$good" > "$file.$$"
    [[ -z ${4:-} ]] || printf 'FILE=%s\n' "$4" >> "$file.$$"
    [[ -z $USED ]] || printf 'USED=%s\n' "$USED" >> "$file.$$"
    mv -f -- "$file.$$" "$file"
}
fresh() {
    local good
    good=$(last GOOD)
    [[ -n $good ]] && good=$(date -d "$good" +%s 2> /dev/null) && (($(date +%s) - good < TIMER_FRESH))
}
report_state() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$DEPLOY_DIR/reports/last.json" 2> /dev/null || true; }
put_report_away() {
    local folder=$DEPLOY_DIR/reports
    if [[ $(report_state) == swapped ]]; then
        mv -f -- "$folder/last.json" "$folder/last.good.json"
    else
        rm -f -- "$folder/last.json"
    fi
}
data_text() {
    if ((DRY_RUN)) || [[ $2 == failed || $2 == busy || ( -z $2 && -z $LEFT && $1 =~ ^[13]$ ) ]]; then
        printf 'The running data stays.'
    else
        printf 'Run refresh again. After a good refresh, status shows the time of the data.'
    fi
}
cmd_refresh() {
    local code=0 started reason report=last.json extra=() LIMIT=(until_end) state='' cause name USED='' names=()
    take_lock 'The refresh did not start, and the running data stays.'
    started=$(now)
    open_deployment
    if ((TIMER)) && fresh; then
        printf 'The last good refresh ended %s. The timer has nothing to do.\n' "$(last GOOD)"
        return 0
    fi
    if ((DRY_RUN)); then report=check.json extra=(--dry-run); fi
    ((NO_CALCULATE == 0)) || extra+=(--no-calculate)
    name_low_limit
    hold_loads "$started" 'The refresh did not start, and the running data stays.'
    need_database "$started" refresh
    if ((ALL_SETS == 0)) && [[ -n $RP_REFRESH_WITHOUT ]]; then
        check_sets Odoo RP || give_up failed "$started" 1 "$SETS The refresh did not start, and the running data stays."
        printf 'This refresh leaves out: %s\n' "$SETS"
        read -ra names <<< "$RP_REFRESH_WITHOUT"
        for name in "${names[@]}"; do extra+=(--without "$name"); done
    fi
    ((DRY_RUN)) || record running "$started" ''
    END=$((SECONDS + RP_REFRESH_LIMIT * MINUTE))
    drop_unfinished
    reason=$(disk_problem "$DEPLOY_DIR")
    if [[ -n $reason ]]; then
        ((DRY_RUN)) || record failed "$started" 1
        die "$reason. The refresh did not start, and the running data stays. Free some space, or change RP_FREE_DISK"
    fi
    ((DRY_RUN)) || put_report_away
    run_once refresh --source odoo --scope "$RP_SOURCE_DATABASE" --company "$RP_COMPANY" \
        --report "/reports/$report" "${extra[@]}" || code=$?
    USED=$((SECONDS - END + RP_REFRESH_LIMIT * MINUTE))
    if ((code == WITHOUT_REPORT)); then
        warn "The refresh came to its end, and it could not write $DEPLOY_DIR/reports/$report (above)"
        code=0
    fi
    if [[ $LEFT == before ]]; then
        ((DRY_RUN)) || record failed "$started" 1
        die 'The refresh did not start: the container of an earlier run could not be stopped. Correct Docker, then run refresh again.'
    fi
    ((DRY_RUN)) || state=$(report_state)
    if ((code)) && [[ $state != swapped ]]; then
        ((DRY_RUN)) || record failed "$started" "$code"
        if ((code != TOO_LONG)); then
            cause="$(if ((DRY_RUN)); then echo 'The check of a refresh'; else echo 'The refresh'; fi) failed with exit $code (above)"
        else
            cause="The refresh ran longer than $RP_REFRESH_LIMIT minutes"
            [[ -n $LEFT ]] || cause+=' and was stopped'
        fi
        [[ -z $LEFT ]] || cause+=', and its container could not be stopped. Correct Docker'
        die "$cause. $(data_text "$code" "$state")${LAST_STEP:+ Its last line was: $LAST_STEP}"
    fi
    name_long_refresh 'This refresh' "$USED"
    if ((DRY_RUN)); then
        [[ -z $LEFT ]] || die 'The new database is correct, and the container of the check could not be stopped. The running data stays. Correct Docker.'
        printf 'DRY-RUN: the new database is correct, and it is removed again. The running data did not change.\n'
        return 0
    fi
    record "done" "$started" "$code"
    [[ -z $LEFT ]] || die 'The new data is live, and the container of the refresh could not be stopped. Correct Docker.'
    ((code == 0)) || warn "The refresh was stopped after its swap with exit $code$( ((code != TOO_LONG)) || printf ', the limit of %s minutes' "$RP_REFRESH_LIMIT"): the new data is live"
    printf 'The RP service shows the data of %s.\n' "$started"
}

in_db() { compose exec -T db "$@"; }
rp_sql() {
    in_db psql --username rp_owner --dbname "$1" --no-psqlrc --quiet --tuples-only --no-align --field-separator ' ' --set ON_ERROR_STOP=1
}
mark_text() { printf '%s\n' "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = 'rp'"; }
new_database_text() {
    cat <<'SQL'
SELECT format('CREATE DATABASE rp_restore TEMPLATE template0 ENCODING %L LC_COLLATE %L LC_CTYPE %L;',
    pg_encoding_to_char(encoding), datcollate, datctype) FROM pg_database WHERE datname = 'rp';
SELECT format('COMMENT ON DATABASE rp_restore IS %L;', shobj_description(oid, 'pg_database')) FROM pg_database WHERE datname = 'rp';
SQL
}
rows_text() {
    cat <<'SQL'
SELECT format('SELECT %L, count(*) FROM %I.%I', format('%I.%I', n.nspname, c.relname), n.nspname, c.relname)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'r' AND n.nspname <> 'information_schema' AND n.nspname !~ '^pg_' \gexec
SQL
}
swap_text() {
    cat <<'SQL'
BEGIN;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE datname IN ('rp', 'rp_previous', 'rp_restore') AND pid <> pg_backend_pid();
SELECT format('COMMENT ON DATABASE rp IS %L', shobj_description(n.oid, 'pg_database'))
FROM pg_database n, pg_database o
WHERE n.datname = 'rp_restore' AND o.datname = 'rp' AND shobj_description(o.oid, 'pg_database') IS NULL \gexec
SELECT 'ALTER DATABASE rp_previous RENAME TO rp_retired' FROM pg_database WHERE datname = 'rp_previous' \gexec
SELECT 'ALTER DATABASE rp RENAME TO rp_previous' FROM pg_database WHERE datname = 'rp' \gexec
ALTER DATABASE rp_restore RENAME TO rp;
COMMIT;
SQL
}
archives_text() {
    cat <<'SQL'
SELECT 'SELECT DISTINCT hash FROM rp.archive WHERE hash ~ ''^[0-9a-f]{64}$''' WHERE to_regclass('rp.archive') IS NOT NULL \gexec
SQL
}
sign_out_text() {
    cat <<'SQL'
SELECT 'UPDATE rp.credential c SET revoked_at = clock_timestamp() FROM rp.hub_account a
    WHERE (c.workspace_id, c.principal_id) = (a.workspace_id, a.actor_id) AND c.revoked_at IS NULL'
WHERE to_regclass('rp.hub_account') IS NOT NULL \gexec
SQL
}
databases() { rp_sql postgres <<<"SELECT datname FROM pg_database WHERE datname IN ('rp', 'rp_previous', 'rp_retired', 'rp_restore')"; }
archive_names() { archives_text | rp_sql "$1"; }
drop_archives() {
    local found used='' name
    found=$(databases) || return 1
    for name in rp rp_previous; do
        grep -qxF -- "$name" <<< "$found" || continue
        used+=$(archive_names "$name")$'\n' || return 1
    done
    for name; do
        grep -qxF -- "$name" <<< "$used" || rm -f -- "${DEPLOY_DIR:?}/archives/${name:?}.sqlite"
    done
}
drop_restored() {
    local role LIMIT=(timeout -k 10 "$CALL_SECONDS")
    {
        printf '%s\n' "$LEFTOVER"
        for role in "${NEW_ROLES[@]}"; do printf 'DROP ROLE IF EXISTS %s;\n' "$role"; done
    } | rp_sql postgres
}
retire() {
    local found names=()
    found=$(databases) || return 1
    grep -qxF rp_retired <<< "$found" || return 0
    found=$(archive_names rp_retired) || return 1
    [[ -z $found ]] || mapfile -t names <<< "$found"
    rp_sql postgres <<< 'DROP DATABASE rp_retired WITH (FORCE)' || return 1
    ((${#names[@]} == 0)) || drop_archives "${names[@]}"
}
new_copy() {
    COPY=$1
    rm -rf -- "${COPY:?}"
    install -d -m 0700 -- "$COPY"
}
backup_names() {
    [[ ! -d $DEPLOY_DIR/$BACKUPS ]] \
        || find "$DEPLOY_DIR/$BACKUPS" -maxdepth 1 -type f -name "$PROJECT-[0-9]*.tar.gz" -printf '%f\n' | sort -r
}
has_backups() { [[ -d $DEPLOY_DIR/$BACKUPS && -n $(find "$DEPLOY_DIR/$BACKUPS/" -mindepth 1 -maxdepth 1 ! -name .new -print -quit) ]]; }

write_backup() {
    local target=$1 name names
    in_db pg_dump --username rp_owner --no-password --dbname rp --format custom > "$COPY/database.dump" < /dev/null || return 1
    in_db pg_dumpall --username rp_owner --no-password --roles-only --no-role-passwords > "$COPY/roles.sql" < /dev/null || return 1
    new_database_text | rp_sql postgres > "$COPY/database.sql" || return 1
    in_db pg_restore --data-only --file=- < "$COPY/database.dump" | python3 "$CHECKS" rows > "$COPY/rows" || return 1
    names=$(archive_names rp) || return 1
    install -d -m 0700 -- "$COPY/archives" || return 1
    for name in $names; do
        if [[ -f $DEPLOY_DIR/archives/$name.sqlite ]]; then
            ln -- "$DEPLOY_DIR/archives/$name.sqlite" "$COPY/archives/$name.sqlite" || return 1
        else
            warn "The archive $name.sqlite is not in $DEPLOY_DIR/archives. The backup does not have it"
        fi
    done
    printf 'PROJECT=%s\nSOURCE=%s\nCOMMIT=%s\nTAKEN=%s\n' "$PROJECT" "$RP_SOURCE_DATABASE" "$RP_COMMIT" "$(now)" > "$COPY/about" || return 1
    (cd -- "$COPY" && find "${BACKUP_FILES[@]}" archives -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS) || return 1
    tar -czf "$COPY/file" -C "$COPY" "${BACKUP_FILES[@]}" archives SHA256SUMS || return 1
    mv -- "$COPY/file" "$target"
}
prune_backups() {
    local name
    while IFS= read -r name; do
        rm -f -- "${DEPLOY_DIR:?}/${BACKUPS:?}/${name:?}"
    done < <(backup_names | tail -n "+$((RP_BACKUP_KEEP + 1))")
}
cmd_backup() {
    local started reason mark name folder=$DEPLOY_DIR/$BACKUPS RECORD=last-backup LIMIT=(till_end)
    take_lock 'The backup did not start.'
    started=$(now)
    open_deployment
    if ((TIMER)) && fresh; then
        printf 'The last good backup ended %s. The timer has nothing to do.\n' "$(last GOOD)"
        return 0
    fi
    hold_loads "$started" 'The backup did not start.'
    need_database "$started" backup
    END=$((SECONDS + RP_REFRESH_LIMIT * MINUTE))
    reason=$(disk_problem "$DEPLOY_DIR")
    [[ -z $reason ]] || give_up failed "$started" 1 "$reason. The backup did not start. Free some space, or change RP_FREE_DISK"
    mark=$(mark_text | rp_sql postgres) || give_up failed "$started" 1 'The RP database does not answer (above). The backup did not start.'
    [[ -n $mark ]] || give_up failed "$started" 1 "The RP database has no data yet. The backup did not start. Run: $(how refresh)"
    name=$PROJECT-$(date +%Y%m%d-%H%M%S).tar.gz
    if ((DRY_RUN)); then
        printf 'DRY-RUN: backup would write %s/%s and keep the newest %s files. Nothing was changed.\n' "$folder" "$name" "$RP_BACKUP_KEEP"
        return 0
    fi
    record running "$started" ''
    install -d -m 0700 -- "$folder"
    new_copy "$folder/.new"
    write_backup "$folder/$name" || give_up failed "$started" 1 'The backup failed (above). The older backups stay.'
    record "done" "$started" 0 "$name"
    prune_backups
    printf 'The backup is %s/%s (%s bytes).\n' "$folder" "$name" "$(stat -c %s -- "$folder/$name")"
}

about() { sed -n "s/^$1=//p" "$COPY/about"; }
open_backup() {
    local file=$1 name
    tar -xzf "$file" -C "$COPY" --no-same-owner || return 1
    for name in "${BACKUP_FILES[@]}"; do
        if ! grep -qsE "^[0-9a-f]{64}  $name\$" "$COPY/SHA256SUMS"; then
            printf 'ERROR: %s is not a backup of the RP service: it has no %s\n' "$file" "$name" >&2
            return 1
        fi
    done
    if ! (cd -- "$COPY" && sha256sum --quiet --strict --check SHA256SUMS); then
        printf 'ERROR: %s changed after the backup\n' "$file" >&2
        return 1
    fi
    if [[ $(about PROJECT) != "$PROJECT" || $(about SOURCE) != "$RP_SOURCE_DATABASE" ]]; then
        printf 'ERROR: %s is from the project %s with the database %s, and this service is %s with %s\n' "$file" "$(about PROJECT)" \
            "$(about SOURCE)" "$PROJECT" "$RP_SOURCE_DATABASE" >&2
        return 1
    fi
}
load_backup() {
    local found roles=()
    if ! remove_runs; then
        printf 'ERROR: The container of an earlier run could not be stopped. Correct Docker\n' >&2
        return 1
    fi
    MADE=1
    drop_restored || return 1
    found=$(rp_sql postgres <<< 'SELECT rolname FROM pg_roles') || return 1
    mapfile -t roles <<< "$found"
    python3 "$CHECKS" roles "$COPY/roles.sql" "${roles[@]}" > "$COPY/new-roles.sql" || return 1
    mapfile -t NEW_ROLES < <(sed -n 's/^CREATE ROLE \([a-z0-9_]*\).*/\1/p' "$COPY/new-roles.sql")
    rp_sql postgres < "$COPY/new-roles.sql" || return 1
    rp_sql postgres < "$COPY/database.sql" || return 1
    in_db pg_restore --username rp_owner --no-password --dbname rp_restore --exit-on-error < "$COPY/database.dump" || return 1
    rows_text | rp_sql rp_restore | sort > "$COPY/restored" || return 1
    sort -- "$COPY/rows" > "$COPY/wanted" || return 1
    if ! cmp -s -- "$COPY/wanted" "$COPY/restored"; then
        printf 'ERROR: The new database does not have the rows of the backup. The first differences (table and rows):\n' >&2
        comm -3 -- "$COPY/wanted" "$COPY/restored" | head -n 6 >&2
        return 1
    fi
    printf 'The new database has the rows of the backup in %s tables.\n' "$(grep -c . "$COPY/wanted")"
    rp_sql rp_restore <<< 'ANALYZE' || return 1
    if ! run_once --env 'RP_ADMIN_DSN=host=db dbname=rp_restore user=rp_owner passfile=/run/rp/pgpass' migrate || [[ -n $LEFT ]]; then
        printf 'ERROR: The running release does not take the new database, or its container could not be stopped\n' >&2
        return 1
    fi
    sign_out_text | rp_sql rp_restore
}
swapped() {
    local found
    found=$(databases) || return 1
    ! grep -qxF rp_restore <<< "$found"
}
swap_in() {
    local file name attempt names=()
    retire || return 1
    for file in "$COPY"/archives/*.sqlite; do
        name=${file##*/}
        [[ -f $file && ! -e $DEPLOY_DIR/archives/$name ]] || continue
        names+=("${name%.sqlite}")
        if ! install -m 0600 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$file" "$DEPLOY_DIR/archives/$name"; then
            drop_archives "${names[@]}" || true
            return 1
        fi
    done
    for ((attempt = 1; attempt <= SWAP_ATTEMPTS; attempt++)); do
        if swap_text | rp_sql postgres > /dev/null 2> "$TEMP_DIR/swap.log" || swapped; then return 0; fi
        ! over || break
        sleep 1
    done
    tail -n 5 "$TEMP_DIR/swap.log" >&2
    ((${#names[@]} == 0)) || drop_archives "${names[@]}" || true
    return 1
}
owners_text() {
    cat <<'SQL'
SET default_transaction_read_only = on;
SELECT 'SELECT DISTINCT domain, owner FROM rp.domain_owner ORDER BY 1, 2' WHERE to_regclass('rp.domain_owner') IS NOT NULL \gexec
SQL
}
owners_in() {
    local LIMIT=(timeout -k 10 "$CALL_SECONDS")
    if [[ $1 == Odoo ]]; then
        run_once --entrypoint python refresh -c "$(< "$CHECKS")" owners
    elif database_runs; then
        owners_text | rp_sql rp
    else
        printf 'ERROR: The database of the RP service does not run\n' >&2
        return 1
    fi
}
start_database_alone() {
    printf 'sudo docker compose --project-name %s --project-directory %s --env-file %s/compose.env --file %s/beside.yml --file %s/service.yml up --detach --no-deps db' \
        "$PROJECT" "$DEPLOY_DIR" "$DEPLOY_DIR" "$DEPLOY_DIR" "$DEPLOY_DIR"
}
way_to_odoo() {
    local silent=$1 name
    shift
    if [[ $silent == *Odoo* ]]; then
        printf 'Correct the error above, so that Odoo answers. Then run the restore again'
    elif (($#)); then
        [[ -z $silent ]] || printf 'First start RP: %s. Then ' "$(how update)"
        for name; do printf 'sudo bash rp-cut.sh back --domain %s --project %s, then ' "$name" "$PROJECT"; done
        printf '%s. This brings the changes of RP to Odoo: docs/rp-cut.md, section 6. Only when RP cannot start again or cannot be used, do section 7. The changes that Odoo did not get are then lost' \
            "$(how refresh)"
    elif [[ -n $silent ]]; then
        printf 'Correct the error above, or start only the database of RP: %s. Then run the restore again' "$(start_database_alone)"
    else
        printf 'Only RP still says rp. Its pages take changes, and a refresh removes them. So open the pages last: %s, then %s, then %s%s, then %s. See docs/rp-cut.md, section 7' \
            "$(how stop)" "$(start_database_alone)" "$(! grep -qxF 'demand rp' "$TEMP_DIR/owners" || printf '%s, then ' "$(how 'owner demand odoo --after-lost')")" \
            "$(how refresh)" "$(how update)"
    fi
}
need_owner_odoo() {
    local side found said='' silent='' stop=0 domains=()
    for side in Odoo RP; do
        if owners_in "$side" > "$TEMP_DIR/owners"; then
            found=$(awk '$2 != "odoo" { print $1 }' "$TEMP_DIR/owners" | sort -u)
            [[ -z $found ]] || stop=1
            [[ -z $found || $side == RP ]] || mapfile -t domains <<< "$found"
            said+="Owner in $side: $(awk '{ text = text (NR > 1 ? ", " : "") $1 " " $2 } END { print NR ? text : "odoo" }' "$TEMP_DIR/owners"). "
        else
            stop=1 silent+=" $side"
            said+="Owner in $side: no answer. "
        fi
    done
    ((stop)) || return 0
    die "${said}A restore needs the owner odoo for each domain on both sides. While RP is the owner, a restore loses the changes after the backup, gives numbers a second time and sends old values to Odoo. The restore did not start, and nothing was changed. The right way: $(way_to_odoo "$silent" "${domains[@]}")"
}
cmd_restore() {
    local started file=${ARGS[0]} name reason work='The restore' stays='The running data stays.' RECORD=last-restore LIMIT=(till_end)
    lock
    started=$(now)
    open_deployment
    [[ $file == */* || -f $file ]] || file=$DEPLOY_DIR/$BACKUPS/$file
    [[ -f $file && -r $file ]] || die "Cannot read $file. The restore did not start. $stays"
    name=${file##*/}
    hold_loads "$started" "The restore did not start. $stays"
    need_owner_odoo
    need_database "$started" restore
    END=$((SECONDS + RP_REFRESH_LIMIT * MINUTE))
    reason=$(disk_problem "$DEPLOY_DIR")
    [[ -z $reason ]] || give_up failed "$started" 1 "$reason. The restore did not start. $stays Free some space, or change RP_FREE_DISK"
    if ((DRY_RUN)); then work='The check of the backup'; else record running "$started" '' "$name"; fi
    new_copy "$DEPLOY_DIR/.restore"
    if ! open_backup "$file" || ! load_backup; then
        ((DRY_RUN)) || record failed "$started" 1 "$name"
        die "$work failed (above). $stays"
    fi
    if ((DRY_RUN)); then
        printf 'DRY-RUN: the backup %s is correct in a new database, and that database is removed again. The running data did not change.\n' "$file"
        return 0
    fi
    LEAST=$CALL_SECONDS
    if ! pause_worker; then
        record failed "$started" 1 "$name"
        die "The worker could not be stopped, and the restore did not go on. $stays Correct Docker, then run restore again."
    fi
    if ! swap_in; then
        record failed "$started" 1 "$name"
        die "$work failed in its last step (above). $stays"
    fi
    MADE=0
    wake_worker || warn "The worker does not run. Run: $(how update)"
    record "done" "$started" 0 "$name"
    retire || warn 'An old database stays on the disk until the next refresh'
    [[ $(answer) == 401 ]] || warn "The RP service does not give its usual answer. Run: $(how status)"
    printf 'The RP service shows the data of the backup of %s. The data before the restore stays in the database rp_previous until the next refresh.\n' \
        "$(about TAKEN)"
}

cmd_extra_timer() {
    local timer=$1 choice=$2 times=$3 kind=${ARGS[1]} service=0
    if [[ ${ARGS[0]} == off ]]; then
        if has_systemd && [[ -f $UNIT_DIR/$timer ]]; then
            systemctl disable --now --quiet "$timer" || die "The timer $timer did not stop. The choice did not change."
            systemctl clean --what=state "$timer" 2> /dev/null || true
        fi
        rm -f -- "${DEPLOY_DIR:?}/${choice:?}" "${UNIT_DIR:?}/${timer:?}" "${UNIT_DIR:?}/${PROJECT:?}-${kind:?}.service"
        [[ $kind != alarms ]] || rm -f -- "${DEPLOY_DIR:?}/reports/alarms.json"
        ! has_systemd || systemctl daemon-reload
        printf 'The timer %s is off, also after an update. To start it: %s\n' "$timer" "$(how "timer on $kind")"
        return 0
    fi
    database_runs || service=$?
    ((service != NO_ANSWER)) || die 'Docker does not answer. The choice did not change.'
    : > "$DEPLOY_DIR/$choice"
    if ((service)); then
        printf 'The RP service is stopped. The choice is saved, and update starts the timer %s.\n' "$timer"
        return 0
    fi
    write_units "$PROJECT-$kind.service" "$timer"
    if has_systemd; then
        systemctl daemon-reload
        if ! systemctl enable --now --quiet "$timer"; then
            rm -f -- "${DEPLOY_DIR:?}/${choice:?}"
            die "The timer $timer did not start. The choice did not change."
        fi
    else
        warn "systemd does not run the timer $timer here: only the choice is saved"
    fi
    printf 'The timer %s is on: %s.\n' "$timer" "$times"
}
cmd_timer() {
    local timer=${TIMERS[0]} known=0 service=0
    [[ ${ARGS[1]:-refresh} == refresh ]] || timer=$PROJECT-${ARGS[1]}.timer
    lock
    open_deployment
    if ((DRY_RUN)); then
        printf 'DRY-RUN: timer %s would switch the timer %s %s. Nothing was changed.\n' "${ARGS[0]}" "$timer" "${ARGS[0]}"
        return 0
    fi
    case ${ARGS[1]:-refresh} in
        backup)
            cmd_extra_timer "$timer" "$BACKUP_CHOICE" "at $RP_BACKUP_TIME KL, and at $(again_time "$RP_BACKUP_TIME") KL when the backup is still missing"
            return 0 ;;
        alarms)
            cmd_extra_timer "$timer" "$ALARMS_CHOICE" 'each 5 minutes'
            return 0 ;;
    esac
    if [[ ${ARGS[0]} == on ]]; then
        database_runs || service=$?
        ((service != NO_ANSWER)) || die 'Docker does not answer. The choice did not change.'
        if ((service)); then
            rm -f -- "${DEPLOY_DIR:?}/${CHOICE:?}"
            printf 'The RP service is stopped. The choice is removed, and update starts the timer %s.\n' "$timer"
            return 0
        fi
    fi
    if has_systemd && [[ -f $UNIT_DIR/$timer ]]; then known=1; else warn "systemd does not run the timer $timer here: only the choice is saved"; fi
    if [[ ${ARGS[0]} == off ]]; then
        ((known == 0)) || systemctl disable --now --quiet "$timer" || die "The timer $timer did not stop. The choice was not saved."
        : > "$DEPLOY_DIR/$CHOICE"
        printf 'The timer %s is off by choice, also after an update. To start it: %s\n' "$timer" "$(how 'timer on')"
        return 0
    fi
    ((known == 0)) || systemctl enable --now --quiet "$timer" || die "The timer $timer did not start. The choice did not change."
    rm -f -- "${DEPLOY_DIR:?}/${CHOICE:?}"
    printf 'The timer %s is on. When it missed a refresh, it starts one immediately.\n' "$timer"
}

cmd_allow() {
    local list before after file LIMIT=(timeout -k 30 "$UP_SECONDS")
    lock
    open_deployment
    [[ -f ${ARGS[0]} && -r ${ARGS[0]} ]] || die "Cannot read ${ARGS[0]}"
    list=$(python3 "$CHECKS" subjects "${ARGS[0]}") || die 'The list was not loaded. The present list stays.'
    database_runs || die "The database of the RP service does not run: the present list stays. Run: $(how update)"
    before=$(user_count)
    after=$(tr ',' '\n' <<< "$list" | grep -c .)
    if ((DRY_RUN)); then
        printf 'DRY-RUN: allow would replace the list of %s users with a list of %s users. Nothing was changed.\n' "$before" "$after"
        return 0
    fi
    new_stage
    cp -p -- "$DEPLOY_DIR/compose.env" "$STAGE/before.env"
    with_list "$STAGE/before.env" "$list" > "$STAGE/compose.env"
    printf 'RP_HUB_ISSUER=%s\nRP_HUB_SUBJECTS=%s\n' "$RP_ISSUER" "$list" > "$STAGE/subjects"
    UNDO=1
    mv -f -- "$STAGE/compose.env" "$DEPLOY_DIR/compose.env"
    if ! run_once migrate python -m rp.beside access; then
        [[ $LEFT != before ]] || die 'The container of an earlier run could not be stopped. The present list stays. Correct Docker.'
        die 'The RP service refused the list (above). The present list stays.'
    fi
    [[ -z $LEFT ]] || warn 'The container that loaded the list could not be stopped. Correct Docker'
    trap '' HUP INT TERM
    mv -f -- "$STAGE/subjects" "$DEPLOY_DIR/subjects"
    UNDO=0
    file=$DEPLOY_DIR/$LAST_GOOD/compose.env
    if [[ -f $file ]] && grep -qxF -- "RP_HUB_ISSUER=$RP_ISSUER" "$file"; then
        with_list "$file" "$list" > "$STAGE/good.env"
        mv -f -- "$STAGE/good.env" "$file"
    fi
    printf 'The list has %s users. Each refresh loads it again.\n' "$after"
}

cmd_keys() {
    open_deployment
    fetch_keys || die 'The present key file stays.'
}

cmd_hub_entry() {
    [[ ! -t 0 ]] || usage_error 'hub-entry needs the present value of the parameter on the standard input'
    [[ ! -d $DEPLOY_DIR || ( -r $DEPLOY_DIR && -x $DEPLOY_DIR ) ]] \
        || die "Cannot read the saved settings in $DEPLOY_DIR. Run: $(how hub-entry)"
    if installed 2> /dev/null; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    [[ -z $CONFIG ]] || read_pairs "$CONFIG" "${SETTINGS[@]}"
    check_settings
    printf 'The client rp of https://%s%s for perodua_client_stable.oidc_clients. This command writes nothing.\n' "$RP_HOST" "$RP_PREFIX" >&2
    python3 "$CHECKS" hub-entry "$RP_HOST" "$RP_PREFIX"
}

cmd_gateway_key() {
    [[ ! -t 0 ]] || usage_error 'gateway-key needs one line login:password on the standard input'
    lock
    open_deployment
    if ((DRY_RUN)); then
        python3 "$CHECKS" gateway-key > /dev/null || die 'Nothing was changed.'
        printf 'DRY-RUN: gateway-key would save the key in the volume %s_gateway. Nothing was changed.\n' "$PROJECT"
        return 0
    fi
    save_key gateway || die 'The key was not saved. A present key stays.'
    printf 'The key of the Gateway is saved. Only the user %s of the containers can read it.\n' "$IMAGE_UID"
}

cmd_adapter_key() {
    local found
    lock
    open_deployment
    adapter_on || die "RP_ADAPTER_URL is empty: RP does not use the Oracle adapter. Put RP_ADAPTER_URL=$ADAPTER into a file and run $(how update) --config FILE. Nothing was changed"
    find_app_network
    found=$(adapter_place) || die "$found. Nothing was changed"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: adapter-key would take the key of RP from %s, prove it at %s, and save it in the volume %s_adapter. Nothing was changed.\n' "$found" "$RP_ADAPTER_URL" "$PROJECT"
        return 0
    fi
    save_key adapter new_key_good < "$found" || die 'The key was not saved (above). A present key stays.'
    printf 'The key of the Oracle adapter is saved. Only the user %s of the containers can read it. RP uses it from its next question.\n' "$IMAGE_UID"
}

app_setting() { sed -n "s/^$1=//p" "$DEPLOY_DIR/compose.env"; }
ask_app() {
    local name given=()
    for name in HOST PORT USER DATABASE; do given+=(--env "SOURCE_$name=$(app_setting "RP_SOURCE_$name")"); done
    quick docker run --rm --init -i --pull never --log-driver none --read-only --cap-drop ALL --security-opt no-new-privileges \
        --network "${PROJECT}_source" --volume "$(app_setting RP_SOURCE_PASSWORD_FILE):/run/source/db_password:ro" \
        --env SOURCE_PASSWORD_FILE=/run/source/db_password "${given[@]}" --entrypoint python "$RP_REFRESH_IMAGE" - "$1" < "$CHECKS"
}
cmd_wom_key() {
    local found
    lock
    open_deployment
    worker_on || die "RP_WORKER is off, and only its services send to WOM. Put RP_WORKER=on into a file and run $(how update) --config FILE. Nothing was changed"
    [[ -n $RP_WOM_ENDPOINT ]] || die "RP_WOM_ENDPOINT is empty. Put RP_WOM_ENDPOINT=$WOM into a file and run $(how update) --config FILE. Nothing was changed"
    found=$(ask_app wom-place) || die 'The App does not say its WOM (above). Nothing was changed.'
    [[ $found == "$RP_WOM_ENDPOINT" ]] || die "RP_WOM_ENDPOINT=$RP_WOM_ENDPOINT is not the WOM of the App: the App uses $found. Nothing was changed"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: wom-key would take the key of %s from the App, and save it in the volume %s_wom. Nothing was changed.\n' "$found" "$PROJECT"
        return 0
    fi
    save_key wom < <(ask_app wom-token) || die 'The key was not saved (above). A present key stays.'
    printf 'The key of WOM (%s) is saved. Only the user %s of the containers can read it.\n' "$found" "$IMAGE_UID"
}

deployed_has() { grep -qx "  $1:" "$DEPLOY_DIR/beside.yml"; }
stop_these() {
    local name found ids=()
    for name; do
        found=$(containers "$name" --all) || return 1
        [[ -z $found ]] || mapfile -t -O "${#ids[@]}" ids <<< "$found"
    done
    ((${#ids[@]})) || return 0
    quick docker stop -t 30 "${ids[@]}" > /dev/null || return 1
    quick docker rm --force "${ids[@]}" > /dev/null
}
keep_background() {
    new_stage
    cp -p -- "$DEPLOY_DIR/rp-service.env" "$STAGE/settings.before" && cp -p -- "$DEPLOY_DIR/compose.env" "$STAGE/compose.before"
}
save_background() {
    saved_settings > "$STAGE/rp-service.env" || return 1
    { grep -vE "^($BACKGROUND_KEYS)=" "$DEPLOY_DIR/compose.env"; background_values; } > "$STAGE/compose.env" || return 1
    mv -f -- "$STAGE/compose.env" "$DEPLOY_DIR/compose.env" && mv -f -- "$STAGE/rp-service.env" "$DEPLOY_DIR/rp-service.env"
}
background_before() {
    mv -f -- "$STAGE/compose.before" "$DEPLOY_DIR/compose.env" && mv -f -- "$STAGE/settings.before" "$DEPLOY_DIR/rp-service.env"
}
undo_background() {
    local names=("${STARTING[@]}")
    STARTING=()
    background_before || warn "The settings before this command are not back. Run: $(how status)"
    stop_these "${names[@]}" || warn "These containers did not stop: ${names[*]}. Correct Docker"
}
cmd_background() {
    local word=${ARGS[0]} name found names=() LIMIT=(timeout -k 30 "$UP_SECONDS")
    lock
    open_deployment
    worker_on || die "RP_WORKER is off, and these containers need the worker. Put RP_WORKER=on into a file and run $(how update) --config FILE. Nothing was changed"
    for name in "${ARGS[@]:1}"; do
        found=$(containers "$name") || die 'Docker does not answer. Nothing was changed.'
        if [[ $word == on ]]; then
            deployed_has "$name" || die "The release ${RP_COMMIT:0:12} has no $name. First run $(how update) with a later release. Nothing was changed"
            ! on "$name" || [[ $(life "$name" || true) != 'running '* ]] || continue
        elif ! on "$name" && [[ -z $found ]]; then
            continue
        fi
        names+=("$name")
        printf -v "RP_${name^^}" '%s' "$word"
    done
    [[ $word == off ]] || check_wom
    if ((${#names[@]} == 0)); then
        printf 'These containers are %s already: %s. Nothing was changed.\n' "$word" "${ARGS[*]:1}"
        return 0
    fi
    if [[ $word == on ]]; then
        database_runs || die "The database of the RP service does not run. Run: $(how update). Nothing was changed"
        check_memory
    fi
    if ((DRY_RUN)); then
        printf 'DRY-RUN: background would switch these containers %s: %s. Nothing was changed.\n' "$word" "${names[*]}"
        return 0
    fi
    keep_background || die "The settings in $DEPLOY_DIR cannot be copied (above). Nothing was changed."
    [[ $word == off ]] || STARTING=("${names[@]}")
    save_background || die "The settings in $DEPLOY_DIR were not saved (above). Run: $(how status)"
    if [[ $word == off ]]; then
        stop_these "${names[@]}" || die "The containers did not stop. Correct Docker, then run $(how "background off ${names[*]}") again"
    elif ! compose up --detach --no-build --no-deps "${names[@]}" < /dev/null || ! steady; then
        compose logs --no-color --tail 40 "${names[@]}" >&2 < /dev/null || true
        undo_background
        die "These containers do not start (log above): ${names[*]}. They do not run, and the others did not change"
    fi
    STARTING=()
    save_good
    printf 'These containers are %s now: %s. The choice stays after an update.\n' "$word" "${names[*]}"
}

cmd_api() {
    local id
    lock
    open_deployment
    id=$(containers api --all) || die 'Docker does not answer. Nothing was changed.'
    [[ -n $id && $id != *$'\n'* ]] || die "The RP service has no container for its pages. Run: $(how update)"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: api %s would %s the container of the pages. Nothing was changed.\n' "${ARGS[0]}" "${ARGS[0]}"
        return 0
    fi
    if [[ ${ARGS[0]} == stop ]]; then
        quick docker stop -t 30 "$id" > /dev/null || die 'The container of the pages did not stop. Correct Docker.'
        printf 'The pages of RP are away, and the worker goes on. To bring them back: %s\n' "$(how 'api start')"
        return 0
    fi
    database_runs || die "The database of the RP service does not run. Run: $(how update)"
    quick docker start "$id" > /dev/null || die "The container of the pages did not start. Run: $(how update)"
    wait_for_answer || die "The pages of RP do not answer. Run: $(how update)"
    printf 'The pages of RP are back.\n'
}

question() {
    printf '%s\n' 'SET default_transaction_read_only = on;' "SET statement_timeout = '60s';"
    case $1 in
        runs) cat <<'SQL' ;;
SELECT jsonb_build_object('open', count(*), 'names', coalesce(jsonb_agg(name ORDER BY name), '[]'))
FROM rp.forecast_job WHERE state IN ('queued', 'running');
SQL
        waiting) cat <<'SQL' ;;
SELECT jsonb_build_object('waiting', o.waiting + d.waiting, 'rows', o.waiting, 'decisions', d.waiting, 'refused', o.refused, 'codes',
    (SELECT coalesce(jsonb_object_agg(c.code, c.count), '{}') FROM (SELECT code, count(*) FROM rp.forecast_outbox WHERE state = 'refused' GROUP BY code) c))
FROM (SELECT count(*) FILTER (WHERE state <> 'refused') AS waiting, count(*) FILTER (WHERE state = 'refused') AS refused
    FROM rp.forecast_outbox WHERE state IN ('waiting', 'sent', 'refused')) o,
    (SELECT count(*) AS waiting FROM rp.forecast_decision WHERE state IN ('waiting', 'sent')) d;
SQL
        owner) cat <<'SQL' ;;
SELECT coalesce(jsonb_object_agg(domain, jsonb_build_object('owner', owner, 'since', to_char(since AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'))), '{}')
FROM rp.domain_owner;
SQL
        number) cat <<'SQL' ;;
SELECT jsonb_build_object('forecast', greatest((SELECT max(forecast_no) FROM rp.projection), (SELECT last_value - (NOT is_called)::int FROM rp.projection_forecast_no_seq)));
SQL
        comparison) cat <<'SQL' ;;
SELECT jsonb_build_object('kind', c.kind, 'started_at', to_char(c.started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'different', c.different, 'alarms', coalesce(c.report->'alarms', '{}'))
FROM rp.forecast_comparison c JOIN rp.domain_owner o ON (o.workspace_id, o.domain, o.owner) = (c.workspace_id, 'forecast', 'rp')
WHERE c.started_at >= o.since ORDER BY c.id DESC LIMIT 1;
SQL
        demand) cat <<'SQL' ;;
SELECT jsonb_build_object('runs', (SELECT count(*) FROM rp.demand_run WHERE state = 'running'),
    'requests', (SELECT count(*) FROM rp.demand_request WHERE state = 'waiting' AND kind <> 'question'),
    'waiting', (SELECT coalesce(sum(rp.demand_outstanding(id)), 0) FROM rp.workspace) - r.refused, 'refused', r.refused,
    'codes', (SELECT coalesce(jsonb_object_agg(c.code, c.count), '{}')
        FROM (SELECT coalesce(code, 'none') AS code, count(*) FROM rp.demand_outbox WHERE state = 'refused' GROUP BY 1) c),
    'number', greatest((SELECT max(point_no) FROM rp.demand_reading), (SELECT max(source_id) FROM rp.demand_reading),
        (SELECT last_value - (NOT is_called)::int FROM rp.demand_reading_point_no_seq)))
FROM (SELECT count(*) AS refused FROM rp.demand_outbox WHERE state = 'refused') r;
SQL
        demand-comparison) cat <<'SQL' ;;
SELECT $$SELECT jsonb_build_object('started_at', to_char(c.started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'different', c.different, 'alarms', coalesce(c.report->'alarms', '{}'))
FROM rp.demand_comparison c JOIN rp.domain_owner o ON (o.workspace_id, o.domain, o.owner) = (c.workspace_id, 'demand', 'rp')
WHERE c.started_at >= o.since ORDER BY c.id DESC LIMIT 1$$ WHERE to_regclass('rp.demand_comparison') IS NOT NULL \gexec
SQL
    esac
}
ask() {
    local LIMIT=(timeout -k 10 "$CALL_SECONDS")
    question "$1" | rp_sql rp
}
give_back_text() {
    cat <<'SQL'
BEGIN;
SET LOCAL lock_timeout = '30s';
LOCK TABLE rp.domain_owner IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE rp.forecast_job, rp.forecast_outbox, rp.forecast_decision IN SHARE MODE;
WITH open AS (
    SELECT (SELECT count(*) FROM rp.forecast_job WHERE state IN ('queued', 'running')) AS runs,
        (SELECT count(*) FROM rp.forecast_outbox WHERE state IN ('waiting', 'sent'))
            + (SELECT count(*) FROM rp.forecast_decision WHERE state IN ('waiting', 'sent')) AS waiting,
        (SELECT count(*) FROM rp.forecast_outbox WHERE state = 'refused') AS refused
), changed AS (
    UPDATE rp.domain_owner SET owner = 'odoo', since = clock_timestamp()
    WHERE domain = 'forecast' AND owner = 'rp' AND (SELECT runs + waiting + refused FROM open) = 0
        AND NOT EXISTS (SELECT FROM rp.domain_owner WHERE domain = 'demand' AND owner = 'rp') RETURNING owner
)
SELECT (SELECT count(*) FROM changed), coalesce((SELECT max(owner) FROM rp.domain_owner WHERE domain = 'forecast'), 'nobody'), runs, waiting, refused,
    coalesce((SELECT max(owner) FROM rp.domain_owner WHERE domain = 'demand'), 'nobody') FROM open;
SQL
    if ((DRY_RUN)); then echo 'ROLLBACK;'; else echo 'COMMIT;'; fi
}
demand_back_text() {
    cat <<'SQL'
BEGIN;
SET LOCAL lock_timeout = '30s';
LOCK TABLE rp.domain_owner IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE rp.demand_request, rp.demand_run, rp.demand_outbox IN SHARE ROW EXCLUSIVE MODE;
WITH open AS (
    SELECT (SELECT count(*) FROM rp.demand_run WHERE state = 'running') AS runs,
        (SELECT count(*) FROM rp.demand_request WHERE state = 'waiting' AND kind <> 'question') AS requests,
        (SELECT coalesce(sum(rp.demand_outstanding(id)), 0) FROM rp.workspace) AS waiting,
        (SELECT count(*) FROM rp.demand_outbox WHERE state = 'refused') AS refused,
        (SELECT count(*) FROM rp.demand_run WHERE state = 'draft') AS drafts
), changed AS (
    UPDATE rp.domain_owner SET owner = 'odoo', since = clock_timestamp()
    WHERE domain = 'demand' AND owner = 'rp' AND (SELECT runs + requests + waiting FROM open) = 0 RETURNING owner
)
SELECT (SELECT count(*) FROM changed), coalesce((SELECT max(owner) FROM rp.domain_owner WHERE domain = 'demand'), 'nobody'),
    runs, requests, waiting - refused, refused, drafts FROM open;
SQL
    if ((DRY_RUN)); then echo 'ROLLBACK;'; else echo 'COMMIT;'; fi
}
demand_lost_text() {
    cat <<'SQL'
BEGIN;
SET LOCAL lock_timeout = '30s';
LOCK TABLE rp.domain_owner IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE rp.demand_request, rp.demand_run, rp.demand_outbox, rp.demand_feed_batch, rp.demand_feed IN SHARE ROW EXCLUSIVE MODE;
CREATE TEMP TABLE left_open ON COMMIT DROP AS
SELECT (SELECT count(*) FROM rp.demand_run WHERE state IN ('draft', 'running')) AS runs,
    (SELECT count(*) FROM rp.demand_request WHERE state = 'waiting' AND kind <> 'question') AS requests,
    (SELECT count(*) FROM rp.demand_outbox WHERE state IN ('waiting', 'sent', 'refused')) AS changes;
UPDATE rp.demand_outbox SET state = 'replaced', ended_at = clock_timestamp(), code = NULL, detail = NULL,
    body = CASE WHEN move IS NOT NULL THEN body END WHERE state IN ('waiting', 'sent', 'refused');
UPDATE rp.demand_feed_batch SET state = 'refused', ended_at = clock_timestamp(), body = NULL, code = 'RP.LOST',
    detail = 'The App took the demand history back without RP.' WHERE state = 'open';
UPDATE rp.demand_feed SET missing = '{}' WHERE cardinality(missing) > 0;
WITH changed AS (
    UPDATE rp.domain_owner SET owner = 'odoo', since = clock_timestamp() WHERE domain = 'demand' AND owner = 'rp' RETURNING owner
)
SELECT (SELECT count(*) FROM changed), runs, requests, changes FROM left_open;
SQL
    if ((DRY_RUN)); then echo 'ROLLBACK;'; else echo 'COMMIT;'; fi
}
demand_records_text() {
    cat <<'SQL'
SET default_transaction_read_only = on;
SET statement_timeout = '60s';
SELECT json_build_object('table', 'demand_load', 'row', row_to_json(r)) FROM rp.demand_load r ORDER BY r.number;
SELECT json_build_object('table', 'demand_run', 'row', row_to_json(r)) FROM rp.demand_run r ORDER BY r.number;
SELECT json_build_object('table', 'demand_source', 'row', row_to_json(r)) FROM rp.demand_source r ORDER BY r.demand_of;
SELECT json_build_object('table', 'demand_request', 'row', row_to_json(r)) FROM rp.demand_request r WHERE r.state = 'waiting' ORDER BY r.asked_at;
SELECT json_build_object('table', 'demand_outbox', 'row', row_to_json(r), 'product', p.source_id, 'warehouse', w.source_id)
FROM rp.demand_outbox r LEFT JOIN rp.part p ON (p.workspace_id, p.id) = (r.workspace_id, (r.body->>'part_id')::uuid)
    LEFT JOIN rp.source_map w ON (w.workspace_id, w.entity, w.target_id) = (r.workspace_id, 'warehouse', (r.body->>'warehouse_id')::uuid)
WHERE r.state IN ('waiting', 'sent', 'refused') ORDER BY r.id;
SQL
}
keep_demand_records() {
    ((DRY_RUN == 0)) || return 0
    KEPT=$DEPLOY_DIR/reports/demand-records-$(date '+%Y%m%d-%H%M%S').jsonl
    if ! demand_records_text | rp_sql rp > "$TEMP_DIR/records" || ! install -m 0600 -- "$TEMP_DIR/records" "$KEPT"; then
        demand_stays 'The demand loads of RP could not be saved (above). RP keeps the demand history, and nothing was changed.'
    fi
}
demand_stays() {
    [[ -z $KEPT ]] || rm -f -- "${KEPT:?}"
    die "$1"
}
give_demand_back() {
    local found changed owner runs requests waiting refused drafts
    no_pages 'the demand history'
    keep_demand_records
    found=$(demand_back_text | rp_sql rp) || die "The RP database did not take the change, or did not answer (above). See the owner: $(how 'tool sql owner')"
    read -r changed owner runs requests waiting refused drafts <<< "$found"
    [[ $owner == rp ]] || demand_stays "The owner of the demand history in the RP database is $owner, not rp. Nothing was changed"
    [[ $changed == 1 ]] \
        || demand_stays "RP has $runs demand loads that run, $requests requests of users that wait, $waiting changes that wait for the App and $refused rows that the App refused. Each number must be 0. RP keeps the demand history, and nothing was changed. See: $(how 'tool sql demand')"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: owner would give the demand history back to odoo in the RP database. %s drafts of demand loads would not go to the App. Nothing was changed.\n' "$drafts"
        return 0
    fi
    printf 'The owner of the demand history in the RP database is odoo now. RP takes no change of the demand history. '
    printf 'Its demand loads are saved in %s. %s of them are drafts, which do not go to the App: make them again there.\n' "$KEPT" "$drafts"
}
leave_lost_demand() {
    local found changed runs requests changes
    no_pages 'the demand history'
    found=$(background) || die 'Docker does not answer. Nothing was changed.'
    [[ -z $found ]] || die "The worker of RP runs, and it sends the old changes. First run $(how stop), then $(start_database_alone). Nothing was changed"
    owners_in Odoo > "$TEMP_DIR/owners" || die 'The App does not say who owns the demand history (above). Nothing was changed.'
    ! grep -qxF 'demand rp' "$TEMP_DIR/owners" \
        || die "The App says that RP owns the demand history. First run: sudo bash rp-cut.sh back --domain demand --project $PROJECT --rp-lost. Nothing was changed"
    owners_in RP > "$TEMP_DIR/owners" || die 'The RP database does not say who owns the demand history (above). Nothing was changed.'
    if ! grep -qxF 'demand rp' "$TEMP_DIR/owners"; then
        printf 'RP does not own the demand history. There is nothing to save. Next: %s\n' "$(how refresh)"
        return 0
    fi
    keep_demand_records
    found=$(demand_lost_text | rp_sql rp) || die "The RP database did not take the change, or did not answer (above). See the owner: $(how 'tool sql owner')${KEPT:+. The changes are saved in $KEPT}"
    read -r changed runs requests changes <<< "$found"
    [[ $changed == 1 ]] || demand_stays 'The RP database did not change the owner of the demand history. Nothing was changed'
    if ((DRY_RUN)); then
        printf 'DRY-RUN: owner would save and give up %s changes, %s open demand loads and %s requests of users that the App did not get. Nothing was changed.\n' "$changes" "$runs" "$requests"
        return 0
    fi
    printf 'The App did not get %s changes, %s open demand loads and %s requests of users. They are saved in %s: ask the users for them. ' "$changes" "$runs" "$requests" "$KEPT"
    printf 'The owner of the demand history in the RP database is odoo now. Next: %s, then %s\n' "$(how refresh)" "$(how update)"
}
no_pages() {
    local pages
    pages=$(containers api) || die 'Docker does not answer. Nothing was changed.'
    [[ -z $pages ]] || die "The pages of RP are open, and a user can still change $1. Run: $(how 'api stop'). Nothing was changed"
}
cmd_owner() {
    local found changed owner runs waiting refused demand LIMIT=(timeout -k 10 "$CALL_SECONDS")
    lock
    open_deployment
    database_runs || die "The database of the RP service does not run. Nothing was changed. Run: $(how update)"
    if [[ ${ARGS[0]} == demand ]]; then
        if ((AFTER_LOST)); then leave_lost_demand; else give_demand_back; fi
        return 0
    fi
    no_pages 'a forecast'
    found=$(give_back_text | rp_sql rp) || die 'The RP database did not take the change (above). RP keeps the forecasts.'
    read -r changed owner runs waiting refused demand <<< "$found"
    [[ $owner == rp ]] || die "The owner of the forecasts in the RP database is $owner, not rp. Nothing was changed"
    [[ $demand != rp ]] || die "RP owns the demand history too, and it can own it only together with the forecasts. First run: sudo bash rp-cut.sh back --domain demand --project $PROJECT. Nothing was changed"
    [[ $changed == 1 ]] \
        || die "RP has $runs open runs, $waiting rows that wait for the App and $refused rows that the App refused. Each number must be 0. RP keeps the forecasts, and nothing was changed. See: $(how 'tool sql waiting')"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: owner would give the forecasts back to odoo in the RP database. Nothing was changed.\n'
        return 0
    fi
    printf 'The owner of the forecasts in the RP database is odoo now. RP takes no change of a forecast.\n'
}

run_tool() {
    local code=0 LIMIT=(until_end)
    END=$((SECONDS + RP_REFRESH_LIMIT * MINUTE))
    run_once refresh "$@" || code=$?
    [[ $LEFT != before ]] || die 'The command did not start: the container of an earlier run could not be stopped. Correct Docker, then run it again.'
    [[ -z $LEFT ]] || warn 'The container of the command could not be stopped. Correct Docker'
    ((code != TOO_LONG)) || die "The command ran longer than $RP_REFRESH_LIMIT minutes and was stopped"
    return "$code"
}
tool_guard() {
    local action=${ARGS[1]} code=0 more=()
    [[ -z $GUARD_WAIT ]] || more=(--wait "$GUARD_WAIT")
    ((DRY_RUN == 0)) || action=state
    run_tool guard "$action" --database "$RP_SOURCE_DATABASE" --domain "$DOMAIN" "${more[@]}" || code=$?
    ((code == 0)) || die "The guard of the domain $DOMAIN: $action failed with exit $code (above)"
    ((DRY_RUN == 0)) || [[ ${ARGS[1]} == state ]] \
        || printf 'DRY-RUN: tool guard would switch the guard of the domain %s %s. The line above is its state. Nothing was changed.\n' "$DOMAIN" "${ARGS[1]}"
}
tool_comparison() {
    local code=0 more=() tool=comparison
    [[ $DOMAIN != demand ]] || tool='demand-comparison'
    ((ONLY_LAST == 0)) || more=(--last)
    database_runs || die "The database of the RP service does not run. Run: $(how update)"
    run_tool "$tool" "${more[@]}" || code=$?
    if ((code == DIFFERENT)); then
        warn 'RP and the App are not equal, or the App refuses a change (above)'
        exit "$WITH_DIFFERENCE"
    fi
    ((code == 0)) || die "The comparison failed with exit $code (above)"
}
tool_proof() {
    local code=0 file=${ARGS[2]:-} folder=$DEPLOY_DIR/reports more=()
    if [[ ${ARGS[1]} == add ]]; then
        [[ -f $file && -r $file ]] || die "Cannot read $file. The proof did not change."
        if ((DRY_RUN)); then
            printf 'DRY-RUN: tool proof would add %s to %s/%s. Nothing was changed.\n' "$file" "$folder" "$LEDGER"
            return 0
        fi
        LENT=$folder/.proof-result.json
        install -m 0400 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$file" "$LENT"
        more=("/reports/${LENT##*/}")
    elif [[ ! -f $folder/$LEDGER ]]; then
        die 'There is no proof of the forecasts yet: no refresh wrote it.'
    fi
    run_tool proof --ledger "/reports/$LEDGER" "${ARGS[1]}" "${more[@]}" || code=$?
    ((code == 0)) || die "The proof failed with exit $code (above)"
}
tool_gateway() {
    local folder=/run/rp/gateway
    RP_GATEWAY_URL=${RP_GATEWAY_URL:-$GATEWAY}
    find_app_network
    have_image "$RP_REFRESH_IMAGE" || die "The image $RP_REFRESH_IMAGE is not on this server. Run: $(how update)"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: tool gateway would ask %s in the network %s with the saved key and with a wrong key. Nothing was changed.\n' \
            "$RP_GATEWAY_URL" "$APP_NETWORK"
        return 0
    fi
    gateway_key || die "The key of the Gateway is missing. Run: $(make_key)"
    quick docker run --rm --init -i --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
        --network "$APP_NETWORK" --volume "${PROJECT}_gateway:$folder:ro" --entrypoint python "$RP_REFRESH_IMAGE" \
        - gateway-proof "$RP_GATEWAY_URL" "$folder/key" < "$CHECKS" || exit 1
}
day_folder() { install -d -m 0700 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$DEPLOY_DIR/reports/$DAY_FILES"; }
tool_day-file() {
    local name=${ARGS[1]} file=${ARGS[2]} folder=$DEPLOY_DIR/reports/$DAY_FILES
    [[ -r $file && ( -f $file || -d $file ) ]] || die "Cannot read $file. Nothing was changed."
    day_folder
    [[ $name != */* ]] || install -d -m 0700 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$folder/${name%/*}"
    if [[ -d $file ]]; then
        compgen -G "$file/*.json" > /dev/null || die "The folder $file has no JSON file. Nothing was changed."
        rm -rf -- "${folder:?}/$name"
        install -d -m 0700 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$folder/$name"
        install -m 0400 -o "$IMAGE_UID" -g "$IMAGE_UID" -t "$folder/$name" -- "$file"/*.json
        printf '/reports/%s/%s\n' "$DAY_FILES" "$name"
        return 0
    fi
    install -m 0400 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$file" "$folder/$name"
    printf '/reports/%s/%s\n' "$DAY_FILES" "$name"
}
tool_rights() {
    local code=0 file=${ARGS[1]}
    [[ -f $file && -r $file ]] || die "Cannot read $file. Nothing was compared."
    database_runs || die "The database of the RP service does not run. Run: $(how update)"
    day_folder
    LENT=$DEPLOY_DIR/reports/.rights-odoo.json
    install -m 0400 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$file" "$LENT"
    run_tool page-rights --odoo "/reports/${LENT##*/}" --report "/reports/$DAY_FILES/rights.json" || code=$?
    ((code == 0 || code == WITH_DIFFERENCE)) || die "The comparison of the rights failed with exit $code (above)"
    exit "$code"
}
day_writes() {
    local word
    for word in "${WORDS[@]}"; do
        [[ $word != --ap* || --apply != "$word"* ]] || return 0
    done
    return 1
}
tool_typed-plans() {
    local file code=0 LIMIT=(timeout -k 10 "$PLANS_SECONDS")
    database_runs || die "The database of the RP service does not run. Run: $(how update). No file was written."
    day_folder
    file=/reports/$DAY_FILES/typed-plans-$(date '+%Y%m%d-%H%M%S-%3N').jsonl.gz
    run_once --entrypoint python refresh -c "$(< "$CHECKS")" typed-plans "$file" "${ARGS[@]:1}" || code=$?
    [[ -z $LEFT ]] || warn 'The container of the command could not be stopped. Correct Docker'
    ((code == 0)) || die "The values that users typed in the MVPs of RP are in no file (above, exit $code)"
}
tool_day() {
    local code=0 started reason stays='The day did not start.' minutes=$RP_REFRESH_LIMIT RECORD=last-day LIMIT=(until_end)
    worker_on || die "RP_WORKER is off, and a day needs the Gateway of the App. Put RP_WORKER=on into a file and run $(how update) --config FILE. $stays"
    gateway_key || die "The key of the Gateway is missing. Run: $(make_key). $stays"
    database_runs || die "The database of the RP service does not run. Run: $(how update). $stays"
    if day_writes; then
        [[ ${WORDS[0]} != go || -z $RP_REFRESH_WITHOUT ]] || die "RP_REFRESH_WITHOUT=$RP_REFRESH_WITHOUT leaves page sets out, and a day needs all of them. Put RP_REFRESH_WITHOUT= into a file and run $(how update) --config FILE. $stays"
        started=$(now) minutes=$((2 * RP_REFRESH_LIMIT + DAY_REST))
        hold_loads "$started" "$stays"
        END=$((SECONDS + minutes * MINUTE))
        drop_unfinished
        reason=$(disk_problem "$DEPLOY_DIR")
        [[ ${WORDS[0]} != go || -z $reason ]] || die "$reason. $stays Free some space, or change RP_FREE_DISK"
    fi
    END=$((SECONDS + minutes * MINUTE))
    run_once day "${WORDS[@]}" || code=$?
    [[ $LEFT != before ]] || die "The container of an earlier run could not be stopped. Correct Docker. $stays"
    [[ -z $LEFT ]] || warn 'The container of the day could not be stopped. Correct Docker'
    ((code != TOO_LONG)) || die "The day ran longer than $minutes minutes and was stopped. The same command goes on"
    exit "$code"
}
adapter_setting() { quick docker inspect --type container --format "$2" "$1"; }
try_targets() {
    local host=$1 image user words config more=()
    image=$(adapter_setting "$host" '{{.Config.Image}}') && user=$(adapter_setting "$host" '{{.Config.User}}') && words=$(adapter_setting "$host" '{{range .Args}}{{println .}}{{end}}') || return 1
    config=$(sed -n '/^--config$/{n;p;}; s/^--config=//p' <<< "$words" | head -n 1)
    adapter_setting "$host" '{{range .Config.Env}}{{println .}}{{end}}' | grep -E '^ISS_' | grep -v "^$TARGETS_SETTING=" > "$TEMP_DIR/adapter.env" || return 1
    [[ -z $user ]] || more=(--user "$user")
    quick docker run --rm --init -i --pull never --network none --read-only --cap-drop ALL --security-opt no-new-privileges "${more[@]}" \
        --volumes-from "$host:ro" --env-file "$TEMP_DIR/adapter.env" --env "$TARGETS_SETTING=$2" --entrypoint python "$image" - targets-try "$config" < "$CHECKS"
}
tool_targets() {
    local day=${ARGS[1]} code=0 host=${RP_ADAPTER_URL#http://} wanted file
    need_adapter
    wanted=$(quick docker run --rm --init -i --pull never --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
        --entrypoint python "$RP_REFRESH_IMAGE" - day-targets "$day" < "$CHECKS") || die "The release ${RP_COMMIT:0:12} does not say what RP writes from the day $day on (above). Nothing was changed"
    if [[ ${ARGS[2]:-} == check ]]; then
        [[ $SAVED_KEY == key ]] || die "RP does not use its key of the Oracle adapter now, because an update held it back. Run: $(how adapter-key)"
        quick docker run --rm --init -i --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
            --network "$APP_NETWORK" --volume "${PROJECT}_adapter:$KEY_FOLDER:ro" --entrypoint python "$RP_REFRESH_IMAGE" \
            - targets-proof "$RP_ADAPTER_URL" "$KEY_FOLDER/$SAVED_KEY" "$wanted" < "$CHECKS" || code=$?
        ((code == 0)) || printf 'Write the list with: %s. Then start the adapter with it.\n' "$(how "tool targets $day")" >&2
        exit "$code"
    fi
    host=${host%%:*}
    file=$(adapter_place) || die "$file. Nothing was changed"
    file=${file%.key}.targets
    try_targets "$host" "$wanted" || die 'The adapter does not take this list (above). Nothing was changed.'
    if ((DRY_RUN)); then
        printf 'DRY-RUN: tool targets would write this line into %s. Nothing was changed.\n%s=%s\n' "$file" "$TARGETS_SETTING" "$wanted"
        return 0
    fi
    printf '%s=%s\n' "$TARGETS_SETTING" "$wanted" > "$TEMP_DIR/targets"
    install -m 0644 -- "$TEMP_DIR/targets" "$file.new" && mv -f -- "$file.new" "$file" || die "The file $file was not written. Nothing was changed"
    printf 'The list is in %s. Next: make the container %s again with one option more, --env-file %s, and then run: %s\n' "$file" "$host" "$file" "$(how "tool targets $day check")"
}
need_adapter() {
    adapter_on || die "RP_ADAPTER_URL is empty: RP does not use the Oracle adapter. Put RP_ADAPTER_URL=$ADAPTER into a file and run $(how update) --config FILE"
    find_app_network
    have_image "$RP_REFRESH_IMAGE" || die "The image $RP_REFRESH_IMAGE is not on this server. Run: $(how update)"
    SAVED_KEY=$(adapter_key_name) || die "The key of the Oracle adapter is missing. Run: $(how adapter-key)"
}
tool_adapter() {
    need_adapter
    if ((DRY_RUN)); then
        printf 'DRY-RUN: tool adapter would ask %s in the network %s with the saved key%s. Nothing was changed.\n' "$RP_ADAPTER_URL" "$APP_NETWORK" \
            "$([[ -z ${ARGS[1]:-} ]] || printf ', and then open Oracle one time')"
        return 0
    fi
    adapter_proof "$SAVED_KEY" "${ARGS[@]:1}" || exit 1
}
tool_demand-source() {
    local code=0 of=${ARGS[1]} folder=$DEPLOY_DIR/reports more=()
    need_adapter
    database_runs || die "The database of the RP service does not run. Run: $(how update)"
    python3 "$CHECKS" queries "$of" "$RP_ORACLE_QUERIES" > "$TEMP_DIR/queries.json" || die 'The release does not approve these queries (above). Nothing was changed.'
    if ((DRY_RUN)); then
        printf 'DRY-RUN: tool demand-source would approve the database %s and these queries for the demand loads of %s: %s. Nothing was changed.\n' \
            "$DATABASE" "$of" "$(< "$TEMP_DIR/queries.json")"
        return 0
    fi
    adapter_proof "$SAVED_KEY" || die 'The adapter does not have the approved queries (above). Nothing was changed.'
    LENT=$folder/.demand-queries.json
    install -m 0400 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$TEMP_DIR/queries.json" "$LENT"
    [[ -z $OLDER ]] || more=(--version "$OLDER")
    run_tool demand-load --user "$PERSON" source --demand-of "$of" --database "$DATABASE" --queries "/reports/${LENT##*/}" "${more[@]}" || code=$?
    ((code == 0)) || die "RP did not take the approval: exit $code (above)"
}
cmd_tool() {
    case ${ARGS[0]} in
        sql)
            open_deployment
            ask "${ARGS[1]}" || die "The RP database did not answer the question ${ARGS[1]} (above)"
            return 0 ;;
        gateway)
            open_deployment
            tool_gateway
            return 0 ;;
        adapter)
            open_deployment
            tool_adapter
            return 0 ;;
        targets)
            [[ ${ARGS[2]:-} == check ]] || lock
            open_deployment
            tool_targets
            return 0 ;;
    esac
    lock
    open_deployment
    "tool_${ARGS[0]}"
}

adapter_answer() {
    local id text name code=0
    if ! name=$(adapter_key_name); then
        printf 'The key is missing. Run: %s' "$(how adapter-key)"
        return 1
    fi
    id=$(containers worker) || id=''
    if [[ -z $id || $id == *$'\n'* ]]; then
        printf 'The worker does not run'
        return 1
    fi
    text=$(quick docker exec -i "$id" python - adapter-proof "$RP_ADAPTER_URL" "$KEY_FOLDER/$name" "$RP_ORACLE_QUERIES" 2>&1 < "$CHECKS") || code=$?
    ((code == 0)) || text=${text##*$'\n'}
    printf '%s' "${text#ERROR: }"
    return "$code"
}
follow_adapter() {
    local move
    move=$1/$(adapter_key_name) || return 0
    [[ $move == "$UNAPPROVED/key" || $move == "0/$HELD_KEY" ]] && open_lock || return 0
    if had_adapter && grep -qxF -- "RP_ORACLE_QUERIES=$RP_ORACLE_QUERIES" "$DEPLOY_DIR/release.env"; then
        move_adapter_key "$1" || warn 'The key of the Oracle adapter did not move. The next run of alarms tries again'
    fi
    exec 9>&-
}
container_state() {
    local id state=missing
    id=$(containers "$1" --all) || return 1
    id=${id%%$'\n'*}
    [[ -z $id ]] || state=$(quick docker inspect --format '{{.State.Status}}' "$id") || return 1
    [[ $state == running ]] || flock -n "$(lock_file "$PROJECT")" true || state=busy
    printf '%s %s' "$state" "$id"
}
cmd_alarms() {
    local file=$DEPLOY_DIR/reports/alarms.json name found state=off since text code=0 more=()
    open_deployment
    exec 8> "$(lock_file "$PROJECT-alarms")"
    flock -w 60 8 || busy 'Another command reads the alarms.'
    : > "$TEMP_DIR/worker.log"
    : > "$TEMP_DIR/kit"
    printf 'null\n' | tee "$TEMP_DIR/comparison" > "$TEMP_DIR/demand"
    if worker_on; then
        since=$(python3 "$CHECKS" alarms-since "$file")
        [[ -z $since ]] || more=(--since "$since")
        if on changes || on jobs || on timed || on wom_people; then more+=(--until "$(date -u '+%Y-%m-%dT%H:%M:%S.%NZ')"); fi
        for name in "${BACKGROUND[@]}"; do
            if ! on "$name"; then
                printf '%s \n' "${name^^}" >> "$TEMP_DIR/kit"
                continue
            fi
            found=$(container_state "$name") || die 'Docker does not answer. The alarms were not read.'
            [[ -z ${found#* } ]] || quick docker logs --timestamps "${more[@]}" "${found#* }" >> "$TEMP_DIR/worker.log" 2>&1 \
                || die "The log of the $name cannot be read. The alarms were not read."
            found=${found%% *}
            case $name/$found in
                worker/*) state=$found ;;
                */busy) ;;
                */running) printf '%s \n' "${name^^}" >> "$TEMP_DIR/kit" ;;
                *) printf '%s The container %s does not run (%s).\n' "${name^^}" "$name" "$found" >> "$TEMP_DIR/kit" ;;
            esac
        done
        if ! adapter_on; then
            printf 'ADAPTER \n' >> "$TEMP_DIR/kit"
        elif [[ $state == running ]]; then
            text=$(adapter_answer) || code=$?
            ((DRY_RUN)) || follow_adapter "$code"
            ((code)) || text=''
            printf 'ADAPTER %s\n' "${text//$'\n'/ }" >> "$TEMP_DIR/kit"
        fi
        ask comparison > "$TEMP_DIR/comparison" || printf 'null\n' > "$TEMP_DIR/comparison"
        ask demand-comparison > "$TEMP_DIR/demand" || printf 'null\n' > "$TEMP_DIR/demand"
    fi
    python3 "$CHECKS" alarms "$file" "$TEMP_DIR/alarms.json" "$state" "$TEMP_DIR/worker.log" "$TEMP_DIR/comparison" "$TEMP_DIR/kit" "$TEMP_DIR/demand"
    if ((DRY_RUN)); then
        printf 'DRY-RUN: alarms would write the result to %s. Nothing was changed.\n' "$file"
        return 0
    fi
    install -m 0644 -- "$TEMP_DIR/alarms.json" "$DEPLOY_DIR/reports/.alarms.new"
    mv -f -- "$DEPLOY_DIR/reports/.alarms.new" "$file"
}

record_text() {
    local result started ended good
    [[ -f $DEPLOY_DIR/$RECORD ]] || { printf 'none yet'; return 0; }
    result=$(last RESULT) started=$(last STARTED) ended=$(last ENDED) good=$(last GOOD)
    if [[ $result != running ]]; then
        printf '%s, %s to %s' "$result" "$started" "$ended"
    elif flock -n "$(lock_file "$PROJECT")" true; then
        printf 'stopped before its end, started %s' "$started"
    else
        printf 'runs since %s' "$started"
    fi
    [[ $result == "done" ]] || printf '; the last good one ended %s' "${good:-never}"
}
backup_text() {
    local RECORD=last-backup count
    record_text
    count=$(backup_names | grep -c . || true)
    ((count == 0)) || printf '; files in %s: %s' "$DEPLOY_DIR/$BACKUPS" "$count"
}
restore_text() {
    local RECORD=last-restore
    record_text
    printf '; file %s' "$(last FILE)"
}
timer_text() {
    if [[ $1 == "${TIMERS[0]}" ]] && refresh_off; then
        printf 'off by choice (%s)' "$(if has_systemd; then systemctl is-active "$1" 2> /dev/null || true; else echo 'systemd does not run here'; fi)"
        return 0
    fi
    has_systemd || { printf 'systemd does not run here'; return 0; }
    printf '%s, next run %s' "$(systemctl is-active "$1" 2> /dev/null || true)" \
        "$(systemctl show -p NextElapseUSecRealtime --value "$1" 2> /dev/null || true)"
}
worker_text() {
    local found=''
    on "$1" || { printf 'off'; return 0; }
    found=$(life "$1") || found=''
    case $found in
        'running '*) printf 'on, running since %s' "${found#* }" ;;
        '') printf 'on, and its container is missing. Run: %s' "$(how update)" ;;
        *) printf 'on, and its container does not run (%s)' "${found%% *}" ;;
    esac
}
adapter_text() {
    local text
    adapter_on || { printf 'off'; return 0; }
    if ! text=$(adapter_answer); then
        printf 'set, and RP cannot use it. %s' "$text"
    elif [[ $(adapter_key_name) == "$HELD_KEY" ]]; then
        printf 'set, answers again, and RP does not use it yet. %s The timer of the alarms gives RP its key back, or run: %s' "$text" "$(how adapter-key)"
    else
        printf 'set, answers. %s' "$text"
    fi
}
background_memory() {
    local name size
    for name in "${BACKGROUND[@]}"; do
        size=$(memory_of "$name")
        ! on "$name" || printf ', %s %s' "$name" "${!size}"
    done
}
cmd_status() {
    local keys=$DEPLOY_DIR/keys/jwks.json code key timer reason pages
    open_deployment
    printf 'Release:  commit %s\n' "$RP_COMMIT"
    for key in RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE RP_WEB_IMAGE; do
        printf '          %s\n' "$(sed -n "s/^$key=//p" "$DEPLOY_DIR/compose.env")"
    done
    printf 'Address:  https://%s%s/ through 127.0.0.1:%s (%s)\n' "$RP_HOST" "$RP_PREFIX" "$RP_PORT" \
        "$(if route_listed; then echo 'the route is in the table of https.sh'; else echo 'no route in the table of https.sh'; fi)"
    code=$(answer)
    printf 'Answer:   %s (%s)\n' "$code" "$(if [[ $code == 401 ]]; then echo 'correct for a request without a sign-in'; else echo 'expected 401'; fi)"
    if database_runs && pages=$(containers api) && [[ -z $pages ]]; then
        printf 'Pages:    away. To bring them back: %s\n' "$(how 'api start')"
    fi
    printf 'Hub:      %s\n' "$RP_ISSUER"
    if [[ -f $keys ]]; then
        printf 'Keys:     %s, read %s\n' "$(python3 "$CHECKS" keys "$keys" 2> /dev/null || echo 'not valid')" "$(date -r "$keys" '+%Y-%m-%d %H:%M:%S %z')"
    else
        printf 'Keys:     none: nobody can sign in\n'
    fi
    printf 'Users:    %s may sign in\n' "$(user_count)"
    name_other_list
    printf 'Worker:   %s\n' "$(worker_text worker)"
    printf 'Gateway key: %s\n' "$(if gateway_key; then echo there; else echo missing; fi)"
    printf 'Adapter:  %s\n' "$(adapter_text)"
    printf 'Changes:  %s\n' "$(worker_text changes)"
    printf 'Jobs:     %s\n' "$(worker_text jobs)"
    printf 'Timed:    %s\n' "$(worker_text timed)"
    printf 'People:   %s\n' "$(worker_text wom_people)"
    printf 'WOM:      %s\n' "${RP_WOM_ENDPOINT:-no address}"
    printf 'WOM key:  %s\n' "$(if wom_key; then echo there; else echo missing; fi)"
    printf 'Numbers:  POWER %s, batches %s\n' "${RP_POWER_RANGE:-not set}" "${RP_BATCH_RANGE:-not set}"
    if alarms_on || [[ -f $DEPLOY_DIR/reports/alarms.json ]]; then
        printf 'Alarms:   %s\n' "$(python3 "$CHECKS" alarms-text "$DEPLOY_DIR/reports/alarms.json")"
    fi
    printf 'Source:   database %s of the App in %s, company %s\n' "$RP_SOURCE_DATABASE" "$RP_APP_DIR" "$RP_COMPANY"
    printf 'Refresh:  %s\n' "$(record_text)"
    show_left_out
    printf 'Backup:   %s\n' "$(backup_text)"
    [[ ! -f $DEPLOY_DIR/last-restore ]] || printf 'Restore:  %s\n' "$(restore_text)"
    for timer in "${TIMERS[@]}"; do printf 'Timer:    %s: %s\n' "$timer" "$(timer_text "$timer")"; done
    backup_on || printf 'Timer:    %s: off, the default\n' "$PROJECT-backup.timer"
    alarms_on || printf 'Timer:    %s: off, the default\n' "$PROJECT-alarms.timer"
    printf 'Memory:   db %s, api %s, web %s, migrate %s, refresh %s%s\n' "$RP_DB_MEMORY" "$RP_API_MEMORY" "$RP_WEB_MEMORY" \
        "$RP_MIGRATE_MEMORY" "$RP_REFRESH_MEMORY" "$(background_memory)"
    name_low_limit
    name_long_refresh 'The last refresh' "$(last USED)"
    reason=$(disk_problem "$DEPLOY_DIR")
    printf 'Disk:     %s\n' "${reason:-more than $RP_FREE_DISK free}"
    compose ps --all < /dev/null
}

cmd_stop() {
    local ids=()
    lock
    is_ours || die "There is no RP service in $DEPLOY_DIR"
    mapfile -t ids < <(project_items ps --quiet)
    if ((DRY_RUN)); then
        printf 'DRY-RUN: stop would stop %s containers and the timers %s. Nothing was changed.\n' "${#ids[@]}" "${TIMERS[*]}"
        return 0
    fi
    stop_timers
    stop_worker || die 'The worker could not be stopped, and the other containers still run. Correct Docker, then run stop again.'
    ((${#ids[@]} == 0)) || docker stop "${ids[@]}" > /dev/null
    printf 'The RP service is stopped. To start it: %s\n' "$(how update)"
}

cmd_uninstall() {
    local ids=() networks=() volumes=() images=() file image kept safe=''
    lock
    is_ours || die "There is no RP service in $DEPLOY_DIR"
    mapfile -t ids < <(project_items ps --all --quiet)
    mapfile -t networks < <(project_items network ls --quiet)
    ((PURGE == 0)) || mapfile -t volumes < <(project_items volume ls --quiet)
    [[ ! -f $DEPLOY_DIR/images ]] || mapfile -t images < "$DEPLOY_DIR/images"
    kept="The data volumes, the archives, the user list and the settings stay in Docker and in $DEPLOY_DIR."
    ((PURGE == 0)) || kept="It also removes ${#volumes[@]} data volumes, the archives, the user list, the settings and the images of this service."
    ! has_backups || safe=" The backups stay in $DEPLOY_DIR/$BACKUPS."
    if ((DRY_RUN)); then
        printf 'DRY-RUN: uninstall would remove %s containers, %s networks, the timers and the program files. %s%s Nothing was changed.\n' \
            "${#ids[@]}" "${#networks[@]}" "$kept" "$safe"
        return 0
    fi
    [[ $CONFIRM == "$PROJECT" ]] || usage_error "uninstall needs --confirm $PROJECT. Nothing was changed"
    if [[ -f $DEPLOY_DIR/rp-service.env ]]; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    stop_timers
    ! has_systemd || systemctl clean --what=state "${TIMERS[0]}" "${TIMERS[@]:2}" 2> /dev/null || true
    for file in "${UNITS[@]}"; do rm -f -- "${UNIT_DIR:?}/${file:?}"; done
    if has_systemd; then
        systemctl daemon-reload
        systemctl reset-failed "${UNITS[@]}" 2> /dev/null || true
    fi
    stop_worker || die 'The worker could not be stopped, and the other containers still run. Correct Docker, then run uninstall again.'
    if ((${#ids[@]})); then
        docker stop "${ids[@]}" > /dev/null
        docker rm --force "${ids[@]}" > /dev/null
    fi
    ((${#networks[@]} == 0)) || docker network rm "${networks[@]}" > /dev/null
    if ((PURGE)); then
        ((${#volumes[@]} == 0)) || docker volume rm "${volumes[@]}" > /dev/null
        for image in "${images[@]}"; do
            ! have_image "$image" || neighbour_has "$image" || docker image rm "$image" > /dev/null 2>&1 || warn "The image $image stays"
        done
        rm -rf -- "${DEPLOY_DIR:?}/archives" "${DEPLOY_DIR:?}/reports" "${DEPLOY_DIR:?}/${BACKUPS:?}/.new"
        for file in subjects last-refresh last-restore last-day images rp-service.env "$CHOICE" "$BACKUP_CHOICE" "$ALARMS_CHOICE"; do
            rm -f -- "${DEPLOY_DIR:?}/${file:?}"
        done
        rmdir -- "$DEPLOY_DIR/$BACKUPS" 2> /dev/null || true
        [[ -e $DEPLOY_DIR/$BACKUPS ]] || rm -f -- "${DEPLOY_DIR:?}/last-backup" "${DEPLOY_DIR:?}/${IDENTITY:?}"
    fi
    for file in "${GENERATION[@]}"; do
        [[ $file == rp-service.env ]] || rm -f -- "${DEPLOY_DIR:?}/${file:?}"
    done
    rm -rf -- "${DEPLOY_DIR:?}/${LAST_GOOD:?}" "${DEPLOY_DIR:?}/.stage" "${DEPLOY_DIR:?}/.restore" "${DEPLOY_DIR:?}/keys"
    rmdir -- "$DEPLOY_DIR" 2> /dev/null || true
    printf 'Removed the RP service. %s%s\n' "$(if ((PURGE)); then echo 'Its data is removed too.'; else printf '%s' "$kept"; fi)" "$safe"
    ! route_listed || printf 'Next: remove the line of %s%s/ from %s, then run: sudo bash https.sh apply\n' "$RP_HOST" "$RP_PREFIX" "$ROUTES_FILE"
    printf 'Next: remove the client rp from perodua_client_stable.oidc_clients of the hub\n'
}

COMMAND=${1:-}
[[ -n $COMMAND ]] || { usage >&2; exit 2; }
shift
case $COMMAND in -h|--help|help) usage; exit 0 ;; esac
while (($#)); do
    case $1 in
        --config|--release|--confirm|--project|--dir|--unit-dir|--domain|--wait|--user|--database|--version)
            (($# >= 2)) || usage_error "Missing value for $1"
            case $1 in
                --config) CONFIG=$2 ;;
                --release) RELEASE_FILE=$2 ;;
                --confirm) CONFIRM=$2 ;;
                --project) PROJECT=$2 ;;
                --dir) DEPLOY_DIR=${2:-.} ;;
                --unit-dir) UNIT_DIR=$2 ;;
                --domain) DOMAIN=$2 ;;
                --wait) GUARD_WAIT=$2 ;;
                --user) PERSON=$2 ;;
                --database) DATABASE=$2 ;;
                --version) OLDER=$2 ;;
            esac
            GIVEN+=("$1")
            shift 2 ;;
        --purge) PURGE=1; GIVEN+=("$1"); shift ;;
        --dry-run) DRY_RUN=1; GIVEN+=("$1"); shift ;;
        --timer) TIMER=1; GIVEN+=("$1"); shift ;;
        --no-calculate) NO_CALCULATE=1; GIVEN+=("$1"); shift ;;
        --with-roll-lock) WITH_ROLL_LOCK=1; GIVEN+=("$1"); shift ;;
        --all) ALL_SETS=1; GIVEN+=("$1"); shift ;;
        --last) ONLY_LAST=1; GIVEN+=("$1"); shift ;;
        --after-lost) AFTER_LOST=1; GIVEN+=("$1"); shift ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        --) shift; WORDS=("$@"); GIVEN+=(--); break ;;
        -*) usage_error "Unknown option: $1" ;;
        *) ARGS+=("$1"); shift ;;
    esac
done
case ${KIT_NON_INTERACTIVE:-} in
    ''|0) ;;
    1) NON_INTERACTIVE=1 ;;
    *) usage_error 'KIT_NON_INTERACTIVE must be 1 (never ask) or 0 (ask on a terminal).' ;;
esac
((NON_INTERACTIVE == 0)) || export KIT_NON_INTERACTIVE=1
case ${KIT_NO_PULL:-} in
    ''|0) ;;
    1) NO_PULL=1 ;;
    *) usage_error 'KIT_NO_PULL must be 1 (never pull) or 0 (pull a missing image).' ;;
esac
allowed() {
    local option
    for option in "${GIVEN[@]}"; do
        [[ " --project --dir --unit-dir $* " == *" $option "* ]] || usage_error "$option does not belong to $COMMAND"
    done
}
case $COMMAND in
    install|update) allowed --config --release --dry-run ;;
    refresh) allowed --dry-run --timer --with-roll-lock --no-calculate --all ;;
    backup) allowed --dry-run --timer --with-roll-lock ;;
    keys|stop|allow|timer|restore|gateway-key|adapter-key|wom-key|background|alarms|api) allowed --dry-run ;;
    owner) allowed --dry-run --after-lost ;;
    tool)
        case ${ARGS[0]:-} in
            guard) allowed --domain --wait --dry-run ;;
            comparison) allowed --domain --last ;;
            proof) allowed --dry-run ;;
            sql) allowed ;;
            gateway|adapter) allowed --dry-run ;;
            demand-source) allowed --user --database --version --dry-run ;;
            targets) allowed --dry-run ;;
            rights|day-file|typed-plans) allowed ;;
            day) allowed --with-roll-lock -- ;;
            *) usage_error 'tool needs guard, comparison, proof, sql, gateway, adapter, demand-source, targets, rights, day-file, typed-plans or day' ;;
        esac ;;
    status) allowed ;;
    hub-entry) allowed --config ;;
    uninstall) allowed --confirm --purge --dry-run ;;
    *) usage_error "Unknown command: $COMMAND" ;;
esac
if [[ $COMMAND == allow ]]; then
    ((${#ARGS[@]} == 1)) || usage_error 'allow needs one file with the numbers of the users'
elif [[ $COMMAND == restore ]]; then
    ((${#ARGS[@]} == 1)) || usage_error 'restore needs one file of the command backup'
elif [[ $COMMAND == timer ]]; then
    [[ ${#ARGS[@]} -le 2 && ${ARGS[0]:-} =~ ^(on|off)$ && ${ARGS[1]:-refresh} =~ ^(refresh|backup|alarms)$ ]] \
        || usage_error 'timer needs on or off, and then refresh (the default), backup or alarms'
elif [[ $COMMAND == api ]]; then
    [[ ${ARGS[*]} =~ ^(stop|start)$ ]] || usage_error 'api needs stop or start'
elif [[ $COMMAND == background ]]; then
    [[ ${ARGS[*]} =~ ^(on|off)(\ (changes|jobs|timed|wom_people))+$ ]] || usage_error 'background needs on or off, and then one or more of changes, jobs, timed and wom_people'
elif [[ $COMMAND == owner ]]; then
    [[ ${ARGS[*]} == 'forecast odoo' || ${ARGS[*]} == 'demand odoo' ]] \
        || usage_error 'owner only gives the domain forecast or demand back: owner forecast odoo, or owner demand odoo. The owner rp comes from the App with the next refresh, and seasons has its own way back'
    ((AFTER_LOST == 0)) || [[ ${ARGS[0]} == demand ]] || usage_error '--after-lost belongs to owner demand odoo'
elif [[ $COMMAND == tool ]]; then
    case ${ARGS[*]} in
        'guard on'|'guard off'|'guard state')
            [[ $DOMAIN =~ ^(forecast|seasons|demand)$ ]] || usage_error 'tool guard needs --domain forecast, seasons or demand'
            [[ -z $GUARD_WAIT || $GUARD_WAIT =~ ^[1-9][0-9]{0,2}$ ]] || usage_error '--wait must be a number of seconds, 1-999' ;;
        'demand-source hq'|'demand-source rppc')
            [[ $PERSON =~ ^[1-9][0-9]{0,11}$ ]] || usage_error 'tool demand-source needs --user with the number of an Odoo user'
            [[ $DATABASE =~ ^[A-Za-z][A-Za-z0-9_.$#-]{0,63}$ ]] || usage_error 'tool demand-source needs --database with the name that tool adapter oracle shows'
            [[ -z $OLDER || $OLDER =~ ^[1-9][0-9]{0,8}$ ]] || usage_error '--version must be a number' ;;
        comparison) [[ -z $DOMAIN || $DOMAIN == demand ]] || usage_error 'tool comparison compares the forecasts, and with --domain demand the demand history' ;;
        gateway|adapter|'adapter oracle'|'proof show'|'sql runs'|'sql waiting'|'sql owner'|'sql number'|'sql demand') ;;
        'proof add '?*) ((${#ARGS[@]} == 3)) || usage_error 'tool proof add needs one file' ;;
        'targets '?*)
            [[ ${#ARGS[@]} -le 3 && ${ARGS[1]} =~ ^[A-Z][A-Z0-9]{1,3}$ && ${ARGS[2]:-check} == check ]] || usage_error 'tool targets needs one owner day such as B1, and then check or nothing'
            ((DRY_RUN == 0)) || [[ -z ${ARGS[2]:-} ]] || usage_error 'tool targets DAY check changes nothing: leave out --dry-run' ;;
        'rights '?*) ((${#ARGS[@]} == 2)) || usage_error 'tool rights needs one file' ;;
        'day-file '?*) [[ ${#ARGS[@]} -eq 3 && ${ARGS[1]} =~ ^[A-Za-z0-9][A-Za-z0-9._+-]*(/[A-Za-z0-9][A-Za-z0-9._+-]*)?$ ]] || usage_error 'tool day-file needs a name such as rights.json, and one file' ;;
        typed-plans|'typed-plans '?*) [[ ${#ARGS[@]} -le 2 && ${ARGS[1]:-0} =~ ^[0-9a-f]+$ ]] || usage_error 'tool typed-plans takes nothing, or the digest of an earlier file' ;;
        day) [[ ${WORDS[0]:-} =~ ^(days|check|go|back|abort|status|open)$ ]] || usage_error 'tool day needs -- and then days, check, go, back, abort, status or open' ;;
        *) usage_error 'tool needs one of these: guard on|off|state, comparison, proof show, proof add FILE, sql runs|waiting|owner|number|demand, gateway, adapter [oracle], demand-source hq|rppc, targets DAY [check], rights FILE, day-file NAME FILE, typed-plans [DIGEST], day -- COMMAND' ;;
    esac
else
    ((${#ARGS[@]} == 0)) || usage_error "Unknown argument: ${ARGS[0]}"
fi
((TIMER + WITH_ROLL_LOCK < 2)) || usage_error '--timer and --with-roll-lock do not go together'
choose_project
for name in "$DEPLOY_DIR" "$UNIT_DIR"; do
    [[ $name =~ ^/[A-Za-z0-9._/-]+$ && ! -L ${name%/} ]] || usage_error "$name must be an absolute path of letters, digits and . _ - /, and not a symbolic link"
done
DEPLOY_DIR=$(realpath -m -- "$DEPLOY_DIR") UNIT_DIR=$(realpath -m -- "$UNIT_DIR")
[[ $DEPLOY_DIR == /*/* && $UNIT_DIR != / ]] || usage_error '--dir must be a folder below another folder, such as /opt/perodua-rp'
if [[ -r $DEPLOY_DIR/$IDENTITY && $(folder_project) != "$PROJECT" ]]; then
    usage_error "The folder $DEPLOY_DIR belongs to the project $(folder_project), not to $PROJECT: give the --project and the --dir of one service"
fi
choose_units
[[ $WAIT_SECONDS =~ ^[0-9]{1,4}$ && $UP_SECONDS =~ ^[0-9]{1,4}$ && $TIMER_WAIT =~ ^[0-9]{1,4}$ ]] \
    || usage_error 'PERODUA_RP_WAIT, PERODUA_RP_UP and PERODUA_RP_TIMER_WAIT must be a number of seconds'
[[ $STEADY_SECONDS =~ ^[0-9]{1,3}$ ]] || usage_error 'PERODUA_RP_STEADY must be a number of seconds'
[[ $MINUTE =~ ^[1-9][0-9]{0,3}$ && $CALL_SECONDS =~ ^[1-9][0-9]{0,3}$ ]] \
    || usage_error 'PERODUA_RP_MINUTE and PERODUA_RP_CALL must be a number of seconds, 1 or more'
CHECKS=$SOURCE_DIR/checks.py
[[ -f $CHECKS ]] || CHECKS=$SCRIPT_DIR/checks.py
command -v python3 > /dev/null || die 'python3 is required: sudo apt-get install python3'
if [[ $COMMAND == hub-entry ]]; then
    cmd_hub_entry
    exit 0
fi
[[ $EUID -eq 0 ]] || die 'Run with sudo or as root.'
if ! command -v docker > /dev/null || ! quick docker compose version > /dev/null 2>&1; then
    die 'Docker with the Compose plugin is required: sudo bash install-dependencies.sh --role app'
fi
command -v curl > /dev/null || die 'curl is required: sudo apt-get install curl'
TEMP_DIR=$(mktemp -d)
case $COMMAND in
    install|update) cmd_deploy ;;
    status) cmd_status ;;
    refresh) cmd_refresh ;;
    backup) cmd_backup ;;
    restore) cmd_restore ;;
    timer) cmd_timer ;;
    keys) cmd_keys ;;
    allow) cmd_allow ;;
    gateway-key) cmd_gateway_key ;;
    adapter-key) cmd_adapter_key ;;
    wom-key) cmd_wom_key ;;
    background) cmd_background ;;
    alarms) cmd_alarms ;;
    api) cmd_api ;;
    owner) cmd_owner ;;
    tool) cmd_tool ;;
    stop) cmd_stop ;;
    uninstall) cmd_uninstall ;;
esac
