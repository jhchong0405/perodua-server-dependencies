#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C

usage() {
    cat <<'TEXT'
bash tests/check-rp-service.sh
Runs rp-service.sh on a real Docker engine. Run it on the Mac, from the kit repository.
The server is a throwaway docker:29-dind engine (linux/amd64). The App on it is a web
container that gives the public keys. The database of the App is a postgres:16 container
outside the engine. A registry:2 gives the images their digests. The images are the stand-ins
of tests/fixtures/rp-stand-in. RP_CHECK_WEB names a real local linux/amd64 web image in the
environment; RP_CHECK_SERVICE and RP_CHECK_REFRESH, always together, name real images of the
stages application and refresh. With them the good refresh is left out, because the database of
the App is not real, and the failed refresh must keep the same database.
RP_CHECK_WAIT, RP_CHECK_UP and RP_CHECK_LIMIT give the seconds for an answer, for a start and
for one command (120, 240, 900). A server uses 180 and 900: use them on a busy Mac.
RP_CHECK_CALL gives the seconds for one answer of Docker (90, as on a server). A Mac on which
other work runs can need more than 90 seconds to make one container: use 600 there.
A second service (--project perodua-rp-uat) with an App of its own runs beside the first one.
The backup and the restore run on it, and the first one must not change.
The worker runs with the files of tests/fixtures/rp-worker until the files of the kit have it.
Each App then has a stand-in of the Gateway. The checks of the worker need an image that has it.
Each Docker resource has the name kit-rp-check-* and is removed at the end.
It prints PASS or FAIL for each check and exits 1 when one fails.
TEXT
}
[[ $# == 0 && ${RP_CHECK_SERVICE:+set} == "${RP_CHECK_REFRESH:+set}" ]] || { usage; exit 2; }

KIT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
FIXTURES=$KIT/tests/fixtures/rp-stand-in
NAME=kit-rp-check IN=/kit
REG=$NAME-registry ENGINE=$NAME-engine SOURCE=$NAME-source NETWORK=$NAME-net
PORT=5056 REPO=localhost:5056/kit-rp-check
COMMIT_A=$(printf 'a%.0s' {1..40}) COMMIT_B=$(printf 'b%.0s' {1..40}) COMMIT_C=$(printf 'c%.0s' {1..40}) COMMIT_D=$(printf 'd%.0s' {1..40})
HOST=stgiss.perodua.com.my
UAT=perodua-rp-uat UAT_DIR=/opt/perodua-rp-uat
ROWS="SELECT coalesce(string_agg(id::text,',' ORDER BY id),'') FROM kit_check.part"
if [[ -n ${RP_CHECK_SERVICE:-} ]]; then ROWS="SELECT oid FROM pg_database WHERE datname='rp'"; fi
NOT_VALID='SELECT datname FROM pg_database WHERE datconnlimit=-2'
LAB='' PASSED=0 FAILED=0 OUT='' CODE=0 ALL_OUTPUT='' REFRESH_LOG='' BUILT=()

cleanup() {
    local ref
    docker rm -f -v "$ENGINE" "$SOURCE" "$REG" > /dev/null 2>&1 || true
    docker network rm "$NETWORK" > /dev/null 2>&1 || true
    for ref in ${BUILT[@]+"${BUILT[@]}"}; do docker image rm -f "$ref" > /dev/null 2>&1 || true; done
    [[ -z $LAB ]] || rm -rf -- "${LAB:?}"
}
stop() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }
pass() { PASSED=$((PASSED + 1)); printf 'PASS %s\n' "$*"; }
fail() {
    FAILED=$((FAILED + 1))
    printf 'FAIL %s\n' "$*"
    printf '%s\n' "$OUT" | tail -n 15 | sed 's/^/    | /'
}
check() {
    local text=$1
    shift
    if "$@"; then pass "$text"; else fail "$text"; fi
}
equal() { [[ $1 == "$2" ]] || { OUT="got: $1"$'\n'"want: $2"; return 1; }; }
has() { [[ $OUT == *"$1"* ]]; }
lacks() { [[ $1 != *"$2"* ]]; }
server() { docker exec "$ENGINE" "$@" < /dev/null; }
run() {
    CODE=0
    OUT=$(server "$@" 2>&1) || CODE=$?
    ALL_OUTPUT+=$OUT$'\n'
}
TIMES=(PERODUA_RP_WAIT="${RP_CHECK_WAIT:-120}" PERODUA_RP_UP="${RP_CHECK_UP:-240}" PERODUA_RP_CALL="${RP_CHECK_CALL:-90}")
service() { run env "${TIMES[@]}" timeout "${RP_CHECK_LIMIT:-900}" bash "$IN/scripts/rp-service.sh" "$@" --unit-dir /root/units; }
uat() { service "$@" --project "$UAT"; }
save_key() { run sh -c "bash $IN/scripts/rp-service.sh gateway-key --project $2 < /lab/$1"; }
life() { server docker inspect -f '{{.State.Status}} {{.State.StartedAt}}' "$(container worker "${1:-perodua-rp}")" 2>&1 || true; }
last_line() { printf '%s' "${OUT##*$'\n'}"; }
gateway() { server sh -c "cd /opt/$1 && docker compose --profile gateway ${*:2} odoo"; }
batches() { gateway "$1" logs --no-log-prefix 2>&1 || true; }
arrives() { [[ $(batches "$1") == *"batch $2 $3 taken"* ]]; }
proven() { service tool gateway; [[ $CODE == 0 ]]; }
worker_says() { [[ $(server docker logs --tail 1 "$(container worker)" 2>&1) == *"$1"* ]]; }
rp_sql() { server docker exec "$(container db)" psql -U rp_owner -d rp -qAtc "$1"; }
container() { server docker ps -q --filter "label=com.docker.compose.project=${2:-perodua-rp}" --filter "label=com.docker.compose.service=$1"; }
rows() { server docker exec "$(container db "${1:-perodua-rp}")" psql -U rp_owner -d rp -Atc "$ROWS"; }
maintain() { server docker exec "$(container db)" psql -U rp_owner -d postgres -qAtc "$1"; }
source_sql() { docker exec "$SOURCE" psql -U postgres -d "${2:-demo}" -qAtc "$1" < /dev/null; }
uat_sql() { server docker exec "$(container db "$UAT")" psql -U rp_owner -d "$1" -qAtc "$2"; }
uat_schema() { server docker exec "$(container db "$UAT")" pg_dump -U rp_owner -d rp --schema-only | grep -v "^\\\\" | sed -E 's/(\(\) [a-z_]+)\([a-z_, ]*\)/\1/g' | tr -d '()'; }
later_table() { uat_sql "$1" "SELECT to_regclass('public.kit_after_backup') IS NOT NULL"; }
first_state() {
    server docker ps --no-trunc --filter label=com.docker.compose.project=perodua-rp --format '{{.ID}} {{.Names}}' | sort
    server sh -c 'cat /root/units/perodua-rp-refresh.* /root/units/perodua-rp-keys.*; find /opt/perodua-rp -type f -exec sha256sum {} + | sort'
}
load_runs() { [[ -n $(container refresh "$1") ]]; }
lock_free() { server flock -n "$1" true; }
answers() { server curl -s -o /dev/null -w '%{http_code}' -H "Host: $HOST" "$@"; }
rp_compose() {
    server docker compose --project-name perodua-rp --project-directory /opt/perodua-rp --env-file /opt/perodua-rp/compose.env \
        --file /opt/perodua-rp/beside.yml --file /opt/perodua-rp/service.yml "$@"
}
reaches() { server nsenter -t "$(server docker inspect -f '{{.State.Pid}}' "$1")" -n nc -z -w 3 "$SOURCE_IP" 5432 > /dev/null 2>&1; }
no_way() { [[ -n $1 ]] && ! reaches "$1"; }
wait_for() {
    local end=$((SECONDS + $1))
    shift
    until "$@" > /dev/null 2>&1; do
        ((SECONDS < end)) || return 1
        sleep 1
    done
}
push() {
    local tag=$1 commit=$2 folder=$3
    docker buildx build -q --platform linux/amd64 --provenance=false --sbom=false --label "org.opencontainers.image.revision=$commit" \
        --tag "$REPO:$tag" --push "$folder" > /dev/null || stop "The build of $tag failed"
    printf '%s@sha256:%s' "$REPO:$tag" "$(docker buildx imagetools inspect --raw "$REPO:$tag" | shasum -a 256 | cut -d' ' -f1)"
}
folder_of() {
    if [[ -z $1 ]]; then
        printf '%s' "$FIXTURES/$2"
    else
        mkdir -p "$LAB/real-$3"
        printf 'FROM %s\n' "$1" > "$LAB/real-$3/Dockerfile"
        printf '%s' "$LAB/real-$3"
    fi
}
release() {
    printf 'RP_COMMIT=%s\nRP_SERVICE_IMAGE=%s\nRP_REFRESH_IMAGE=%s\nRP_DB_IMAGE=%s\n' "$2" "$3" "$4" "${5:-$DB_PIN}" > "$LAB/server/$1.env"
}

for name in "$REG" "$ENGINE" "$SOURCE"; do
    ! docker inspect "$name" > /dev/null 2>&1 || stop "$name already exists; remove it first"
done
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
LAB=$(mktemp -d "${TMPDIR:-/tmp}/kit-rp-check.XXXXXX")
mkdir -p "$LAB/server/app/secrets" "$LAB/db" "$LAB/broken" "$LAB/no-db"
PASSWORD=$(openssl rand -hex 16)

docker network create "$NETWORK" > /dev/null
docker run -d --name "$REG" --network "$NETWORK" -e "REGISTRY_HTTP_ADDR=0.0.0.0:$PORT" -p "127.0.0.1:$PORT:$PORT" registry:2 > /dev/null
docker run -d --privileged --platform linux/amd64 --name "$ENGINE" --network "container:$REG" docker:29-dind > /dev/null
docker run -d --name "$SOURCE" --network "$NETWORK" -e "POSTGRES_PASSWORD=$PASSWORD" -e PGDATA=/var/lib/postgresql/ci-data \
    --tmpfs /var/lib/postgresql/data postgres:16 > /dev/null
SOURCE_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$SOURCE")
wait_for 180 server docker info || stop 'The engine does not start'
server apk add --no-cache bash coreutils util-linux iproute2 findutils diffutils curl python3 grep sed tar gzip > /dev/null
wait_for 60 docker exec "$SOURCE" pg_isready -h 127.0.0.1 -U postgres || stop 'The database of the App does not start'
docker exec "$SOURCE" psql -U postgres -qc "CREATE ROLE odoo LOGIN PASSWORD '$PASSWORD'" -c 'CREATE DATABASE demo OWNER odoo' \
    -c 'CREATE DATABASE perodua_uat OWNER odoo' < /dev/null > /dev/null
source_sql 'SET ROLE odoo; CREATE TABLE part(id int); INSERT INTO part VALUES (1),(2),(3)' > /dev/null
source_sql 'SET ROLE odoo; CREATE TABLE part(id int); INSERT INTO part VALUES (11),(12)' perodua_uat > /dev/null

printf 'FROM postgres:16\n' > "$LAB/db/Dockerfile"
printf 'FROM %s:service-a\nCMD ["false"]\nENTRYPOINT ["sh", "-c", "case \\"$*\\" in *serve*) exit 1 ;; esac; exec \\"$@\\"", "sh"]\n' "$REPO" > "$LAB/broken/Dockerfile"
printf 'FROM postgres:16\nRUN printf "#!/bin/sh\\nexit 1\\n" > /usr/local/bin/docker-entrypoint.sh\n' > "$LAB/no-db/Dockerfile"
DB_PIN=$(push db "$COMMIT_A" "$LAB/db")
NO_DB_PIN=$(push no-db "$COMMIT_A" "$LAB/no-db")
WEB_PIN=$(push web "$COMMIT_A" "$(folder_of "${RP_CHECK_WEB:-}" web web)")
SERVICE_A=$(push service-a "$COMMIT_A" "$(folder_of "${RP_CHECK_SERVICE:-}" service service)")
SERVICE_B=$(push service-b "$COMMIT_B" "$(folder_of "${RP_CHECK_SERVICE:-}" service service)")
SERVICE_C=$(push service-c "$COMMIT_C" "$LAB/broken")
SERVICE_D=$(push service-d "$COMMIT_D" "$(folder_of "${RP_CHECK_SERVICE:-}" service service)")
REFRESH_A=$(push refresh-a "$COMMIT_A" "$(folder_of "${RP_CHECK_REFRESH:-}" service refresh)")
REFRESH_B=$(push refresh-b "$COMMIT_B" "$(folder_of "${RP_CHECK_REFRESH:-}" service refresh)")
REFRESH_C=$(push refresh-c "$COMMIT_C" "$(folder_of "${RP_CHECK_REFRESH:-}" service refresh)")
REFRESH_D=$(push refresh-d "$COMMIT_D" "$(folder_of "${RP_CHECK_REFRESH:-}" service refresh)")
BUILT+=("$REPO:db" "$REPO:no-db" "$REPO:service-d" "$REPO:refresh-d" "$REPO:web" "$REPO:service-a" "$REPO:service-b" "$REPO:service-c" "$REPO:refresh-a" "$REPO:refresh-b" "$REPO:refresh-c")
release a "$COMMIT_A" "$SERVICE_A" "$REFRESH_A"
release b "$COMMIT_B" "$SERVICE_B" "$REFRESH_B"
release c "$COMMIT_C" "$SERVICE_C" "$REFRESH_C"
release d "$COMMIT_D" "$SERVICE_D" "$REFRESH_D" "$NO_DB_PIN"

printf '%s' "$PASSWORD" > "$LAB/server/app/secrets/db_password"
chmod 0444 "$LAB/server/app/secrets/db_password"
cp "$FIXTURES/app/hub.conf.template" "$FIXTURES/app/gateway.py" "$LAB/server/app/"
jwks() {
    python3 -c 'import json, sys; print(json.dumps({"keys": [{"kty": "RSA", "kid": "key-%d" % n, "use": "sig", "alg": "RS256", "n": "u" * 342, "e": "AQAB"} for n in range(int(sys.argv[1]))]}))' "$1"
}
jwks 1 > "$LAB/server/app/jwks.json"
chmod 0644 "$LAB/server/app/jwks.json"
cat > "$LAB/server/app/compose.yml" <<YAML
services:
  odoo:
    image: $SERVICE_B
    profiles: [gateway]
    entrypoint: ["python", "/hub/gateway.py", "dev"]
    volumes:
      - .:/hub:ro
    environment:
      DB_HOST: "$SOURCE_IP"
      DB_PORT: "5432"
      DB_USER: "odoo"
      DB_NAME: "demo"
  web:
    image: $WEB_PIN
    entrypoint: ["sh", "-c", "cp /hub/hub.conf.template /etc/nginx/conf.d/default.conf && exec nginx -g 'daemon off;'"]
    volumes:
      - .:/hub:ro
    ports: ["127.0.0.1:8110:80"]
YAML
cp -Rp "$LAB/server/app" "$LAB/server/app-uat"
sed -e 's/"demo"/"perodua_uat"/' -e 's/"dev"/"uat"/' -e 's/127\.0\.0\.1:8110:80/127.0.0.1:8111:80/' "$LAB/server/app/compose.yml" > "$LAB/server/app-uat/compose.yml"
printf 'RP_APP_DIR=/opt/app\nRP_SOURCE_DATABASE=demo\nRP_DB_MEMORY=512m\nRP_REFRESH_MEMORY=256m\n' > "$LAB/server/settings"
printf 'RP_APP_DIR=/opt/app-uat\nRP_DB_MEMORY=512m\nRP_REFRESH_MEMORY=256m\nRP_FREE_DISK=10g\n' > "$LAB/server/settings-uat"
printf 'RP_WORKER=on\nRP_GATEWAY_URL=http://odoo:8069/perodua/api/v1\nRP_WORKER_MEMORY=512m\n' > "$LAB/server/worker-on"
printf 'RP_WORKER=off\n' > "$LAB/server/worker-off"
printf 'RP_REFRESH_WITHOUT=stock\n' > "$LAB/server/without-stock"
printf 'RP_REFRESH_WITHOUT=stock other\n' > "$LAB/server/without-other"
printf 'RP_REFRESH_WITHOUT=\n' > "$LAB/server/without-none"
for name in dev uat; do printf '%s-feed@example.com:made-up-%s\n' "$name" "$(openssl rand -hex 16)" > "$LAB/server/$name-key"; done
printf 'one\ntwo\n' > "$LAB/server/wrong-key"
printf 'dev-feed@example.com:other-%s\n' "$(openssl rand -hex 16)" > "$LAB/server/other-key"
printf '{"event": "copies_approve"}' > "$LAB/server/result.json"
printf '12\n7\n' > "$LAB/server/users"
printf '9\n' > "$LAB/server/users-uat"
printf 'seven\n' > "$LAB/server/wrong-users"
server mkdir -p /kit /opt
docker cp "$KIT/scripts" "$ENGINE:/kit/" > /dev/null
server cp -a /kit /kit-worker
if ! grep -qx '  worker:' "$KIT/scripts/rp-service/beside.yml"; then
    docker cp "$KIT/tests/fixtures/rp-worker/." "$ENGINE:/kit-worker/scripts/rp-service/" > /dev/null
    server sh -c 'cd /kit-worker/scripts/rp-service && sha256sum beside.yml beside.conf.template bootstrap.sql > files.sha256'
fi
docker cp "$LAB/server/app" "$ENGINE:/opt/app" > /dev/null
docker cp "$LAB/server/app-uat" "$ENGINE:/opt/app-uat" > /dev/null
docker cp "$LAB/server" "$ENGINE:/lab" > /dev/null
server chown -R root:root /opt/app /opt/app-uat
server chmod 0700 /opt/app/secrets /opt/app-uat/secrets
for app in app app-uat; do
    server sh -c "cd /opt/$app && docker compose up -d --quiet-pull web" > /dev/null 2>&1 || stop "The web container of /opt/$app does not start"
done

printf '\n== install\n'
service install --config /lab/settings --release /lab/a.env --dry-run
check 'a dry run names the images and makes no folder' eval '[[ $CODE == 0 ]] && has "pull $SERVICE_A" && ! server test -e /opt/perodua-rp'
service install --config /lab/settings --release /lab/a.env
check 'install ends with 0' equal "$CODE" 0
check 'RP answers 401 to a request without a sign-in' equal "$(answers http://127.0.0.1:18762/rp/uiux/api/session/me)" 401
check 'the pages answer 200' equal "$(answers http://127.0.0.1:18762/rp/app/)" 200
check '/rp/v1/ answers 404' equal "$(answers http://127.0.0.1:18762/rp/v1/catalog/parts)" 404
check 'a password form gets 404 from the web container' equal "$(answers -X POST http://127.0.0.1:18762/rp/uiux/api/session/login)" 404
check 'another write gets 405 from the web container' equal "$(answers -X POST http://127.0.0.1:18762/rp/uiux/api/page/x/create)" 405
service status
check 'status shows the answer, the key and no user' eval 'has "Answer:   401 (correct" && has "Keys:     1, read" && has "Users:    0 may sign in" && has "Refresh:  none yet"'

printf '\n== ports, networks, limits\n'
for item in db: migrate: api: web:18762; do
    id=$(server docker ps -aq --filter label=com.docker.compose.project=perodua-rp --filter "label=com.docker.compose.service=${item%%:*}")
    check "${item%%:*} publishes ${item#*:}" equal \
        "$(server docker inspect -f '{{range $port, $all := .HostConfig.PortBindings}}{{range $all}}{{.HostIp}}:{{.HostPort}}{{end}}{{end}}' "$id")" \
        "$(if [[ -n ${item#*:} ]]; then echo "127.0.0.1:${item#*:}"; fi)"
done
for item in db:536870912 migrate:536870912 api:805306368 web:134217728; do
    id=$(server docker ps -aq --filter label=com.docker.compose.project=perodua-rp --filter "label=com.docker.compose.service=${item%%:*}")
    check "the memory limit of ${item%%:*}" equal "$(server docker inspect -f '{{.HostConfig.Memory}}' "$id")" "${item#*:}"
done
for name in db api web; do check "$name has no way to the database host" no_way "$(container "$name")"; done
SLEEPER=$(rp_compose run -d --rm --no-deps -T --entrypoint sleep refresh 60 2> /dev/null | tail -n 1)
check 'the refresh container has a way to the database host' reaches "$SLEEPER"
check 'the memory limit of refresh' equal "$(server docker inspect -f '{{.HostConfig.Memory}}' "$SLEEPER")" 268435456
LIMITS='{{.HostConfig.OomScoreAdj}} {{.HostConfig.NanoCpus}} {{.HostConfig.PidsLimit}}'
check 'the kernel stops refresh before the App, with 1 CPU and 100 processes' equal "$(server docker inspect -f "$LIMITS" "$SLEEPER")" '1000 1000000000 100'
check 'the kernel stops db before the App, with 2 CPUs and 200 processes' equal "$(server docker inspect -f "$LIMITS" "$(container db)")" '1000 2000000000 200'
for name in api web; do
    check "the kernel stops $name before the App" equal "$(server docker inspect -f '{{.HostConfig.OomScoreAdj}}' "$(container "$name")")" 1000
done
INSPECTED=$(server docker inspect "$SLEEPER")
server docker rm -f "$SLEEPER" > /dev/null

printf '\n== refresh\n'
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    service refresh --dry-run
    check 'the dry run of a refresh changes no data' eval '[[ $CODE == 0 ]] && equal "$(rows)" ""'
    service refresh
    check 'refresh ends with 0 and the new data is there' eval '[[ $CODE == 0 ]] && equal "$(rows)" 1,2,3'
    check 'the report is in the folder of the service' server test -s /opt/perodua-rp/reports/last.json
    source_sql 'INSERT INTO part VALUES (4)' > /dev/null
    maintain 'CREATE DATABASE rp_scratch'
    maintain "UPDATE pg_database SET datconnlimit=-2 WHERE datname='rp_scratch'"
    check 'control: the database of a stopped refresh is not valid' equal "$(maintain "$NOT_VALID")" rp_scratch
    service refresh
    check 'a second refresh takes the new row' equal "$(rows)" 1,2,3,4
    check 'a refresh removes the database that a stopped one left' equal "$(maintain "$NOT_VALID")" ''
fi

printf '\n== page sets\n'
BEFORE=$(rows)
service update --config /lab/without-other --release /lab/a.env
check 'a page set that the release does not have is refused' eval '[[ $CODE == 1 ]] && has "This release has no page set other. Its page sets are: lookups"'
service update --config /lab/without-stock --release /lab/a.env
check 'an update with a page set to leave out loads nothing' eval '[[ $CODE == 0 ]] && has "Left out: stock" && equal "$(rows)" "$BEFORE"'
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    service refresh
    check 'the page set reaches the refresh' eval '[[ $CODE == 0 ]] && has "This refresh leaves out: stock, and so also claims" && server grep -q -e --without /opt/perodua-rp/reports/last.json'
    service refresh --all
    check '--all loads all page sets' eval '[[ $CODE == 0 ]] && ! server grep -q -e --without /opt/perodua-rp/reports/last.json'
fi
service update --config /lab/without-none --release /lab/a.env
service status
check 'an empty setting leaves out nothing' lacks "$OUT" 'Left out:'
KEPT=$(rp_compose run -d --no-deps -T refresh --source odoo --scope demo --company 1 --report /reports/check.json --dry-run 2> /dev/null | tail -n 1)
server docker wait "$KEPT" > /dev/null
REFRESH_LOG=$(server docker logs "$KEPT" 2>&1)
INSPECTED+=$(server docker inspect "$KEPT")
server docker rm "$KEPT" > /dev/null
BEFORE=$(rows)
source_sql 'ALTER TABLE part RENAME TO gone' > /dev/null
service refresh
check 'a failed refresh ends with 1 and keeps the data' eval '[[ $CODE == 1 ]] && has "The running data stays" && equal "$(rows)" "$BEFORE"'
check 'RP still answers after a failed refresh' equal "$(answers http://127.0.0.1:18762/rp/uiux/api/session/me)" 401
service status
check 'status names the failed refresh' has 'Refresh:  failed, '
source_sql 'ALTER TABLE gone RENAME TO part' > /dev/null

printf '\n== locks\n'
OWN_LOCK=/run/perodua-rp.lock
if server test -d /run/lock; then OWN_LOCK=/run/lock/perodua-rp.lock; fi
for file in /root/grey-oracle.lock /root/uat.lock "$OWN_LOCK"; do
    docker exec -d "$ENGINE" flock "$file" sleep 8
    sleep 1
    service refresh
    check "no refresh starts while $file is held" eval '[[ $CODE == 3 ]] && equal "$(rows)" "$BEFORE"'
    sleep 9
done

if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    service refresh --timer
    check 'the timer has nothing to do when a good refresh ended in the last 3 hours' eval '[[ $CODE == 0 ]] && has "nothing to do"'
fi
server sh -c 'cp /opt/perodua-rp/rp-service.env /lab/saved.env; sed -i "s/^RP_FREE_DISK=.*/RP_FREE_DISK=99999g/" /opt/perodua-rp/rp-service.env'
service refresh
check 'a refresh needs the free space of RP_FREE_DISK' eval '[[ $CODE == 1 ]] && has "RP_FREE_DISK needs 102398976 MB" && equal "$(rows)" "$BEFORE"'
server cp /lab/saved.env /opt/perodua-rp/rp-service.env

printf '\n== users and keys\n'
service allow /lab/users
check 'allow loads two users' eval '[[ $CODE == 0 ]] && has "The list has 2 users"'
service allow /lab/wrong-users
check 'allow refuses a list that is not valid' eval '[[ $CODE == 1 ]] && has "The present list stays"'
jwks 2 > "$LAB/two.json"
chmod 0644 "$LAB/two.json"
docker cp "$LAB/two.json" "$ENGINE:/opt/app/jwks.json" > /dev/null
service keys
check 'keys reads the new key file' eval '[[ $CODE == 0 ]] && has "Public keys of the hub: 2"'
KEYS=$(server sha256sum /opt/perodua-rp/keys/jwks.json)
server sh -c 'cd /opt/app && docker compose stop web' > /dev/null 2>&1
service keys
check 'a hub that does not answer changes no key' eval '[[ $CODE == 1 ]] && equal "$(server sha256sum /opt/perodua-rp/keys/jwks.json)" "$KEYS"'
server sh -c 'cd /opt/app && docker compose start web' > /dev/null 2>&1

printf '\n== a second service at the same time\n'
FIRST=$(first_state)
uat install --config /lab/settings-uat --release /lab/a.env
check 'the second service installs beside the first one' equal "$CODE" 0
check 'the second service answers on its own port and path' equal "$(answers http://127.0.0.1:18763/uat-rp/uiux/api/session/me)" 401
check 'the pages of the second service answer 200' equal "$(answers http://127.0.0.1:18763/uat-rp/app/)" 200
check 'the second service has nothing on the path of the first one' equal "$(answers http://127.0.0.1:18763/rp/app/)" 404
check 'the second service has its own volumes' equal \
    "$(server docker volume ls --filter "label=com.docker.compose.project=$UAT" --format '{{.Name}}' | sort | tr '\n' ' ')" "${UAT}_app ${UAT}_data ${UAT}_owner "
check 'the database of the second service is only in its own network' equal \
    "$(server docker inspect -f '{{range $name, $all := .NetworkSettings.Networks}}{{$name}} {{end}}' "$(container db "$UAT")")" "${UAT}_data "
check 'the first service did not change' equal "$(first_state)" "$FIRST"
service status --dir "$UAT_DIR"
check 'a folder with the wrong project is refused' eval '[[ $CODE == 2 ]] && has "belongs to the project $UAT"'
uat allow /lab/users-uat
check 'each service has its own users' eval '[[ $CODE == 0 ]] && server grep -qx RP_HUB_SUBJECTS=9 $UAT_DIR/subjects && server grep -qx RP_HUB_SUBJECTS=7,12 /opt/perodua-rp/subjects'
check 'the second service reads the database of its App' eval 'server grep -qx RP_SOURCE_DATABASE=perodua_uat $UAT_DIR/compose.env'
BEFORE_UAT=$(rows "$UAT")
for file in "${OWN_LOCK%perodua-rp.lock}perodua-rp-loads.lock" /root/grey-oracle.lock /root/uat.lock; do
    docker exec -d "$ENGINE" flock "$file" sleep 30
    sleep 1
    service refresh
    check "no refresh of the first service starts while $file is held" eval '[[ $CODE == 3 ]] && equal "$(rows)" "$BEFORE"'
    uat refresh
    check "no refresh of the second service starts while $file is held" eval '[[ $CODE == 3 ]] && equal "$(rows "$UAT")" "$BEFORE_UAT"'
    wait_for 60 lock_free "$file" || stop "The lock $file stays"
done
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    docker exec -d "$SOURCE" psql -U postgres -d demo -c BEGIN -c 'LOCK TABLE part' -c 'SELECT pg_sleep(60)' -c COMMIT
    sleep 1
    docker exec -d "$ENGINE" env "${TIMES[@]}" bash /kit/scripts/rp-service.sh refresh --unit-dir /root/units
    check 'control: a refresh of the first service runs' wait_for 40 load_runs perodua-rp
    uat refresh
    check 'no refresh of the second service starts while one of the first service runs' eval \
        '[[ $CODE == 3 ]] && has "of the other RP service runs" && load_runs perodua-rp && ! load_runs "$UAT"'
    check 'the refresh of the first service comes to its end' eval 'wait_for 150 lock_free "$OWN_LOCK" && server grep -qx RESULT=done /opt/perodua-rp/last-refresh'
    uat refresh
    check 'the second service then loads the data of its own App' eval '[[ $CODE == 0 ]] && equal "$(rows "$UAT")" 11,12 && equal "$(rows)" "$BEFORE"'
else
    uat_sql postgres "COMMENT ON DATABASE rp IS '{\"schema\": \"rp.refresh-database/1\", \"live\": \"rp\", \"kind\": \"viewer\", \"run\": \"check\"}'"
fi

printf '\n== backup and restore\n'
FIRST=$(first_state)
BEFORE_UAT=$(rows "$UAT")
SCHEMA=$(uat_schema)
check 'control: the schema of the second service is read' eval '((${#SCHEMA} > 500))'
uat backup --dry-run
check 'the dry run of a backup writes no file' eval '[[ $CODE == 0 ]] && ! server test -e $UAT_DIR/backups'
uat backup
FILE=$(server sh -c "ls $UAT_DIR/backups") || FILE=''
check 'backup writes one file' eval '[[ $CODE == 0 && $FILE == perodua-rp-uat-*.tar.gz && $FILE != *[[:space:]]* ]]'
check 'only root can read the backup' equal "$(server stat -c '%U %a' "$UAT_DIR/backups" "$UAT_DIR/backups/$FILE" | tr '\n' ' ')" 'root 700 root 600 '
ROLES=$(server tar -xzOf "$UAT_DIR/backups/$FILE" roles.sql) || ROLES=''
check 'the backup has the roles without a password' eval '[[ $ROLES == *"CREATE ROLE rp_app;"* && $ROLES != *PASSWORD* && $ROLES != *SCRAM* ]]'
uat status
check 'status shows the last good backup' eval 'has "Backup:   done, " && has "files in $UAT_DIR/backups: 1"'
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    source_sql 'INSERT INTO part VALUES (13)' perodua_uat > /dev/null
    uat refresh
    check 'control: the data changes after the backup' equal "$(rows "$UAT")" 11,12,13
fi
uat_sql rp 'CREATE TABLE public.kit_after_backup(id int)'
uat restore "$FILE" --dry-run
check 'the dry run of a restore loads the backup and removes it again' eval \
    '[[ $CODE == 0 ]] && has "The running data did not change" && equal "$(later_table rp)" t && equal "$(uat_sql postgres "SELECT count(*) FROM pg_database WHERE datname = \$\$rp_restore\$\$")" 0'
server sh -c "head -c 2000 '$UAT_DIR/backups/$FILE' > /lab/damaged.tar.gz"
uat restore /lab/damaged.tar.gz
check 'a damaged file changes nothing' eval '[[ $CODE == 1 ]] && has "The running data stays" && equal "$(later_table rp)" t'
service restore "$UAT_DIR/backups/$FILE" --dry-run
check 'the first service refuses the backup of the second one' eval '[[ $CODE == 1 ]] && has "is from the project $UAT"'
KEPT_FILES=$(server sh -c "find $UAT_DIR -type f -exec sha256sum {} + | sort")
source_sql "SET ROLE odoo; CREATE TABLE perodua_domain_owner(domain text, owner text); INSERT INTO perodua_domain_owner VALUES ('forecast', 'rp'), ('seasons', 'odoo')" perodua_uat > /dev/null
for more in '' --dry-run; do
    uat restore "$FILE" $more
    check "no restore starts while Odoo says that RP owns a domain ($more)" eval \
        '[[ $CODE == 1 ]] && has "Owner in Odoo: forecast rp, seasons odoo. Owner in RP: odoo. A restore needs" && has "back --domain forecast --project $UAT, then" && ! has "--rp-lost" && equal "$(later_table rp)" t'
done
source_sql 'ALTER TABLE perodua_domain_owner RENAME COLUMN owner TO gone' perodua_uat > /dev/null
uat restore "$FILE"
check 'no restore starts without the answer of Odoo' eval '[[ $CODE == 1 ]] && has "Owner in Odoo: no answer. Owner in RP: odoo. " && equal "$(later_table rp)" t'
source_sql "ALTER TABLE perodua_domain_owner RENAME COLUMN gone TO owner; UPDATE perodua_domain_owner SET owner = 'odoo'" perodua_uat > /dev/null
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    uat_sql rp "INSERT INTO rp.domain_owner VALUES (gen_random_uuid(), 'forecast', 'rp', now())"
    uat restore "$FILE"
    check 'no restore starts while RP says that it owns a domain' eval '[[ $CODE == 1 ]] && has "Owner in RP: forecast rp. A restore needs" && equal "$(later_table rp)" t'
fi
check 'a refused restore changes no file' equal "$(server sh -c "find $UAT_DIR -type f -exec sha256sum {} + | sort")" "$KEPT_FILES"
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    WAY=${OUT##*then sudo docker compose } WAY=${WAY%%, then *}
    uat stop
    read -r -a WAY <<< "$WAY"
    run docker compose "${WAY[@]}"
    check 'the way that the refusal names starts only the database' eval \
        '[[ $CODE == 0 ]] && equal "$(server docker ps --filter "label=com.docker.compose.project=$UAT" --format "{{.Label \"com.docker.compose.service\"}}")" db'
    wait_for 60 uat_sql rp 'SELECT 1' || stop 'The database of the second service does not start'
    uat restore "$FILE"
    check 'no restore starts while only the database runs and says rp' eval '[[ $CODE == 1 ]] && has "Owner in RP: forecast rp. A restore needs"'
    uat_sql rp "UPDATE rp.domain_owner SET owner = 'odoo'"
    uat update --release /lab/a.env
    check 'the pages of the second service come back after it' equal "$(answers http://127.0.0.1:18763/uat-rp/uiux/api/session/me)" 401
fi
uat restore "$FILE"
check 'restore puts the backup into service and keeps the data before it' eval '[[ $CODE == 0 ]] && equal "$(later_table rp)" f && equal "$(later_table rp_previous)" t'
check 'the restored database has the same tables, rights and policies' equal "$(uat_schema)" "$SCHEMA"
if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
    check 'the rows of the backup are back' equal "$(rows "$UAT")" "$BEFORE_UAT"
    check 'the users of today stay after a restore' equal "$(uat_sql rp 'SELECT name FROM kit_check.subject')" 9
    uat refresh
    check 'a refresh works after a restore' equal "$(rows "$UAT")" 11,12,13
fi
check 'the second service answers after a restore' equal "$(answers http://127.0.0.1:18763/uat-rp/uiux/api/session/me)" 401
for kind in owner app; do
    secret=$(server cut -d: -f5 "/var/lib/docker/volumes/${UAT}_$kind/_data/pgpass")
    check "the $kind password of the second service is in no output" eval '((${#secret} >= 32)) && lacks "$ALL_OUTPUT" "$secret"'
done
uat uninstall --purge --confirm "$UAT"
check 'a purge of the second service keeps its backup and the images of the first one' eval \
    '[[ $CODE == 0 ]] && has "The backups stay in" && server test -s "$UAT_DIR/backups/$FILE" && server docker image inspect "$REFRESH_A" > /dev/null'
uat install --config /lab/settings-uat --release /lab/a.env
uat restore "$FILE"
check 'a new database server with new passwords takes the backup' eval '[[ $CODE == 0 ]] && equal "$(uat_schema)" "$SCHEMA"'
check 'the new service answers after the restore' equal "$(answers http://127.0.0.1:18763/uat-rp/uiux/api/session/me)" 401
uat uninstall --purge --confirm "$UAT"
check 'the second service leaves no container, network or volume' equal \
    "$(server docker ps -aq --filter "label=com.docker.compose.project=$UAT")$(server docker network ls -q --filter "label=com.docker.compose.project=$UAT")$(server docker volume ls -q --filter "label=com.docker.compose.project=$UAT")" ''
check 'the first service did not change in all these steps' equal "$(first_state)" "$FIRST"

printf '\n== update\n'
service update --release /lab/b.env
check 'update runs the new image and keeps the data' eval '[[ $CODE == 0 ]] && equal "$(server docker inspect -f "{{.Config.Image}}" "$(container api)")" "$SERVICE_B" && equal "$(rows)" "$BEFORE"'
service update --release /lab/c.env
check 'a release that does not start gives way to the last good one' eval \
    '[[ $CODE == 1 ]] && has "The last good release runs again" && equal "$(server docker inspect -f "{{.Config.Image}}" "$(container api)")" "$SERVICE_B"'
check 'RP answers after the switch back' equal "$(answers http://127.0.0.1:18762/rp/uiux/api/session/me)" 401
service update --release /lab/d.env
check 'a release whose database does not start gives way to the last good one' eval \
    '[[ $CODE == 1 ]] && has "The last good release runs again" && equal "$(server docker inspect -f "{{.Config.Image}}" "$(container db)")" "$DB_PIN"'
check 'the data is still there after the switch back' equal "$(rows)" "$BEFORE"
service stop
check 'stop leaves no running container' equal "$(server docker ps -q --filter label=com.docker.compose.project=perodua-rp)" ''
service allow /lab/users
check 'allow on a stopped service ends at once' eval '[[ $CODE == 1 ]] && has "does not run"'
service update --release /lab/b.env
check 'update starts a stopped service' equal "$CODE" 0

printf '\n== the worker\n'
BEFORE=$(rows)
API=$(server docker inspect -f '{{.State.StartedAt}}' "$(container api)")
same_api() { equal "$(server docker inspect -f '{{.State.StartedAt}}' "$(container api)")" "$API"; }
if ! server grep -qx '  worker:' /kit/scripts/rp-service/beside.yml; then
    service update --config /lab/worker-on --release /lab/b.env
    check 'a release without a worker is named, and nothing changes' eval '[[ $CODE == 1 ]] && has "has no worker, and RP_WORKER is on" && same_api'
fi
IN=/kit-worker
service update --config /lab/worker-on --release /lab/b.env
check 'the worker needs the key of the Gateway' eval '[[ $CODE == 1 ]] && has "the key of the Gateway is missing" && same_api'
save_key wrong-key perodua-rp
check 'an input of two lines is no key' eval '[[ $CODE == 1 ]] && has "is not one line login:password"'
save_key dev-key perodua-rp
check 'gateway-key saves the key for the user of the containers only' eval \
    '[[ $CODE == 0 ]] && equal "$(server stat -c "%u %a" /var/lib/docker/volumes/perodua-rp_gateway/_data/key)" "10001 400"'
service status
check 'status says only that the key is there' eval 'has "Gateway key: there" && has "Worker:   off"'
service update --config /lab/worker-on --release /lab/b.env
check 'the worker needs the odoo container of its App' eval '[[ $CODE == 1 ]] && has "does not run one odoo container" && same_api'
WORKS=0
! server docker run --rm --network none --entrypoint python "$REFRESH_B" -m rp.forecast.worker --help > /dev/null 2>&1 || WORKS=1
for app in app app-uat; do gateway "$app" up -d > /dev/null 2>&1 || stop "The Gateway of /opt/$app does not start"; done
check 'the App takes the saved key and refuses a wrong one' eval 'wait_for 60 proven && has "takes the saved key of dev-feed@example.com"'
save_key other-key perodua-rp
service tool gateway
check 'a saved key that the App refuses is an error' eval '[[ $CODE == 1 ]] && has "Odoo refuses the saved key of dev-feed@example.com"'
check 'the proof leaves no container' equal "$(server docker ps -aq --filter volume=perodua-rp_gateway)" ''
save_key dev-key perodua-rp
if ((WORKS == 0)); then
    service update --config /lab/worker-on --release /lab/b.env
    check 'an image without a worker is named, and nothing changes' eval '[[ $CODE == 1 ]] && has "has no worker, and RP_WORKER is on" && same_api'
else
    service update --config /lab/worker-on --release /lab/b.env
    check 'update starts the worker' eval '[[ $CODE == 0 && $(life) == "running "* ]]'
    ID=$(container worker)
    check 'the worker is in the own network of its App' equal \
        "$(server docker inspect -f '{{range $name, $all := .NetworkSettings.Networks}}{{$name}} {{end}}' "$ID")" 'app_default perodua-rp_data perodua-rp_source '
    check 'the memory limit of the worker' equal "$(server docker inspect -f '{{.HostConfig.Memory}}' "$ID")" 536870912
    check 'the kernel stops the worker before the App, with 1 CPU and 100 processes' equal "$(server docker inspect -f "$LIMITS" "$ID")" '1000 1000000000 100'
    service status
    check 'status shows the worker' eval 'has "Worker:   on, running since" && has "worker 512m"'
    uat install --config /lab/settings-uat --release /lab/b.env
    save_key uat-key "$UAT"
    uat update --config /lab/worker-on --release /lab/b.env
    check 'the second service has a worker of its own' eval '[[ $CODE == 0 && $(life "$UAT") == "running "* ]]'
    check 'the worker of the second service is in the network of the other App' equal \
        "$(server docker inspect -f '{{range $name, $all := .NetworkSettings.Networks}}{{$name}} {{end}}' "$(container worker "$UAT")")" "app-uat_default ${UAT}_data ${UAT}_source "
    if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
        check 'the worker reaches the Gateway of its App' wait_for 60 arrives app dev dev-feed@example.com
        check 'the worker of the second service reaches the Gateway of the other App' wait_for 60 arrives app-uat uat uat-feed@example.com
        check 'no worker reaches the App of the other service' eval 'lacks "$(batches app)" uat-feed && lacks "$(batches app-uat)" dev-feed'
    fi
    LOGS_OF_UAT=$(server docker logs "$(container worker "$UAT")" 2>&1) || true
    uat uninstall --purge --confirm "$UAT"
    check 'a purge of the second service removes the volume of its key' equal "$(server docker volume ls -q --filter "label=com.docker.compose.project=$UAT")" ''
    check 'the network of the App stays' eval 'server docker network inspect app-uat_default > /dev/null'

    LIFE=$(life)
    if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
        service refresh --no-calculate
        check 'a refresh does not stop the worker' eval '[[ $CODE == 0 ]] && equal "$(life)" "$LIFE"'
        check 'the option --no-calculate reaches the refresh' eval 'server grep -q -e --no-calculate /opt/perodua-rp/reports/last.json'
    fi
    service refresh --with-roll-lock
    check '--with-roll-lock needs a lock that somebody holds' eval '[[ $CODE == 1 ]] && has "needs a caller that holds the lock of the rolls"'
    server touch /root/grey-oracle.lock
    run env "${TIMES[@]}" flock /root/grey-oracle.lock bash "$IN/scripts/rp-service.sh" refresh --with-roll-lock --unit-dir /root/units
    if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
        check 'the holder of the lock can refresh' equal "$CODE" 0
    else
        check 'the holder of the lock comes to the refresh' eval '[[ $CODE != 3 ]] && lacks "$OUT" "A roll holds"'
    fi

    service timer on alarms
    service alarms
    check 'a worker without a fault has no open alarm' eval '[[ $CODE == 0 ]] && server grep -q "\"open\": \[\]" /opt/perodua-rp/reports/alarms.json'
    if [[ -z ${RP_CHECK_REFRESH:-} ]]; then
        gateway app stop > /dev/null 2>&1
        wait_for 60 worker_says 'ALARM forecast-feed SILENT' || true
        service alarms
        check 'an App that does not answer is one line of the alarms' equal "$(grep -c SILENT <<< "$OUT")" 1
        service status
        check 'status shows the open alarm' eval 'has "Alarms:   1 open" && has "SILENT since"'
        gateway app up -d --force-recreate > /dev/null 2>&1
        wait_for 60 worker_says 'CLEAR forecast-feed SILENT' || true
        service alarms
        check 'the worker finds the new container of its App' eval 'has "CLEAR forecast-feed SILENT" && arrives app dev dev-feed@example.com'
        service status
        check 'the alarm is closed' has 'Alarms:   0 open'

        service tool guard state --domain forecast
        check 'the guard is off' eval '[[ $CODE == 0 ]] && equal "$(last_line)" off'
        service tool guard on --domain forecast --wait 30
        check 'the guard goes on in the database of the App' eval '[[ $CODE == 0 ]] && equal "$(last_line)" on && equal "$(source_sql "SELECT domain FROM kit_guard")" forecast'
        service tool guard off --domain forecast --dry-run
        check 'a dry run does not change the guard' eval '[[ $CODE == 0 ]] && equal "$(source_sql "SELECT domain FROM kit_guard")" forecast'
        service tool guard off --domain forecast
        check 'the guard goes off' eval '[[ $CODE == 0 ]] && equal "$(source_sql "SELECT count(*) FROM kit_guard")" 0'
        service tool comparison
        check 'a comparison without a difference ends with 0' eval '[[ $CODE == 0 ]] && has "\"different\": 0"'
        source_sql 'INSERT INTO part VALUES (99)' > /dev/null
        service tool comparison --last
        check 'a difference ends with 4' eval '[[ $CODE == 4 ]] && has "\"different\": 1" && has "\"--last\""'
        service tool proof show
        check 'a service without a proof says so' eval '[[ $CODE == 1 ]] && has "There is no proof"'
        service tool proof add /lab/result.json
        check 'a result goes into the proof' eval '[[ $CODE == 0 ]] && has "\"events\": 1"'
        service tool proof show
        check 'the proof has the result' eval '[[ $CODE == 0 ]] && has "\"events\": 1" && ! server test -e /opt/perodua-rp/reports/.proof-result.json'

        rp_sql "INSERT INTO rp.domain_owner VALUES (gen_random_uuid(), 'forecast', 'rp', '2026-12-27 05:00:00+00')"
        rp_sql "INSERT INTO rp.forecast_outbox VALUES ('waiting', NULL)"
        service tool sql owner
        check 'a question gives one JSON line' equal "$(last_line)" '{"forecast": {"owner": "rp", "since": "2026-12-27T05:00:00Z"}}'
        service tool sql waiting
        check 'the rows that wait are counted' has '"waiting": 1'
        service tool sql runs
        check 'the open runs are counted' equal "$(last_line)" '{"open": 0, "names": []}'
        service tool sql number
        check 'the highest number is there' equal "$(last_line)" '{"forecast": 0}'
        service owner forecast odoo
        check 'the owner stays while the pages are open' eval '[[ $CODE == 1 ]] && has "The pages of RP are open"'
        LIFE=$(life)
        service api stop
        check 'api stop takes the pages away and the worker goes on' eval \
            '[[ $CODE == 0 ]] && equal "$(answers http://127.0.0.1:18762/rp/uiux/api/session/me)" 502 && equal "$(life)" "$LIFE"'
        service owner forecast odoo
        check 'the owner stays while a row waits' eval '[[ $CODE == 1 ]] && has "1 rows that wait" && equal "$(rp_sql "SELECT owner FROM rp.domain_owner")" rp'
        rp_sql 'DELETE FROM rp.forecast_outbox'
        service owner forecast odoo --dry-run
        check 'a dry run does not change the owner' eval '[[ $CODE == 0 ]] && equal "$(rp_sql "SELECT owner FROM rp.domain_owner")" rp'
        service owner forecast odoo
        check 'the owner goes back' eval '[[ $CODE == 0 ]] && equal "$(rp_sql "SELECT owner FROM rp.domain_owner")" odoo'
        service api start
        check 'api start brings the pages back' eval '[[ $CODE == 0 ]] && equal "$(answers http://127.0.0.1:18762/rp/uiux/api/session/me)" 401'
        source_sql 'DELETE FROM part WHERE id = 99' > /dev/null

        service backup
        FILE=$(server sh -c 'ls /opt/perodua-rp/backups') || FILE=''
        LIFE=$(life)
        service restore "$FILE"
        check 'the worker is away for the swap of a restore and comes back' eval '[[ $CODE == 0 && $(life) == "running "* && $(life) != "$LIFE" ]]'
        server rm -rf /opt/perodua-rp/backups /opt/perodua-rp/last-backup /opt/perodua-rp/last-restore
    fi
    KEPT_LOGS=$LOGS_OF_UAT$(batches app)$(server docker logs "$(container worker)" 2>&1) || true
    INSPECTED+=$(server docker inspect "$(container worker)") || true
    WORKER_ID=$(container worker) DB_ID=$(container db)
    service stop
    ended() { server docker inspect -f '{{.State.FinishedAt}}' "$1"; }
    check 'stop ends the worker before the database' eval '[[ $CODE == 0 && $(ended "$WORKER_ID") < $(ended "$DB_ID") ]]'
    service update --release /lab/b.env
    check 'update starts the worker again' eval '[[ $CODE == 0 && $(life) == "running "* ]]'
    service timer off alarms
    service update --config /lab/worker-off --release /lab/b.env
    check 'RP_WORKER=off removes the worker' eval '[[ $CODE == 0 ]] && equal "$(server docker ps -aq --filter label=com.docker.compose.project=perodua-rp --filter label=com.docker.compose.service=worker)" ""'
    check 'the data is still there' equal "$(rows)" "$BEFORE"
fi
for app in app app-uat; do gateway "$app" rm --stop --force > /dev/null 2>&1 || stop "The Gateway of /opt/$app stays"; done
IN=/kit

printf '\n== secrets\n'
check 'control: the log of a refresh container is kept' eval '((${#REFRESH_LOG} > 10))'
IDS=$(server docker ps -aq --filter label=com.docker.compose.project=perodua-rp)
LOGS=$REFRESH_LOG${KEPT_LOGS:-}
for id in $IDS; do
    INSPECTED+=$(server docker inspect "$id")
    LOGS+=$(server docker logs "$id" 2>&1)
done
FILES=$(server sh -c 'find /opt/perodua-rp -type f -exec cat {} +' | tr -d '\0')
for kind in source owner app gateway; do
    case $kind in
        source) secret=$PASSWORD ;;
        gateway) secret=$(server cut -d: -f2 /var/lib/docker/volumes/perodua-rp_gateway/_data/key) ;;
        *) secret=$(server cut -d: -f5 "/var/lib/docker/volumes/perodua-rp_$kind/_data/pgpass") ;;
    esac
    check "the $kind password has 32 characters or more" eval '((${#secret} >= 32))'
    check "docker inspect does not show the $kind password" lacks "$INSPECTED" "$secret"
    check "the logs do not show the $kind password" lacks "$LOGS" "$secret"
    check "no output of the script shows the $kind password" lacks "$ALL_OUTPUT" "$secret"
    check "no file of the service holds the $kind password" lacks "$FILES" "$secret"
done

printf '\n== uninstall\n'
service uninstall
check 'uninstall without --confirm changes nothing' eval '[[ $CODE == 2 ]] && [[ -n $(container web) ]]'
service uninstall --confirm perodua-rp
check 'uninstall leaves no container and no network' eval \
    '[[ $CODE == 0 ]] && equal "$(server docker ps -aq --filter label=com.docker.compose.project=perodua-rp)$(server docker network ls -q --filter label=com.docker.compose.project=perodua-rp)" ""'
service install --release /lab/b.env
check 'a new install finds the data and the users again' eval '[[ $CODE == 0 ]] && equal "$(rows)" "$BEFORE" && server grep -qx RP_HUB_SUBJECTS=7,12 /opt/perodua-rp/subjects'
service uninstall --purge --confirm perodua-rp
check 'uninstall --purge leaves only the web image of the App' equal "$(server docker image ls -q --no-trunc | sort -u)" "${WEB_PIN#*@}"
check 'uninstall --purge leaves no volume and no folder' eval \
    '[[ $CODE == 0 ]] && equal "$(server docker volume ls -q --filter label=com.docker.compose.project=perodua-rp)" "" && ! server test -e /opt/perodua-rp'
check 'the web container of the App still runs' eval '[[ -n $(server docker ps -q --filter label=com.docker.compose.project.working_dir=/opt/app) ]]'

printf '\n%s passed, %s failed\n' "$PASSED" "$FAILED"
((FAILED == 0))
