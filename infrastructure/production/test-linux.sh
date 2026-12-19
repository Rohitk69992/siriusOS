#!/bin/bash
# Disposable PG 18, no host port and no production secrets.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
run=$(mktemp -d)
name=sirius-test-${run##*.}
name=${name,,}
image=${1:?operations image required}
docker build --quiet -t "$name" - <<EOF
FROM $image
USER root
RUN apt-get update && apt-get install -y --no-install-recommends chromium-headless-shell
RUN pip install --no-cache-dir pytest httpx
USER 10001
EOF
openssl rand -hex 32 > "$run/admin"
chown 999 "$run/admin"
docker run -d --name "$name" --network none --tmpfs /var/lib/postgresql \
  -v "$run/admin:/run/admin:ro" -e POSTGRES_PASSWORD_FILE=/run/admin \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 -e POSTGRES_USER=cluster_admin -e POSTGRES_DB=siriusos_test -e TZ=UTC \
  --health-cmd='pg_isready -h 127.0.0.1 -p 5436 -U cluster_admin -d siriusos_test' --health-interval=2s \
  postgres:18-bookworm@sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0 \
  -p 5436 -c log_min_error_statement=panic >/dev/null
trap 'docker stop "$name" >/dev/null' EXIT
for i in {1..30}; do
  if [[ $(docker inspect -f '{{.State.Health.Status}}' "$name") == healthy ]]; then break; fi
  sleep 1
done
# Only this root-owned disposable job can access the ephemeral test password.
docker run --rm -i --network "container:$name" --user 0 --entrypoint python \
  -v "$run/admin:/run/admin:ro" -v "$PWD/backend/tests:/opt/sirius/backend/tests:ro" \
  -v "$PWD/src/types:/opt/sirius/src/types:ro" -v "$PWD/docs/backend/openapi.v1.json:/opt/sirius/docs/backend/openapi.v1.json:ro" \
  "$name" - <<'PY'
from pathlib import Path
import os, secrets, subprocess
import psycopg
from psycopg import sql
os.environ.update(SIRIUSOS_USE_TEST_DB="1", SIRIUSOS_DISPOSABLE_CLUSTER="1")
with psycopg.connect(host="127.0.0.1", port=5436, dbname="siriusos_test", user="cluster_admin",
                     password=Path("/run/admin").read_text().strip()) as c:
    for name, role in [("MIGRATION","siriusos_migrator"),("APP","siriusos_app")]:
        password=secrets.token_hex(32)
        os.environ["SIRIUSOS_TEST_DB_"+name+"_PASSWORD"]=password
        c.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(password)))
    c.execute("""
        ALTER SCHEMA public OWNER TO siriusos_migrator;
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
            GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO siriusos_app;
        ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
            GRANT SELECT,USAGE ON SEQUENCES TO siriusos_app
    """)
os.environ["HOME"]="/tmp"
os.setgroups([])
os.setgid(10001)
os.setuid(10001)
subprocess.run(["alembic","upgrade","head"],check=True)
subprocess.run(["alembic","check"],check=True)
os.execvp("pytest",["pytest","-q","--tb=no","-p","no:cacheprovider",
    *["tests/test_"+case+".py" for case in (
        "connection","openapi_ts_compatibility","auth_api_and_sessions","api_security_and_errors",
        "api_execution_and_planning","api_knowledge_and_library","api_learning_and_databases",
        "api_workspace_insights_lifecycle","phase231_hardening","production_profile","migration_archive")],
    *["tests/test_migration_source.py::test_"+case for case in ("transactional_relational_rehearsal",
      "graph_and_history","migration_coordinator_excludes_overlap","preflight_conflicts_and_stale_approval",
      "independent_reconciler_isolation_and_omission_detection")]])
PY
