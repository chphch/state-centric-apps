#!/bin/bash
# One runtime check: fresh PostgreSQL + the given Firefly image on a private docker network (no published ports).
set -euo pipefail
IMG=$1; TAG=$2; T=/tmp/sp111-rt; mkdir -p $T; S=$T/secrets
PG=postgres@sha256:07abc3f43c9395b0bdbbab36bc25ddb0e8d83cd4fcafb5fb7d6abe14ff156dd8
CODE=$(cd "$(dirname "$0")/../.." && pwd)  # apps/fireflyiii: register.py and token.php, beside pg_env.py
cleanup() { docker rm -f sp111-app sp111-db >/dev/null 2>&1 || true; docker network rm sp111-net >/dev/null 2>&1 || true; }
trap cleanup EXIT
mkdir -p "$S"; chmod 700 "$T" "$S"
rand() { head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
[ -s "$S/pg" ] || { rand 24 > "$S/pg"; rand 32 > "$S/app_key"; (umask 077; openssl genrsa -out "$S/priv" 4096 2>/dev/null; openssl rsa -in "$S/priv" -pubout -out "$S/pub" 2>/dev/null); }
cleanup
docker network create sp111-net >/dev/null
docker run -d --name sp111-db --network sp111-net -e POSTGRES_PASSWORD="$(cat $S/pg)" -e POSTGRES_USER=firefly -e POSTGRES_DB=firefly $PG >/dev/null
timeout 120 bash -c 'until docker exec sp111-db pg_isready -q -U firefly -d firefly; do sleep 1; done'
docker run -d --name sp111-app --network sp111-net -e APP_KEY="$(cat $S/app_key)" -e DB_CONNECTION=pgsql -e DB_HOST=sp111-db \
  -e DB_PORT=5432 -e DB_DATABASE=firefly -e DB_USERNAME=firefly -e DB_PASSWORD="$(cat $S/pg)" \
  -e PASSPORT_PRIVATE_KEY="$(cat $S/priv)" -e PASSPORT_PUBLIC_KEY="$(cat $S/pub)" -e SITE_OWNER=user@example.invalid \
  -e TZ=America/Los_Angeles -e APP_URL=http://127.0.0.1:8080 -e TRUSTED_PROXIES='**' -e NGINX_LISTEN_IP_PROTOCOL=ipv4 "$IMG" >/dev/null
IP=$(docker inspect -f '{{(index .NetworkSettings.Networks "sp111-net").IPAddress}}' sp111-app)
timeout 600 bash -c "until curl -sf -o /dev/null http://$IP:8080/health; do sleep 2; done"
python3 -I $CODE/register.py "http://$IP:8080" user@example.invalid
docker exec -i sp111-app php -- /var/www/html /tmp/ff-token < $CODE/token.php
(umask 077; docker exec sp111-app cat /tmp/ff-token > "$S/token")
python3 -I $(dirname "$0")/tests.py "http://$IP:8080" "$S/token" sp111-db > "$T/result-$TAG.json"
docker exec sp111-app sh -c 'grep -h "production.ERROR" /var/www/html/storage/logs/*.log 2>/dev/null | cut -c1-300 | tail -20' > "$T/errors-$TAG.log" || true
echo "done $TAG"
