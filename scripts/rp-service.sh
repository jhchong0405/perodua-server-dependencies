#!/usr/bin/env bash
set +x
set -Eeuo pipefail
export LC_ALL=C
umask 077
for name in "${!RP_@}"; do unset "$name"; done

SCRIPT_PATH=$(realpath -- "${BASH_SOURCE[0]}")
SCRIPT_DIR=${SCRIPT_PATH%/*}
SOURCE_DIR=$SCRIPT_DIR/rp-service
PROJECT=perodua-rp
DEPLOY_DIR=/opt/perodua-rp
UNIT_DIR=/etc/systemd/system
ROUTES_FILE=/etc/perodua-https/routes.conf
ROLL_LOCKS=(/root/grey-oracle.lock /root/uat.lock)
IDENTITY=.rp-service
LAST_GOOD=.last-good
IMAGE_UID=10001
PLATFORM=linux/amd64
PULL_SECONDS=900
WAIT_SECONDS=${PERODUA_RP_WAIT:-180}
UP_SECONDS=${PERODUA_RP_UP:-900}
LIMIT=()
WITHOUT_REPORT=4 TOO_LONG=124 NO_ANSWER=2
MINUTE=${PERODUA_RP_MINUTE:-60} CALL_SECONDS=${PERODUA_RP_CALL:-90} END=0 LAST_STEP='' LEFT=''
TIMER_WAIT=${PERODUA_RP_TIMER_WAIT:-900} TIMER_FRESH=10800 TIMER_AGAIN=2
UNFINISHED="SELECT format('DROP DATABASE %I', datname) FROM pg_database WHERE datconnlimit = -2 AND datname IN ('rp_scratch', 'rp_next', 'rp_retired') \\gexec"
NOBODY=999999999999
API=/uiux/api
SETTINGS=(RP_HOST RP_PREFIX RP_PORT RP_ISSUER RP_HUB_BASE RP_APP_DIR RP_SOURCE_DATABASE RP_COMPANY
          RP_DB_MEMORY RP_API_MEMORY RP_WEB_MEMORY RP_MIGRATE_MEMORY RP_REFRESH_MEMORY RP_REFRESH_TIME RP_REFRESH_LIMIT
          RP_FREE_DISK)
RP_HOST=stgiss.perodua.com.my RP_PREFIX=/rp RP_PORT=18762
RP_ISSUER=https://stgiss.perodua.com.my/dev/uiux/api/oidc RP_HUB_BASE=http://127.0.0.1:8110/dev
RP_APP_DIR=/opt/perodua-app-demo RP_SOURCE_DATABASE=perodua_oracle2 RP_COMPANY=1
RP_DB_MEMORY=1g RP_API_MEMORY=768m RP_WEB_MEMORY=128m RP_MIGRATE_MEMORY=512m RP_REFRESH_MEMORY=2g
RP_REFRESH_TIME=02:30 RP_REFRESH_LIMIT=60 RP_FREE_DISK=10g
RELEASE=(RP_COMMIT RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE)
RP_COMMIT='' RP_SERVICE_IMAGE='' RP_REFRESH_IMAGE='' RP_DB_IMAGE='' RP_WEB_IMAGE=''
SOURCE_HOST='' SOURCE_PORT='' SOURCE_USER=''
APP_FILES=(beside.yml beside.conf.template bootstrap.sql)
GENERATION=("${APP_FILES[@]}" service.yml launch.py checks.py release.env rp-service.sh rp-service.env compose.env)
UNITS=(perodua-rp-refresh.service perodua-rp-refresh.timer perodua-rp-keys.service perodua-rp-keys.timer)
TIMERS=(perodua-rp-refresh.timer perodua-rp-keys.timer)
CHOICE=refresh-timer-off
PIN='^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$'
COMMAND='' CONFIG='' RELEASE_FILE='' CONFIRM='' PURGE=0 DRY_RUN=0 TIMER=0 NON_INTERACTIVE=0 NO_PULL=0
TEMP_DIR='' STAGE='' ONCE=0 UNDO=0 ARGS=() GIVEN=()

usage() {
    cat <<HELP
Usage, on the App server:
       sudo bash rp-service.sh install [--config FILE] [--release FILE] [--dry-run]
       sudo bash rp-service.sh update [--config FILE] [--release FILE] [--dry-run]
       sudo bash rp-service.sh status
       sudo bash rp-service.sh refresh [--timer] [--dry-run]
       sudo bash rp-service.sh timer on|off [--dry-run]
       sudo bash rp-service.sh keys [--dry-run]
       sudo bash rp-service.sh allow FILE [--dry-run]
       sudo bash rp-service.sh hub-entry [--config FILE] < PRESENT_VALUE
       sudo bash rp-service.sh stop [--dry-run]
       sudo bash rp-service.sh uninstall --confirm $PROJECT [--purge] [--dry-run]
Every command also takes --dir DIR (default $DEPLOY_DIR) and --unit-dir DIR
(default $UNIT_DIR).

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
--config   KEY=VALUE lines over the saved settings (see rp-service.env.example).
--release  Another file than rp-service/release.env.
status     The release, the address, the keys, the number of users, the last
           refresh, the timers, the memory limits and the containers.
refresh    Loads a new RP database from the database of the App and puts it into
           service. The running data stays when a step fails. It does not start
           while a roll holds ${ROLL_LOCKS[0]} or ${ROLL_LOCKS[1]}, or
           when the disk has less free space than RP_FREE_DISK. A refresh that runs
           longer than RP_REFRESH_LIMIT minutes is stopped and counts as failed.
           --dry-run loads and checks the new database and then removes it: the
           pages do not change.
           --timer is for the nightly timer: it waits up to 15 minutes for another
           command, and it does nothing when the last good refresh ended less than
           $((TIMER_FRESH / 3600)) hours ago. The timer starts at RP_REFRESH_TIME and again $TIMER_AGAIN hours later.
timer      off stops the nightly timer of the refresh and keeps this choice until
           timer on. The timer of the keys does not change. After on, the timer
           starts immediately when it missed a refresh. When the service is
           stopped, on removes only the choice, and update starts the timer.
keys       Reads the public keys of the hub from the App on this server. A
           failure keeps the present file.
allow      Reads the numbers of the Odoo users who may sign in, separated by line
           ends, spaces or commas. The list replaces the present one.
hub-entry  Prints the new value of perodua_client_stable.oidc_clients: the present
           value from the standard input with the client rp. It writes nothing and
           stops when an entry of the input is not valid or would change. It needs no
           root on a computer without the service.
stop       Stops the containers and the timers. update starts them again.
uninstall  Removes the containers, the networks, the timers and the program files.
           The data, the user list and the settings stay. --purge removes them too,
           with the images of this service.
--dry-run  Prints what the command would do, and changes nothing.
--non-interactive, or KIT_NON_INTERACTIVE=1 in the environment: accepted by every
           command. This script never asks a question.
KIT_NO_PULL=1 in the environment: install and update use only images that are on
           this server.
Exit codes: 0 done; 1 error; 2 usage; 3 another command or a roll runs.
HELP
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s (see: bash rp-service.sh --help)\n' "$*" >&2; exit 2; }
busy() { printf 'BUSY: %s\n' "$*" >&2; exit 3; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
now() { date '+%Y-%m-%d %H:%M:%S %z'; }
cleanup() {
    ((ONCE == 0)) || remove_runs || warn 'A container of the RP service could not be stopped'
    ((UNDO == 0)) || mv -f -- "$STAGE/before.env" "$DEPLOY_DIR/compose.env"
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
has_systemd() { [[ -d /run/systemd/system ]]; }

compose_in() {
    local directory=$1
    shift
    "${LIMIT[@]}" docker compose --project-name "$PROJECT" --project-directory "$directory" --env-file "$directory/compose.env" \
        --file "$directory/beside.yml" --file "$directory/service.yml" "$@"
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
until_end() {
    local left=$((END - SECONDS))
    if [[ $2 == compose ]] && ((left > CALL_SECONDS)); then
        quick "$@"
        return
    fi
    ((left > 0)) || left=1
    timeout --foreground -k 30 "$left" "$@"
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
    compose exec -T db psql --username rp_owner --dbname postgres --no-psqlrc --quiet --set ON_ERROR_STOP=1 <<< "$UNFINISHED" \
        || warn 'The database did not remove what a stopped refresh left'
}
database_runs() {
    local found
    found=$(quick docker ps --quiet --filter label=com.docker.compose.service=db --filter "label=com.docker.compose.project=$PROJECT") || return "$NO_ANSWER"
    [[ -n $found ]]
}

is_ours() { [[ -f $DEPLOY_DIR/$IDENTITY && $(sed -n 's/^DIR=//p' "$DEPLOY_DIR/$IDENTITY") == "$DEPLOY_DIR" ]]; }
installed() { is_ours && [[ -f $DEPLOY_DIR/compose.env && -f $DEPLOY_DIR/rp-service.env ]]; }
open_deployment() {
    installed || die "There is no RP service in $DEPLOY_DIR. Run: sudo bash rp-service.sh install"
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
        RP_REFRESH_TIME) [[ $value =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || echo 'a time such as 02:30' ;;
    esac
}
check_settings() {
    local key reason
    for key in "${SETTINGS[@]}"; do
        reason=$(problem "$key" "${!key}")
        [[ -z $reason ]] || die "$key=${!key} cannot be used: it must be $reason"
    done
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
    id=$(docker ps --quiet --filter "label=com.docker.compose.project.working_dir=$RP_APP_DIR" --filter label=com.docker.compose.service=web)
    [[ -n $id && $id != *$'\n'* ]] || die "The App in $RP_APP_DIR does not run one web container"
    RP_WEB_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$id")
    [[ $RP_WEB_IMAGE =~ $PIN ]] || die "The web container of the App runs $RP_WEB_IMAGE, which has no digest"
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
}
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
    pairs "${SETTINGS[@]}" > "$STAGE/rp-service.env"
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
start() {
    local end LIMIT=(timeout -k 30 "$UP_SECONDS")
    compose up --detach --no-build --force-recreate --remove-orphans < /dev/null || return 1
    end=$((SECONDS + WAIT_SECONDS))
    until [[ $(answer) == 401 ]]; do
        ((SECONDS < end)) || return 1
        sleep 2
    done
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
    local file good=$DEPLOY_DIR/$LAST_GOOD changed=0
    compose logs --no-color --tail 40 >&2 < /dev/null || true
    [[ -d $good ]] || die 'The RP service does not start (log above). Correct the cause, then run update.'
    for file in "${GENERATION[@]}"; do cmp -s -- "$good/$file" "$DEPLOY_DIR/$file" || changed=1; done
    ((changed)) || die 'The RP service does not start (log above). Correct the cause, then run update.'
    new_stage
    for file in "${GENERATION[@]}"; do cp -p -- "$good/$file" "$STAGE/$file"; done
    publish
    read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"
    read_keys
    start || die 'The new release does not start, and the last good one does not start again (logs above). See docs/rp-service.md, Way back.'
    install_units
    die 'The new release does not start (log above). The last good release runs again.'
}

again_time() { printf '%02d:%s' "$(((10#${RP_REFRESH_TIME%:*} + TIMER_AGAIN) % 24))" "${RP_REFRESH_TIME#*:}"; }
unit_text() {
    local run="ExecStart=/bin/bash $DEPLOY_DIR/rp-service.sh"
    case $1 in
        perodua-rp-refresh.service)
            printf '%s\n' '[Unit]' 'Description=Load the data of the RP service from the App' 'Wants=network-online.target' \
                'After=network-online.target docker.service' '' '[Service]' Type=oneshot "$run refresh --timer --dir $DEPLOY_DIR" \
                SuccessExitStatus=3 ;;
        perodua-rp-refresh.timer)
            printf '%s\n' '[Unit]' 'Description=Load the data of the RP service each night' '' '[Timer]' \
                "OnCalendar=*-*-* $RP_REFRESH_TIME:00 Asia/Kuala_Lumpur" "OnCalendar=*-*-* $(again_time):00 Asia/Kuala_Lumpur" \
                Persistent=true AccuracySec=1min '' '[Install]' WantedBy=timers.target ;;
        perodua-rp-keys.service)
            printf '%s\n' '[Unit]' 'Description=Read the public keys of the sign-in hub for the RP service' \
                'After=docker.service' '' '[Service]' Type=oneshot "$run keys --dir $DEPLOY_DIR" ;;
        perodua-rp-keys.timer)
            printf '%s\n' '[Unit]' 'Description=Read the public keys of the sign-in hub each 5 minutes' '' '[Timer]' \
                'OnCalendar=*:0/5' AccuracySec=10s '' '[Install]' WantedBy=timers.target ;;
    esac
}
refresh_off() { [[ -e $DEPLOY_DIR/$CHOICE ]]; }
install_units() {
    local unit timers=("${TIMERS[@]}")
    ! refresh_off || timers=("${TIMERS[1]}")
    install -d -m 0755 -- "$UNIT_DIR"
    for unit in "${UNITS[@]}"; do
        unit_text "$unit" > "$TEMP_DIR/$unit"
        install -m 0644 -- "$TEMP_DIR/$unit" "$UNIT_DIR/$unit"
    done
    if has_systemd; then
        systemctl daemon-reload
        systemctl enable --quiet "${timers[@]}"
        systemctl restart "${timers[@]}"
    else
        warn "systemd does not run here: the timers are in $UNIT_DIR and do not start"
    fi
    ! refresh_off || printf 'The timer %s stays off by choice. To start it: sudo bash rp-service.sh timer on\n' "${TIMERS[0]}"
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
read_keys() { fetch_keys || warn 'Nobody can sign in until the timer perodua-rp-keys.timer or the command keys reads the keys'; }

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
    printf '  write and start the timers %s in %s (refresh at %s KL, and at %s KL when it is still missing)\n' "${TIMERS[*]}" "$UNIT_DIR" \
        "$RP_REFRESH_TIME" "$(again_time)"
    ! refresh_off || printf '  keep the timer %s off, by choice\n' "${TIMERS[0]}"
    printf 'Nothing was changed.\n'
}

cmd_deploy() {
    local image
    lock
    no_roll
    if [[ $COMMAND == update ]]; then
        installed || die "There is no RP service in $DEPLOY_DIR. Run: sudo bash rp-service.sh install"
    elif installed; then
        die "There is an RP service in $DEPLOY_DIR. Run: sudo bash rp-service.sh update"
    elif ! is_ours && [[ -e $DEPLOY_DIR ]] && [[ ! -d $DEPLOY_DIR || -n $(ls -A -- "$DEPLOY_DIR") ]]; then
        die "$DEPLOY_DIR is not empty and not a folder of this script"
    fi
    if is_ours && [[ -f $DEPLOY_DIR/rp-service.env ]]; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    [[ -z $CONFIG ]] || read_pairs "$CONFIG" "${SETTINGS[@]}"
    check_settings
    read_release
    read_app
    check_place
    check_disk_for_pulls
    name_other_list
    if ((DRY_RUN)); then
        plan
        return 0
    fi
    install -d -m 0700 -- "$DEPLOY_DIR"
    is_ours || printf 'DIR=%s\n' "$DEPLOY_DIR" > "$DEPLOY_DIR/$IDENTITY"
    install -d -m 0755 -- "$DEPLOY_DIR/keys"
    install -d -m 0700 -o "$IMAGE_UID" -g "$IMAGE_UID" -- "$DEPLOY_DIR/archives" "$DEPLOY_DIR/reports"
    list_images
    for image in "$RP_DB_IMAGE" "$RP_SERVICE_IMAGE" "$RP_REFRESH_IMAGE" "$RP_WEB_IMAGE"; do pull_image "$image"; done
    check_revision "$RP_SERVICE_IMAGE"
    check_revision "$RP_REFRESH_IMAGE"
    stage
    publish
    read_keys
    start || switch_back
    save_good
    install_units
    printf 'The RP service of commit %s runs on http://127.0.0.1:%s%s/ (this server only).\n' "${RP_COMMIT:0:12}" "$RP_PORT" "$RP_PREFIX"
    [[ -f $DEPLOY_DIR/last-refresh ]] || printf 'Next: sudo bash rp-service.sh refresh (the pages have no data yet)\n'
    (($(user_count))) || printf 'Next: sudo bash rp-service.sh allow FILE (nobody can sign in yet)\n'
    route_listed || printf 'Next: add this line to %s, then run: sudo bash https.sh apply\n  %s\n' "$ROUTES_FILE" "$(route_line)"
}

last() { [[ ! -f $DEPLOY_DIR/last-refresh ]] || sed -n "s/^$1=//p" "$DEPLOY_DIR/last-refresh"; }
record() {
    local file=$DEPLOY_DIR/last-refresh good ended
    ended=$(now)
    good=$(last GOOD)
    [[ $1 != "done" ]] || good=$ended
    printf 'RESULT=%s\nSTARTED=%s\nENDED=%s\nEXIT=%s\nGOOD=%s\n' "$1" "$2" "$ended" "$3" "$good" > "$file.$$"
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
    local code=0 started file reason report=last.json extra=() LIMIT=(until_end) state='' cause
    started=$(now)
    if ((TIMER)) && ! open_lock "$TIMER_WAIT"; then
        if installed && ((DRY_RUN == 0)) && [[ $(last RESULT) != running ]]; then record skipped "$started" 3; fi
        busy 'Another rp-service.sh command runs for a long time. The refresh did not start, and the running data stays.'
    fi
    ((TIMER)) || lock
    started=$(now)
    open_deployment
    if ((TIMER)) && fresh; then
        printf 'The last good refresh ended %s. The timer has nothing to do.\n' "$(last GOOD)"
        return 0
    fi
    if ((DRY_RUN)); then report=check.json extra=(--dry-run); fi
    if file=$(roll_lock); then
        ((DRY_RUN)) || record skipped "$started" 3
        busy "A roll holds $file. The refresh did not start, and the running data stays."
    fi
    database_runs || code=$?
    if ((code)); then
        ((DRY_RUN)) || record failed "$started" 1
        ((code != NO_ANSWER)) || die 'Docker does not answer: the refresh did not start. Correct Docker, then run refresh again.'
        die 'The database of the RP service does not run: the refresh did not start. Run: sudo bash rp-service.sh update'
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

cmd_timer() {
    local timer=${TIMERS[0]} known=0 service=0
    lock
    open_deployment
    if ((DRY_RUN)); then
        printf 'DRY-RUN: timer %s would switch the timer %s %s. Nothing was changed.\n' "${ARGS[0]}" "$timer" "${ARGS[0]}"
        return 0
    fi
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
        printf 'The timer %s is off by choice, also after an update. To start it: sudo bash rp-service.sh timer on\n' "$timer"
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
    database_runs || die 'The database of the RP service does not run: the present list stays. Run: sudo bash rp-service.sh update'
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
        || die "Cannot read the saved settings in $DEPLOY_DIR. Run: sudo bash rp-service.sh hub-entry"
    if installed 2> /dev/null; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    [[ -z $CONFIG ]] || read_pairs "$CONFIG" "${SETTINGS[@]}"
    check_settings
    printf 'The client rp of https://%s%s for perodua_client_stable.oidc_clients. This command writes nothing.\n' "$RP_HOST" "$RP_PREFIX" >&2
    python3 "$CHECKS" hub-entry "$RP_HOST" "$RP_PREFIX"
}

refresh_text() {
    local result started ended good
    [[ -f $DEPLOY_DIR/last-refresh ]] || { printf 'none yet'; return 0; }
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
timer_text() {
    if [[ $1 == "${TIMERS[0]}" ]] && refresh_off; then
        printf 'off by choice (%s)' "$(if has_systemd; then systemctl is-active "$1" 2> /dev/null || true; else echo 'systemd does not run here'; fi)"
        return 0
    fi
    has_systemd || { printf 'systemd does not run here'; return 0; }
    printf '%s, next run %s' "$(systemctl is-active "$1" 2> /dev/null || true)" \
        "$(systemctl show -p NextElapseUSecRealtime --value "$1" 2> /dev/null || true)"
}
cmd_status() {
    local keys=$DEPLOY_DIR/keys/jwks.json code key timer reason
    open_deployment
    printf 'Release:  commit %s\n' "$RP_COMMIT"
    for key in RP_SERVICE_IMAGE RP_REFRESH_IMAGE RP_DB_IMAGE RP_WEB_IMAGE; do
        printf '          %s\n' "$(sed -n "s/^$key=//p" "$DEPLOY_DIR/compose.env")"
    done
    printf 'Address:  https://%s%s/ through 127.0.0.1:%s (%s)\n' "$RP_HOST" "$RP_PREFIX" "$RP_PORT" \
        "$(if route_listed; then echo 'the route is in the table of https.sh'; else echo 'no route in the table of https.sh'; fi)"
    code=$(answer)
    printf 'Answer:   %s (%s)\n' "$code" "$(if [[ $code == 401 ]]; then echo 'correct for a request without a sign-in'; else echo 'expected 401'; fi)"
    printf 'Hub:      %s\n' "$RP_ISSUER"
    if [[ -f $keys ]]; then
        printf 'Keys:     %s, read %s\n' "$(python3 "$CHECKS" keys "$keys" 2> /dev/null || echo 'not valid')" "$(date -r "$keys" '+%Y-%m-%d %H:%M:%S %z')"
    else
        printf 'Keys:     none: nobody can sign in\n'
    fi
    printf 'Users:    %s may sign in\n' "$(user_count)"
    name_other_list
    printf 'Source:   database %s of the App in %s, company %s\n' "$RP_SOURCE_DATABASE" "$RP_APP_DIR" "$RP_COMPANY"
    printf 'Refresh:  %s\n' "$(refresh_text)"
    for timer in "${TIMERS[@]}"; do printf 'Timer:    %s: %s\n' "$timer" "$(timer_text "$timer")"; done
    printf 'Memory:   db %s, api %s, web %s, migrate %s, refresh %s\n' "$RP_DB_MEMORY" "$RP_API_MEMORY" "$RP_WEB_MEMORY" \
        "$RP_MIGRATE_MEMORY" "$RP_REFRESH_MEMORY"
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
    ((${#ids[@]} == 0)) || docker stop "${ids[@]}" > /dev/null
    printf 'The RP service is stopped. To start it: sudo bash rp-service.sh update\n'
}

cmd_uninstall() {
    local ids=() networks=() volumes=() images=() file image kept
    lock
    is_ours || die "There is no RP service in $DEPLOY_DIR"
    mapfile -t ids < <(project_items ps --all --quiet)
    mapfile -t networks < <(project_items network ls --quiet)
    ((PURGE == 0)) || mapfile -t volumes < <(project_items volume ls --quiet)
    [[ ! -f $DEPLOY_DIR/images ]] || mapfile -t images < "$DEPLOY_DIR/images"
    kept="The data volumes, the archives, the user list and the settings stay in Docker and in $DEPLOY_DIR."
    ((PURGE == 0)) || kept="It also removes ${#volumes[@]} data volumes, the archives, the user list, the settings and the images of this service."
    if ((DRY_RUN)); then
        printf 'DRY-RUN: uninstall would remove %s containers, %s networks, the timers and the program files. %s Nothing was changed.\n' \
            "${#ids[@]}" "${#networks[@]}" "$kept"
        return 0
    fi
    [[ $CONFIRM == "$PROJECT" ]] || usage_error "uninstall needs --confirm $PROJECT. Nothing was changed"
    if [[ -f $DEPLOY_DIR/rp-service.env ]]; then read_pairs "$DEPLOY_DIR/rp-service.env" "${SETTINGS[@]}"; fi
    stop_timers
    ! has_systemd || systemctl clean --what=state "${TIMERS[0]}" 2> /dev/null || true
    for file in "${UNITS[@]}"; do rm -f -- "${UNIT_DIR:?}/${file:?}"; done
    if has_systemd; then
        systemctl daemon-reload
        systemctl reset-failed "${UNITS[@]}" 2> /dev/null || true
    fi
    if ((${#ids[@]})); then
        docker stop "${ids[@]}" > /dev/null
        docker rm --force "${ids[@]}" > /dev/null
    fi
    ((${#networks[@]} == 0)) || docker network rm "${networks[@]}" > /dev/null
    if ((PURGE)); then
        ((${#volumes[@]} == 0)) || docker volume rm "${volumes[@]}" > /dev/null
        for image in "${images[@]}"; do
            ! have_image "$image" || docker image rm "$image" > /dev/null 2>&1 || warn "The image $image stays"
        done
        rm -rf -- "${DEPLOY_DIR:?}/archives" "${DEPLOY_DIR:?}/reports"
        for file in subjects last-refresh images rp-service.env "$CHOICE" "$IDENTITY"; do rm -f -- "${DEPLOY_DIR:?}/${file:?}"; done
    fi
    for file in "${GENERATION[@]}"; do
        [[ $file == rp-service.env ]] || rm -f -- "${DEPLOY_DIR:?}/${file:?}"
    done
    rm -rf -- "${DEPLOY_DIR:?}/${LAST_GOOD:?}" "${DEPLOY_DIR:?}/.stage" "${DEPLOY_DIR:?}/keys"
    rmdir -- "$DEPLOY_DIR" 2> /dev/null || true
    printf 'Removed the RP service. %s\n' "$(if ((PURGE)); then echo 'Its data is removed too.'; else printf '%s' "$kept"; fi)"
    ! route_listed || printf 'Next: remove the line of %s%s/ from %s, then run: sudo bash https.sh apply\n' "$RP_HOST" "$RP_PREFIX" "$ROUTES_FILE"
    printf 'Next: remove the client rp from perodua_client_stable.oidc_clients of the hub\n'
}

COMMAND=${1:-}
[[ -n $COMMAND ]] || { usage >&2; exit 2; }
shift
case $COMMAND in -h|--help|help) usage; exit 0 ;; esac
while (($#)); do
    case $1 in
        --config|--release|--confirm|--dir|--unit-dir)
            (($# >= 2)) || usage_error "Missing value for $1"
            case $1 in
                --config) CONFIG=$2 ;;
                --release) RELEASE_FILE=$2 ;;
                --confirm) CONFIRM=$2 ;;
                --dir) DEPLOY_DIR=$2 ;;
                --unit-dir) UNIT_DIR=$2 ;;
            esac
            GIVEN+=("$1")
            shift 2 ;;
        --purge) PURGE=1; GIVEN+=("$1"); shift ;;
        --dry-run) DRY_RUN=1; GIVEN+=("$1"); shift ;;
        --timer) TIMER=1; GIVEN+=("$1"); shift ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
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
        [[ " --dir --unit-dir $* " == *" $option "* ]] || usage_error "$option does not belong to $COMMAND"
    done
}
case $COMMAND in
    install|update) allowed --config --release --dry-run ;;
    refresh) allowed --dry-run --timer ;;
    keys|stop|allow|timer) allowed --dry-run ;;
    status) allowed ;;
    hub-entry) allowed --config ;;
    uninstall) allowed --confirm --purge --dry-run ;;
    *) usage_error "Unknown command: $COMMAND" ;;
esac
if [[ $COMMAND == allow ]]; then
    ((${#ARGS[@]} == 1)) || usage_error 'allow needs one file with the numbers of the users'
elif [[ $COMMAND == timer ]]; then
    [[ ${#ARGS[@]} -eq 1 && ${ARGS[0]} =~ ^(on|off)$ ]] || usage_error 'timer needs on or off'
else
    ((${#ARGS[@]} == 0)) || usage_error "Unknown argument: ${ARGS[0]}"
fi
for name in "$DEPLOY_DIR" "$UNIT_DIR"; do
    [[ $name =~ ^/[A-Za-z0-9._/-]+$ && ! -L ${name%/} ]] || usage_error "$name must be an absolute path of letters, digits and . _ - /, and not a symbolic link"
done
DEPLOY_DIR=$(realpath -m -- "$DEPLOY_DIR") UNIT_DIR=$(realpath -m -- "$UNIT_DIR")
[[ $DEPLOY_DIR == /*/* && $UNIT_DIR != / ]] || usage_error '--dir must be a folder below another folder, such as /opt/perodua-rp'
[[ $WAIT_SECONDS =~ ^[0-9]{1,4}$ && $UP_SECONDS =~ ^[0-9]{1,4}$ && $TIMER_WAIT =~ ^[0-9]{1,4}$ ]] \
    || usage_error 'PERODUA_RP_WAIT, PERODUA_RP_UP and PERODUA_RP_TIMER_WAIT must be a number of seconds'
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
    timer) cmd_timer ;;
    keys) cmd_keys ;;
    allow) cmd_allow ;;
    stop) cmd_stop ;;
    uninstall) cmd_uninstall ;;
esac
