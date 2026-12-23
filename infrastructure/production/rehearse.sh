#!/bin/bash
# Dedicated disposable Linux VM only. All identities, approvals and recovery sets are synthetic.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && ${1:-} == synthetic ]]
unset STATE SNAPSHOT MODE DOMAIN API_IMAGE WEB_IMAGE OPS_IMAGE EDGE_NET COMPOSE_PROJECT_NAME HTTPS_SUFFIX COMPOSE_PROFILES
d=$(mktemp -d /var/tmp/celestial.XXXXXXXX)
echo "Private rehearsal directory $d"
run=$(openssl rand -hex 6)
for n in a b c; do
  bash init-state.sh "$d/$n"
  case "$n" in a) segment=211;; b) segment=212;; c) segment=213;; esac
  cat >"$d/$n.conf" <<EOF
COMPOSE_PROJECT_NAME=synth$run$n
EDGE_NET=172.29.$segment
STATE=$d/$n
DOMAIN=localhost
HTTPS_SUFFIX=:18443
MODE=server-review
SNAPSHOT=$(printf %s "$run" | sha256sum | cut -c1-64)
API_IMAGE=sirius-api:$run
WEB_IMAGE=sirius-web:$run
OPS_IMAGE=sirius-ops:$run
EOF
done
stack(){ export n=$1; }
dc(){ docker compose --env-file "$d/$n.conf" -f compose.yaml -f staging.yaml "$@"; }
ops(){ dc run --rm -T --no-deps ops "$@"; }
dev(){ dc run --rm -T --no-deps -e SIRIUSOS_ENVIRONMENT=development ops "$@"; }
stack a
probe(){ node probe.mjs "$1" < "$d/owner"; }
point(){ python3 -c 'import json,sys; print(json.load(sys.stdin)["backupId"])' < "$1"; }
dc --profile maintenance config -q
dc --profile maintenance build
docker build -t "fixture:$run" - <<EOF
FROM sirius-ops:$run
USER root
RUN pip install --no-cache-dir pytest httpx
USER 10001
EOF
dc up -d --wait db
ops provision
dev migrate upgrade head
dev migrate check
openssl rand -hex 32 >$d/owner
chown 10001 $d/owner
OPS_IMAGE=fixture:$run dc run --rm -T --no-deps -e SIRIUSOS_ENVIRONMENT=development -e SIRIUSOS_WORKSPACE_MODE=legacy -e SIRIUSOS_SESSION_COOKIE_SECURE=false -e 'SIRIUSOS_ALLOWED_ORIGINS=["http://127.0.0.1:5173"]' -e 'SIRIUSOS_TRUSTED_HOSTS=["127.0.0.1"]' -v "$d/owner:/run/synthetic:ro" -v "$PWD/../../backend/tests:/opt/sirius/backend/tests:ro" -v "$PWD/seed.py:/seed.py:ro" --entrypoint python ops /seed.py >$d/seed.log 2>&1
dev init-destination --root /points >$d/init.log
ops generate-key --out-file /incoming/recovery.bkey > /dev/null
mv "$d/a/incoming/recovery.bkey" "$d/a/keys/"
dev create --pin --type pre_migration > "$d/a.json"
dev verify "$(point "$d/a.json")" >/dev/null
dc stop db
for n in b c; do
  if [[ $n == b ]]; then prev=a; sourceenv=development; else prev=b; sourceenv=production; fi
  dc up -d --wait db
  ops provision
  cp -a "$d/$prev/points/." "$d/$n/incoming/"
  cp -a "$d/$prev/keys/recovery.bkey" "$d/$n/keys/"
  snap=$(awk -F= '/^SNAPSHOT=/{print $2}' $d/$n.conf)
  id=$(point "$d/$prev.json")
  auth="--target production --source $sourceenv --snapshot $snap --backup $id"
  review(){ dc run --rm -T --no-deps -e SIRIUSOS_BACKUP_ROOT=/incoming ops authority review $auth; }
  approve(){ printf '%s\n' "$2" | script -qec "docker compose --env-file $d/$n.conf -f compose.yaml -f staging.yaml run --rm --no-deps -e SIRIUSOS_BACKUP_ROOT=/incoming ops authority $1 $auth" /dev/null > $d/$n.$1.log; }

  time ops restore "$id" --backup-root /incoming --environment "$sourceenv" --target-db-host db --target-db-port 5432 --target-db-name celestial_recovery --admin-user cluster_admin --target-storage-root /vault --target-env production >$d/$n.restore
  review >$d/$n.review
  approve reassign "FENCED REASSIGN $(awk '{print $3}' $d/$n.review)"
  ops init-destination --root /points > $d/$n.init
  dc up --wait -d --wait-timeout 55
  probe review
  dc stop web api
  approve activate "ACTIVATE $id"
  sed -i 's/MODE=server-review/MODE=server/' "$d/$n.conf"
  dc up -d --wait --wait-timeout 60
  if [[ $n == b ]]; then
    probe write
    probe ui
    dc restart
    dc up -d --wait
    probe check
    dc up -d --force-recreate --wait
    probe check
    dc stop
    dc up -d --wait
    probe check
    ops scheduled-run > "$d/scheduled.json"
    dc stop web api
    ops create --pin --type pre_migration > "$d/b.json"
    ops verify "$(point "$d/b.json")" > /dev/null
  else
    probe check
    probe limits
  fi
  dc stop
done
echo 'Synthetic recovery completed. Retain the private summaries and retire the disposable VM.'
