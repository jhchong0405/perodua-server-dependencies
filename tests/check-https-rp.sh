#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

usage() {
    cat <<'TEXT'
docker run --rm -v "$PWD:/src:ro" ubuntu:24.04 bash /src/tests/check-https-rp.sh
The table of grey with the RP route on a real nginx, with echo servers in place of
the App (/dev on 8110, /uat on 8111) and of the RP web container (18762). It prints
ok or FAIL for each check and stops at the first FAIL. It needs internet for apt.
TEXT
}
[[ $# == 0 ]] || { usage; exit 2; }
[[ -f /.dockerenv ]] || { usage; exit 2; }

apt-get update -qq > /dev/null
apt-get install -y -qq openssl curl python3 iproute2 ca-certificates > /dev/null
cp -r /src/scripts /work
cd /work
STATE=/etc/perodua-https CONF=/etc/nginx/conf.d/perodua-https.conf
HOST=stgiss.perodua.com.my
TOKEN=eyJhbGciOiJSUzI1NiJ9.made-up-token
LOGS=(/var/log/nginx/access.log /var/log/nginx/error.log)
RESOLVE=()
for name in stgiss stgissrp stgisssp stgisscp; do
    RESOLVE+=(--resolve "$name.perodua.com.my:443:127.0.0.1" --resolve "$name.perodua.com.my:80:127.0.0.1")
done
step() { printf '\n### %s\n' "$*"; }
pass() { printf 'ok   %s\n' "$*"; }
fail() { printf 'FAIL %s\n' "$*"; exit 1; }
get() { curl --silent --cacert /ca/root.pem "${RESOLVE[@]}" --max-time 10 --output /tmp/body --write-out '%{http_code} %{redirect_url}' "$@" || true; }
expect() {
    local want=$1 got
    shift
    got="$(get "$@") $(head -c 300 /tmp/body | tr -d '\n')"
    if [[ $got == "$want"* ]]; then pass "${*: -1} -> ${got:0:140}"; else fail "${*: -1} -> $got (expected $want...)"; fi
}
in_logs() { grep -q -- "$1" "${LOGS[@]}"; }

cat > /echo.py <<'PY'
import http.server
import sys

PORT = int(sys.argv[1])


class Echo(http.server.BaseHTTPRequestHandler):
    def answer(self):
        size = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(size)
        status = 200
        if PORT == 18762 and not self.path.startswith(("/rp/app/", "/rp/uiux/api/")):
            status = 302 if self.path == "/rp/" else 404
        body = f"port={PORT} path={self.path} size={size} host={self.headers.get('Host')} origin={self.headers.get('Origin')}\n".encode()
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/rp/app/")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Echo).serve_forever()
PY
for port in 8000 8110 8797 18762; do python3 /echo.py "$port" & done
python3 /echo.py 8111 &
uat=$!

step 'the table of grey, a throwaway certificate and the RP route'
mkdir -p "$STATE" /ca
cp /src/tests/fixtures/grey-routes-1222.conf "$STATE/routes.conf"
bash https.sh csr > /dev/null
openssl req -x509 -newkey rsa:2048 -nodes -keyout /ca/root.key -out /ca/root.pem -subj '/CN=Check Root' -days 30 \
    -addext basicConstraints=critical,CA:TRUE 2> /dev/null
printf 'basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n' > /ca/int.ext
openssl req -new -newkey rsa:2048 -nodes -keyout /ca/int.key -out /ca/int.csr -subj '/CN=Check Intermediate' 2> /dev/null
openssl x509 -req -in /ca/int.csr -CA /ca/root.pem -CAkey /ca/root.key -CAcreateserial -days 30 -extfile /ca/int.ext -out /ca/int.pem 2> /dev/null
openssl x509 -req -in "$STATE/request.csr" -CA /ca/int.pem -CAkey /ca/int.key -CAcreateserial -days 60 -copy_extensions copyall \
    -out /ca/leaf.pem 2> /dev/null
bash https.sh install-cert /ca/leaf.pem /ca/int.pem | tail -n 1
bash https.sh apply > /dev/null
nginx -t 2> /dev/null && pass 'nginx -t accepts the file of the live table' || fail 'nginx -t refuses the file of the live table'
cp "$CONF" /tmp/live.conf
printf '%s /rp/ 18762 http,rp\n' "$HOST" >> "$STATE/routes.conf"
bash https.sh apply | grep 'RP: request bodies' && pass 'apply names the RP route' || fail 'apply does not name the RP route'
nginx -t 2> /dev/null && pass 'nginx -t accepts the file with the RP route' || fail 'nginx -t refuses the file with the RP route'

step 'the closed /dev pages stay closed'
for scheme in https http; do
    expect '302 ' "$scheme://$HOST/dev/app/"
    expect "302 $scheme://$HOST/uat/app/" "$scheme://$HOST/dev/app/"
    expect "302 $scheme://$HOST/uat/app/orders?a=1" "$scheme://$HOST/dev/app/orders?a=1"
    expect "302 $scheme://$HOST/uat/app/" "$scheme://$HOST/dev/web/login"
    expect '200  port=8110 path=/dev/app/?continue=handover&c=1' "$scheme://$HOST/dev/app/?continue=handover&c=1"
    expect '200  port=8110 path=/dev/uiux/api/oidc/jwks' "$scheme://$HOST/dev/uiux/api/oidc/jwks"
done

step 'the RP route'
for scheme in https http; do
    expect "302 $scheme://$HOST/rp/app/" "$scheme://$HOST/rp/"
    expect "200  port=18762 path=/rp/app/ size=0 host=$HOST origin=None" "$scheme://$HOST/rp/app/"
    expect '404 ' "$scheme://$HOST/rp/v1/catalog/parts"
    head -c 66560 /dev/zero > /tmp/65k
    head -c 65536 /dev/zero > /tmp/64k
    expect '413 ' --data-binary @/tmp/65k "$scheme://$HOST/rp/uiux/api/handover/callback"
    expect "200  port=18762 path=/rp/uiux/api/handover/callback size=65536 host=$HOST origin=https://$HOST" \
        --data-binary @/tmp/64k --header "Origin: https://$HOST" "$scheme://$HOST/rp/uiux/api/handover/callback"
    expect '200  port=8110 path=/dev/uiux/api/x size=66560' --data-binary @/tmp/65k "$scheme://$HOST/dev/uiux/api/x"
done
expect '404 ' https://stgissrp.perodua.com.my/rp/app/

step 'no token in a log after a sign-out request'
for name in stgiss stgissrp stgisssp stgisscp; do
    for path in dev uat; do
        for scheme in https http; do
            expect "200  port=81" "$scheme://$name.perodua.com.my/$path/uiux/api/oidc/end_session?client_id=rp&id_token_hint=$TOKEN"
        done
    done
done
kill "$uat"
wait "$uat" 2> /dev/null || true
expect '502 ' "https://$HOST/uat/uiux/api/oidc/end_session?client_id=rp&id_token_hint=$TOKEN"
expect '502 ' "http://$HOST/uat/uiux/api/oidc/end_session?client_id=rp&id_token_hint=$TOKEN"
expect '502 ' "https://$HOST/uat/uiux/api/other?mark=control-of-the-logs"
for log in "${LOGS[@]}"; do
    grep -q control-of-the-logs "$log" && pass "$log holds the control request" || fail "$log does not hold the control request"
done
in_logs "$TOKEN" && fail 'a log holds the token' || pass 'no log holds the token'

step 'control: without the RP route the token is in the logs'
cp "$STATE/routes.conf" /tmp/rp.routes
cp /src/tests/fixtures/grey-routes-1222.conf "$STATE/routes.conf"
bash https.sh apply > /dev/null
[[ $(sed 's/generation [0-9a-f]*//' "$CONF") == "$(sed 's/generation [0-9a-f]*//' /tmp/live.conf)" ]] \
    && pass 'without the RP line the file is the live file again' || fail 'the file without the RP line is not the live file'
get "https://$HOST/dev/uiux/api/oidc/end_session?id_token_hint=control.$TOKEN" > /dev/null
in_logs "control.$TOKEN" && pass 'the control token is in a log' || fail 'the control token is in no log'

step 'control: without the snippet the /dev pages are open'
sed -i 's/,snippet=perodua-dev-close//' "$STATE/routes.conf"
bash https.sh apply > /dev/null
expect '200  port=8110 path=/dev/app/' "https://$HOST/dev/app/"
cp /tmp/rp.routes "$STATE/routes.conf"
bash https.sh apply > /dev/null
expect "302 https://$HOST/uat/app/" "https://$HOST/dev/app/"

step 'a change by hand stops apply'
sed -i 's/proxy_read_timeout 2520s;/proxy_read_timeout 3000s;/' "$CONF"
cp "$CONF" /tmp/hand.conf
if bash https.sh apply 2> /tmp/err; then fail 'apply lost the change'; fi
grep -q 'proxy_read_timeout 3000s;' /tmp/err && cmp -s "$CONF" /tmp/hand.conf && pass 'apply names the change and keeps the file' || fail "$(cat /tmp/err)"
sed -i 's/^\* timeout 2520$/* timeout 3000/' "$STATE/routes.conf"
sed -i 's/proxy_send_timeout 2520s;/proxy_send_timeout 3000s;/' "$CONF"
bash https.sh apply > /dev/null && pass 'apply takes the change from the table' || fail 'apply refuses the table with the change'

step 'a block that a person removed stays closed'
expect '200  port=8000 ' "https://$HOST/api/orders"
cp "$CONF" /tmp/whole.conf
sed -i '/^    location \/api\/ {$/,/^    }$/d' "$CONF"
nginx -s reload
sleep 1
expect '404 ' "https://$HOST/api/orders"
if bash https.sh apply 2> /tmp/err; then fail 'apply opened the block again'; fi
grep -q 'removed by hand' /tmp/err && grep -q '^    location /api/ {$' /tmp/err && pass 'apply names the removed block' || fail "$(cat /tmp/err)"
expect '404 ' "https://$HOST/api/orders"
bash https.sh apply --discard-changes > /dev/null
cmp -s "$CONF" /tmp/whole.conf && pass 'apply --discard-changes brings the block back' || fail 'the file is not the one before'

step 'uninstall'
bash https.sh uninstall --confirm yes
[[ ! -e /etc/nginx/snippets/perodua-dev-close.conf && ! -e $CONF ]] && pass 'the file and the snippet are removed' || fail 'a file stays'
printf '\nAll checks passed.\n'
