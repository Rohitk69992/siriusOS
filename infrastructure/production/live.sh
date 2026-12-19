#!/bin/bash
# Operator entry point, run only on the approved host with root-owned checkout/config.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
config=/etc/sirius/live.conf
[[ $(stat -c '%u:%a' "$config") == 0:600 ]]
unset COMPOSE_FILE COMPOSE_PROFILES HTTPS_SUFFIX
set -a
source "$config"
set +a
[[ $DOMAIN =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$ && $DOMAIN != *.invalid &&
   $STATE == /srv/sirius/live && $SNAPSHOT =~ ^[0-9a-f]{64}$ &&
   $MODE =~ ^server(-review)?$ && -z ${HTTPS_SUFFIX:-} ]]
dc(){ docker compose --env-file "$config" -f compose.yaml "$@"; }
ops(){ dc run --rm -T --no-deps ops "$@"; }
health(){
  dc ps
  curl --fail --silent --show-error --retry 5 --retry-all-errors --max-time 10 "https://$DOMAIN/api/v1/health"
}
case "$1" in
deploy)
  rev=$(git rev-parse HEAD)
  [[ $MODE == server && -t 0 && -z $(git status --porcelain) && $2 == "$rev" ]]
  read -rp "Type DEPLOY $rev to approve this schema-compatible release: " answer
  [[ $answer == "DEPLOY $rev" ]]
  exec 9>/run/sirius-maintenance.lock
  flock -n 9
  dc config -q
  for im in "$API_IMAGE" "$WEB_IMAGE" "$OPS_IMAGE"; do
    [[ $im == *:"$rev" && $im != *@* ]]
    ! docker image inspect "$im" >/dev/null 2>&1 || exit 1
  done
  dc --profile maintenance build
  for name in api web; do
    docker inspect -f '{{.Image}}' "$(dc ps -q "$name")" > "$STATE/previous-$name"
    docker tag "$(cat "$STATE/previous-$name")" "sirius-$name:rollback-$rev"
  done
  ops migrate check
  dc stop web api
  ops create --pin --type pre_upgrade > "$STATE/release-$rev.json"
  id=$(python3 -c 'import json,sys;print(json.load(sys.stdin)["backupId"])' < "$STATE/release-$rev.json")
  ops verify "$id" > /dev/null
  dc up -d --no-build --wait --wait-timeout 120
  health
  ;;
daily)
  exec 9>/run/sirius-maintenance.lock
  flock -n 9
  [[ $MODE == server ]]
  for path in "$STATE" /var/lib/docker; do
    df --output=pcent,ipcent "$path" | awk 'NR>1 && ($1+0>=85 || $2+0>=85){exit 1}'
  done
  id=$(ops scheduled-run | python3 -c 'import json,sys; print(json.load(sys.stdin)["backupId"])')
  mountpoint -q "$STATE/secondary"
  # An ordinary directory or a local bind mount cannot satisfy offsite protection.
  case "$(findmnt -n -o FSTYPE --target "$STATE/secondary")" in
    nfs|nfs4|cifs|fuse.sshfs) ;;
    *) echo "Independent network storage required" >&2; exit 1;;
  esac
  [[ -n $SECONDARY_ID ]]
  [[ $id == bkp-* ]]
  ops transfer "$id" --secondary-root /secondary --secondary-marker-id "$SECONDARY_ID" |
    python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(not (d["distinctDevice"] and d["filesVerified"]))'
  ops retention apply --daily 7 --weekly 4 --monthly 6 --require-secondary-copy \
    --secondary-root /secondary --secondary-marker-id "$SECONDARY_ID" --confirm-prune >/dev/null
  date -u +%s > "$STATE/last-offsite"
  ;;
monitor)
  [[ $(( $(date +%s) - $(cat "$STATE/last-offsite") )) -lt 108000 ]]
  ops status | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(not (d["lastBackupVerified"] and d["lastBackupEncrypted"] and not d["missedScheduleDetected"] and d["recoveryPointAgeSeconds"]<108000))'
  health
  ;;
*) echo 'deploy SHA | daily | monitor'; exit 2;;
esac
