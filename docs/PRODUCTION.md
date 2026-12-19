# Celestial production operations

The tested topology is one Linux host, Docker Engine and Compose v2. Caddy serves the server-mode Vite build and proxies same-origin API calls to one FastAPI process. Only Caddy publishes ports. PostgreSQL 18 lives on an internal bridge. Its parent volume is /var/lib/postgresql and PGDATA is /var/lib/postgresql/18/docker. Keep the old development Compose project separate. The API and maintenance jobs run as UID 10001. TLS data and config have named volumes. The private vault, incoming recovery, keys and backup destinations use separate host mounts.

Start with 2 vCPUs, 4 GiB RAM and 80 GiB SSD for a small workspace. Budget additional storage for growth, the 10 GiB default vault quota, full recovery sets, temporary dumps, a complete restore and image builds. Calculate retained capacity from actual encrypted sizes and change rate before purchasing. Build elsewhere or add memory if builds compete with the running stack. Limits are 1 GiB each for API, maintenance and PostgreSQL, and 256 MiB for Caddy. The API uses four pooled connections plus three overflow connections. Single-host service has downtime during upgrades and failures.

## Synthetic verification

Use a disposable Linux VM with Docker Engine, Compose v2.40 or compatible, Python 3, util-linux, OpenSSL, Node 24 and npm. Use a clean checkout with LF files. Run npm ci and install Chromium with npx playwright install --with-deps chromium for the user running the probe. The test driver expects root in the disposable VM. Keep 18443 and 18080 free on loopback and 172.29.211–213.0/28 free for staging. No owner configuration or credentials belong here.

~~~bash
cd infrastructure/production
bash rehearse.sh synthetic
~~~

The driver creates a private external directory, three projects, synthetic keys and an owner. It supplies interactive confirmations **only for those disposable projects**. A development-profile fixture emulates an already activated Windows workspace. It restores into a Linux review profile, checks blocked writes, activates, exercises HTTPS workflows and persistence, then recovers a second time from new writes. It uses Caddy's local CA only on loopback. Browser certificate exceptions are confined to this exercise. Preserve private summaries and retire the VM. The driver leaves volumes intact. The CI backend test command is `sudo bash test-linux.sh "$OPS_IMAGE"` after building the operations image. It uses a separate throwaway PostgreSQL on loopback 5436 inside an unpublished network namespace. Never use an owner host for these scripts.

Local verification covered Linux containers, HTTPS, authority review and activation, backup creation, exact synthetic restores, API and browser checks. Actual Windows-to-Linux personal transfer, public certificates, remote media durability, hosted CI and host hardening remain unverified. The private checkpoint records measurements. Proposed objectives are at most 24 hours of lost work after a successful daily offsite copy and service recovery within four hours. Time a full-size restore including transfer, provisioning and owner checks before promising either.

## Gate A · Host, domain and secrets

1. Obtain explicit approval for the provider, region, budget, administrator key and source network, domain, DNS access, independent storage and recovery-key custody. Use a fresh Ubuntu 24.04 LTS host. Keep a recovery console and the original SSH session open. Restrict provider ingress on IPv4 and IPv6 to administrator TCP 22 from the approved CIDR and public TCP 80/443 plus optional UDP 443. Review Docker firewall behavior independently of UFW. Test externally that 5432, 5435, 5436, 8000, 8081 and 2019 are closed.
2. From a reviewed checkout run `sudo bash infrastructure/production/provision.sh prepare /root/admin.pub` with one verified Ed25519 public key. Check the new account in a separate SSH connection using sudo -v. It has full sudo access. Only from that connection run `sudo --preserve-env=SSH_CONNECTION bash infrastructure/production/provision.sh lockdown "$ADMIN_CIDR" VERIFIED`. Check sshd -T, UFW, any pre-existing allow rules and another new SSH connection before disconnecting. Check unattended upgrades, reboot policy, chronyc tracking, Docker version and Compose version. Do not enable a second time daemon. Review installed scripts before executing as root.
3. Point the host's DNS A record at the VPS and publish AAAA only for working IPv6. Check propagation and CAA. Leave HTTP reachable for Caddy. Use direct DNS without an upstream proxy. Check the certificate chain, renewal logs and expiry alarm after startup. Browser clients cannot override the workspace profile. Caddy accepts the compiled server hint and supplies the configured authority. FastAPI alone interprets forwarded headers from the pinned Caddy /32. Uvicorn proxy processing is disabled. The CSP permits local scripts and workers, local fonts and inline styles for rich content and motion. No inline scripts or JavaScript eval are enabled.
4. Use a root-owned, clean checkout of an approved SHA at /opt/sirius. Install a root-only 0600 copy of example.conf at /etc/sirius/live.conf. Use shell-safe literal assignments. Set DOMAIN to the DNS name only, SNAPSHOT to the original approved 64-character source fingerprint from private records, MODE to server-review and the image names to sirius-api, sirius-ops and sirius-web each tagged with the full approved SHA. Keep the project name stable. Use EDGE_NET to choose another unused private three-octet prefix if necessary. Keep the private state path outside Git. Never put secrets in Compose environment variables, build args, images or CI. Restrict access to the Docker daemon as root access.

Run on the host as root with a clean shell. The initializer creates a fresh state tree once, refuses existing state and generates independent private random files for CSRF and each database role. The PostgreSQL admin copy is readable by image UID 999. The application receives only the runtime and CSRF files. The operational image has the additional credentials and PostgreSQL 18 tools.

~~~bash
cd /opt/sirius/infrastructure/production
umask 077
set -a
source /etc/sirius/live.conf
set +a
dc(){ docker compose --env-file /etc/sirius/live.conf -f compose.yaml "$@"; }
ops(){ dc run --rm -T --no-deps ops "$@"; }
bash init-state.sh "$STATE"
dc --profile maintenance config -q
dc --profile maintenance build
dc up -d --wait db
ops provision
ops init-destination --root /points > "$STATE/primary-init.json"
~~~

Provision only once on the empty instance. cluster_admin is the bootstrap superuser. siriusos_migrator owns the public schema, siriusos_app has DML and siriusos_backup reads the snapshot. The administrator handles initial provisioning and empty-target restore. Never run Alembic upgrade on a destination waiting for restore. Check the image IDs and actual mounts with docker inspect restricted to those fields. The database remains empty until Gate B. Keep the API stopped. Generate and escrow an independent target recovery key if rotating from the incoming key. Use `ops generate-key --out-file /incoming/new.bkey` only in empty private staging, then immediately relocate it to separate key custody before any transfer. Never use --force. Store the operational key as keys/recovery.bkey with owner 10001 and mode 0600. Offline escrow and test recovery of each key generation are mandatory.

## Gate B · Quiesce, transfer and read back

Obtain specific approval for the genuine source snapshot, encrypted transfer, destination and offline **review-only** reassignment. Keep the original Windows database, vault, keys, recovery sets and frozen Comet profile unchanged. Never launch browser migration. Resolve drafts, uncertain writes and sync conflicts, wait for uploads and saves, confirm server readback and sign out all sessions. Stop the API, launcher and background writers and prevent auto-restart. Leave PostgreSQL running only for the backup. Check pg_stat_activity for other clients or open transactions, upload reservations and pending publication work. Abort on ambiguity.

From the existing backend directory under the approved Windows deployment environment use the established [backup procedure](backend/BACKUP_OPERATIONS_AND_DR_RUNBOOK.md). Verify development profile, original private vault and database, no test selector and the matching owner key. Store all output in the approved private evidence location.

~~~powershell
.\.venv\Scripts\python.exe -m app.cli backup create --target dev --type pre_migration --pin > "$Evidence\point.json"
$id = (Get-Content -Raw "$Evidence\point.json" | ConvertFrom-Json).backupId
.\.venv\Scripts\python.exe -m app.cli backup verify $id > "$Evidence\verify.json"
~~~

Check exit codes and verified encrypted state. Record the backup ID, row counts by table, logical attachments and physical hashes. Stop and fence the Windows cluster and writers. Transfer via host-key-verified SSH only the selected encrypted set under backups/ID, its original primary marker and matching private catalog metadata. Preserve pin and destination ID. Reconstruct the primary layout in $STATE/incoming with empty staging, quarantine and runtime directories. Use owner 10001, directories 0700 and files 0600. Exclude all keys, plaintext, reports and unrelated sets. Deliver the original key separately as keys/source.bkey through the approved secret channel. Keep the source fenced.

In the same root shell as above, set ID to the verified backup identifier. SOURCE is development for the first Windows point and production for later Linux points. Keep the API stopped during each offline command.

~~~bash
SOURCE=development
ops restore "$ID" --backup-root /incoming --key-file /run/keys/source.bkey --environment "$SOURCE" \
  --target-db-host db --target-db-port 5432 --target-db-name celestial_recovery \
  --admin-user cluster_admin --target-storage-root /vault --target-env production > "$STATE/restore.json"
authority(){
  dc run --rm --no-deps -e SIRIUSOS_BACKUP_ROOT=/incoming \
    -e SIRIUSOS_BACKUP_KEY_FILE=/run/keys/source.bkey ops authority "$1" \
    --target production --source "$SOURCE" --snapshot "$SNAPSHOT" --backup "$ID"
}
authority review
~~~

Check successful exit, 0006, exact table, row and key digests, unchanged owner and credential version, normalized session revocations, complete SHA-256 and byte totals, zero missing/corrupt objects and the matching audit entry. Compare the private report with the verified source inventory. The restore verifies exact data before changing security state. A failed restore requires a new empty destination. Never edit a receipt, reset an owner or reuse a partially restored target.

Only once the prior writers are fenced and the digest is reviewed run `authority reassign`. Enter the requested phrase and reviewed digest interactively. The recovered receipt binds the original snapshot, target cluster identifier, database OID, owner, schema revision and persistent vault identity. Run `dc up -d --no-build --wait` with MODE=server-review. Verify HTTPS, existing owner sign-in, notes, equations, links, file samples, projects, learning and preferences. Verify mutations are denied. Leave the successful review session active for the activation check and stop both listeners with `dc stop web api`. Before activation, local operation may resume only after disabling the replacement, confirming no remote writer can restart and recording the abandoned cutover.

## Gate C · Activate once

Obtain explicit permanent activation approval. Independently confirm local writer fencing again. Run `authority activate` interactively and confirm the approved ID. This invalidates review sessions. Change MODE to server in the protected configuration and export MODE=server in the current shell. Run `dc up -d --no-build --wait`, verify HTTPS health, reauthenticate and test an approved write and reload. Keep Windows offline. Immediately create, verify and independently restore a new pinned backup from this authority.

After new cloud writes, recover from the latest authoritative cloud point only. Fence cloud writers, capture current state, repeat the empty replacement procedure using SOURCE=production and the correct source key. Never revert to a stale Windows copy. For routine restore drills, stop after offline reconciliation on an isolated target and retain private evidence. Never activate a drill alongside an active writer.

## Backup schedule and failure response

Mount an independently administered encrypted remote filesystem (NFS, CIFS or SSHFS over a protected connection) at $STATE/secondary with working locking, durable writes, rename and owner permissions. Validate the remote identity and failure behavior. Initialize once using `ops init-destination --root /secondary --role secondary`, record its destinationId as SECONDARY_ID in live.conf and test transfer and restore from that medium. A snapshot or another local directory cannot satisfy this requirement. Maintain separately controlled immutable copies and key escrow. Review recovery age, restore coverage and `ops retention preview` before enabling the daily job. Keep a verified pinned restore baseline. Retention protects unverified and pinned sets and can refuse pruning until a verified restore exists in the primary catalog. Review capacity separately on both destinations.

~~~bash
install -m644 sirius@.service sirius-daily.timer sirius-monitor.timer /etc/systemd/system/
systemctl daemon-reload
systemctl start sirius@daily.service
systemctl start sirius@monitor.service
systemctl enable --now sirius-daily.timer sirius-monitor.timer
~~~

Enable only with explicit scheduling authorization. The 03:00 UTC job checks disk blocks and inodes, creates an encrypted point, verifies the independent copy and applies 7 daily, 4 weekly and 6 monthly retention with secondary verification. A single host lock serializes releases and backups. Connect external monitoring to failed units, the hourly health result, certificate expiry, disk and inode thresholds and offsite heartbeat older than 30 hours. On failure preserve evidence, inspect journalctl and ops status privately, verify storage, marker and key availability, and repeat after correction. Never prune to clear an unexplained error.

## Releases and troubleshooting

CI has read-only repository permissions, no deployment secrets and no publishing step. Require reviewed passing checks and owner approval. For compatible releases keep the old checkout and configuration, update the clean checkout and tags to the approved full SHA, then run `bash live.sh deploy "$SHA"`. The command serializes deployment, builds images from pinned bases and locked dependencies, retains previous image IDs, checks schema compatibility, stops writers, pins and verifies a backup, then checks container and public HTTPS health. Record final image IDs. A failure after stopping leaves maintenance in effect until resolved.

For compatible rollback stop web and API, restore the previous approved checkout and configuration, verify image IDs against previous-api and previous-web, and run `dc up -d --no-build --wait`. Check health and owner readback. Never downgrade PostgreSQL automatically. No schema change ships here. Future schema changes require a separately tested compatibility plan, a pinned verified pre_migration backup, isolated forward migration with `ops migrate upgrade head`, `ops migrate check`, recovery rehearsal and specific approval before touching production.

For 403 check the host, origin, CSRF and matching authority mode. For 502 or startup refusal check the API health, network CIDR, private modes and receipt identity. For 413 check 50 MiB file and 51 MiB multipart limits. For certificate errors check DNS, time, reachability and persistent TLS mounts. Never publish direct listeners or relax proxy trust to diagnose a problem.
