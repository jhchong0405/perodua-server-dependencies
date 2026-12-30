#!/usr/bin/env bash
set +x
set -euo pipefail
export LC_ALL=C

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
KIT_DIR=$SCRIPT_DIR/rp-service
REPO=$HOME/Desktop/perodua
REPOSITORY=perodua-deploy.novutal.com/rp-service
DATABASE=postgres:16@sha256:ecbbbb0453093dc78b6b392958709fe7a7c631c1e860f0123ef4938c2c5246ea
PLATFORM=linux/amd64
APP_FILES="beside.yml beside.conf.template bootstrap.sql"
COMMAND='' COMMIT='' SHA='' BRANCH='' DRY_RUN=0 WORK=''

usage() {
    cat <<HELP
Usage, on the Mac:
       bash rp-image.sh build COMMIT [--branch NAME] [--repo DIR] [--dry-run]
       bash rp-image.sh files COMMIT [--branch NAME] [--repo DIR] [--dry-run]

build      Builds the images of the RP service for $PLATFORM from a commit of the
           application that is on origin/master: the stages application and refresh
           of rp/Dockerfile, and the database image (PostgreSQL 16 by digest). It
           pushes them to $REPOSITORY with the
           saved Docker login of this Mac, reads the digests back and prints the
           lines for rp-service/release.env. It stops when the files of the
           application in rp-service/ are not those of the commit.
files      Copies rp/beside.yml, rp/beside.conf.template and rp/bootstrap.sql of
           the commit into rp-service/, writes their hashes to files.sha256 and
           the commit without images to release.env. RP_ORACLE_QUERIES in that file
           has the digest of each demand query in the Oracle adapter of the commit:
           RP reads Oracle only with these queries. Commit the result, then run
           build.
--branch   Takes a commit of the pushed branch NAME that is not on origin/master
           yet, for a tested release that does not wait for its merge. The commit
           must hold origin/master and have the same files in rp/migrations: a
           migration that changes later would stop each following release.
--repo     The clone of the application (default ~/Desktop/perodua). Only git
           objects are read from it, never its working files.
--dry-run  Makes all checks and prints what the command would do. It builds,
           pushes and writes nothing.
This script asks no question. Exit codes: 0 done; 1 error; 2 usage.
HELP
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s (see: bash rp-image.sh --help)\n' "$*" >&2; exit 2; }
cleanup() { [ -z "$WORK" ] || rm -rf -- "${WORK:?}"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

app() { git -C "$REPO" "$@"; }
hash_of() { shasum -a 256 | cut -c1-64; }

take_lock() {
    exec 8>> "${TMPDIR:-/tmp}/rp-image.lock"
    python3 -c 'import fcntl; fcntl.flock(8, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2> /dev/null \
        || die 'Another run of rp-image.sh works on this Mac. Nothing was changed'
}

migrations() {
    mkdir "$2"
    app archive --format=tar "$1" rp/migrations | tar -x -C "$2" || die "The commit $1 has no rp/migrations"
}

check_commit() {
    local master=refs/rp-image/master tip=refs/rp-image/master
    set -- "+refs/heads/master:$master"
    if [ -n "$BRANCH" ]; then
        [ -z "$(app rev-parse --show-prefix)" ] || die "--repo must be the root of the clone: $REPO"
        tip=refs/rp-image/branch
        set -- "$@" "+refs/heads/$BRANCH:$tip"
    fi
    app fetch --quiet --no-write-fetch-head origin "$@" < /dev/null || die "Cannot read origin/${BRANCH:-master} of $REPO"
    SHA=$(app rev-parse --verify --quiet "$COMMIT^{commit}") || die "$COMMIT is not a commit of $REPO"
    app merge-base --is-ancestor "$SHA" "$tip" || die "The commit $SHA is not on origin/${BRANCH:-master}"
    if [ -n "$BRANCH" ]; then
        app merge-base --is-ancestor "$master" "$SHA" || die "The commit $SHA does not hold origin/master"
        migrations "$master" "$WORK/migrations-master"
        migrations "$SHA" "$WORK/migrations-commit"
        diff -r "$WORK/migrations-master" "$WORK/migrations-commit" > /dev/null || die "The commit $SHA has other migrations than origin/master: merge it first"
    fi
    local file stage
    for file in $APP_FILES Dockerfile Dockerfile.dockerignore; do
        app cat-file -e "$SHA:rp/$file" 2> /dev/null || die "The commit $SHA has no rp/$file"
    done
    for stage in application refresh; do
        app show "$SHA:rp/Dockerfile" | grep -E "^FROM .* AS $stage\$" > /dev/null || die "rp/Dockerfile of $SHA has no stage $stage"
    done
}

queries() {
    local folder=integrations/iss_oracle_adapter/iss_oracle_adapter found
    mkdir -p "$WORK/adapter"
    app archive --format=tar "$SHA" "$folder" 2> /dev/null | tar -x -C "$WORK/adapter" 2> /dev/null || die "The commit $SHA has no Oracle adapter"
    found=$(python3 -I -B - "$WORK/adapter/$folder" 2> "$WORK/queries.log" <<'READ'
import sys
from importlib import import_module
from types import ModuleType

package = ModuleType("adapter")
package.__path__ = [sys.argv[1]]
sys.modules["adapter"] = package
link = import_module("adapter.db_config").DEFAULT_DB_LINK_EBS
catalog = import_module("adapter.rp_datasets").RpCatalog(link)
names = [f"rp_pos_demand_{kind}{channel}" for kind in ("", "centre_") for channel in ("norm", "stkmon", "camp")]
print(",".join(f"{name}:{catalog.sha256(name)}" for name in names))
READ
) || die "The demand queries of $SHA cannot be read: $(tail -n 1 "$WORK/queries.log")"
    printf 'RP_ORACLE_QUERIES=%s\n' "$found"
}

different_files() {
    local file
    for file in $APP_FILES; do
        [ "$(app show "$SHA:rp/$file" | hash_of)" = "$(hash_of < "$KIT_DIR/$file")" ] || printf '%s ' "$file"
    done
}

cmd_files() {
    local file changed
    changed=$(different_files)
    changed=${changed% }
    if [ "$DRY_RUN" = 1 ]; then
        printf 'DRY-RUN: files would write the commit %s to %s and change these files: %s\n' "$SHA" "$KIT_DIR/release.env" "${changed:-none}"
        return 0
    fi
    for file in $APP_FILES; do app show "$SHA:rp/$file" > "$WORK/$file"; done
    (cd -- "$WORK" && for file in $APP_FILES; do printf '%s  %s\n' "$(hash_of < "$file")" "$file"; done > files.sha256)
    printf 'RP_COMMIT=%s\nRP_SERVICE_IMAGE=\nRP_REFRESH_IMAGE=\nRP_DB_IMAGE=\n' "$SHA" > "$WORK/release.env"
    queries >> "$WORK/release.env"
    for file in $APP_FILES files.sha256 release.env; do cp -- "$WORK/$file" "$KIT_DIR/$file"; done
    printf 'The files of %s are in %s. Changed: %s\n' "$SHA" "$KIT_DIR" "${changed:-none}"
}

build() {
    local tag=$1 log=$WORK/build.log
    shift
    printf 'Building %s\n' "$tag" >&2
    docker buildx build --platform "$PLATFORM" --provenance=false --sbom=false --output type=docker,oci-mediatypes=true \
        --label "org.opencontainers.image.revision=$SHA" --tag "$tag" --progress=plain "$@" > "$log" 2>&1 < /dev/null \
        || { tail -n 25 "$log" >&2; die "The build of $tag failed"; }
}
check_module() {
    docker run --rm --pull never --network none --platform "$PLATFORM" --entrypoint python "$1" -m "$2" --help > /dev/null 2> "$WORK/run.log" < /dev/null \
        || { tail -n 5 "$WORK/run.log" >&2; die "The image $1 does not start $2"; }
}
push() {
    local tag=$1 log=$WORK/push.log pushed read_back
    printf 'Pushing %s\n' "$tag" >&2
    docker push "$tag" > "$log" 2>&1 < /dev/null \
        || { tail -n 5 "$log" >&2; die "The push of $tag failed. When the registry refuses the login, the owner runs docker login ${REPOSITORY%%/*} on this Mac"; }
    pushed=$(sed -n 's/.*digest: \(sha256:[0-9a-f]\{64\}\).*/\1/p' "$log" | tail -n 1)
    read_back=sha256:$(docker buildx imagetools inspect --raw "$tag" < /dev/null | hash_of)
    [ -n "$pushed" ] && [ "$pushed" = "$read_back" ] || die "The registry gives $read_back for $tag, and the push gave ${pushed:-no digest}"
    printf '%s@%s' "$tag" "$pushed"
}

cmd_build() {
    local changed tag=$REPOSITORY:${SHA:0:12} service refresh database
    changed=$(different_files)
    changed=${changed% }
    [ -z "$changed" ] || die "These files in $KIT_DIR are not those of $SHA: $changed. Run: bash rp-image.sh files $SHA"
    if [ "$DRY_RUN" = 1 ]; then
        printf 'DRY-RUN: build would build for %s from %s and push:\n' "$PLATFORM" "$SHA"
        printf '  %s\n' "$tag (rp/Dockerfile, stage application)" "$tag-refresh (rp/Dockerfile, stage refresh)" "$tag-db ($DATABASE)"
        printf 'Nothing was built or pushed.\n'
        return 0
    fi
    queries > "$WORK/queries"
    docker info > /dev/null 2>&1 < /dev/null || die 'Docker does not answer on this Mac'
    mkdir "$WORK/source" "$WORK/database"
    app archive --format=tar "$SHA" | tar -x -C "$WORK/source"
    printf 'FROM %s\n' "$DATABASE" > "$WORK/database/Dockerfile"
    build "$tag" --file "$WORK/source/rp/Dockerfile" --target application "$WORK/source"
    build "$tag-refresh" --file "$WORK/source/rp/Dockerfile" --target refresh "$WORK/source"
    build "$tag-db" "$WORK/database"
    check_module "$tag" rp.beside
    check_module "$tag-refresh" rp.refresh
    service=$(push "$tag")
    refresh=$(push "$tag-refresh")
    database=$(push "$tag-db")
    printf 'Put these lines into %s:\n' "$KIT_DIR/release.env" >&2
    printf 'RP_COMMIT=%s\nRP_SERVICE_IMAGE=%s\nRP_REFRESH_IMAGE=%s\nRP_DB_IMAGE=%s\n' "$SHA" "$service" "$refresh" "$database"
    cat -- "$WORK/queries"
}

COMMAND=${1:-}
[ -n "$COMMAND" ] || { usage >&2; exit 2; }
shift
case $COMMAND in
    -h|--help|help) usage; exit 0 ;;
    build|files) ;;
    *) usage_error "Unknown command: $COMMAND" ;;
esac
while [ $# -gt 0 ]; do
    case $1 in
        --branch) [ $# -ge 2 ] || usage_error 'Missing value for --branch'
                  [[ $2 =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ && $2 != *..* ]] || usage_error 'Give the name of a branch'
                  BRANCH=$2; shift 2 ;;
        --repo) [ $# -ge 2 ] || usage_error 'Missing value for --repo'; REPO=$2; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -*) usage_error "Unknown option: $1" ;;
        *) [ -z "$COMMIT" ] || usage_error "Unknown argument: $1"; COMMIT=$1; shift ;;
    esac
done
[ -n "$COMMIT" ] || usage_error "$COMMAND needs a commit"
app rev-parse --git-dir > /dev/null 2>&1 || die "$REPO is not a git clone"
take_lock
WORK=$(mktemp -d)
check_commit
case $COMMAND in
    build) cmd_build ;;
    files) cmd_files ;;
esac
