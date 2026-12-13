"""Explicitly mounted owner-only migration router for disposable Phase 2.5 rehearsals."""
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.api.v1.deps import PreBodyGuardedRoute, require_api_owner, require_api_mutation
from app.cli.migration_archive import read_verified_archive
from app.cli.migration_inventory import destination_inventory
from app.cli.migration_rehearsal import check_target, execute, approval_digest

router = APIRouter(prefix="/api/v1/imports/migration", route_class=PreBodyGuardedRoute,
                   dependencies=[Depends(require_api_owner), Depends(require_api_mutation)])


def process(request, path, confirm):
    engine = request.app.state.engine
    store = request.app.state.storage
    if store.cfg.environment != "test":
        raise HTTPException(403, "Rehearsal requires an isolated target")
    with engine.connect() as conn:
        check_target(conn)
    documents = read_verified_archive(path)
    manifest = documents["manifest.json"]
    if manifest["sourceOrigin"] != request.headers.get("origin"):
        raise HTTPException(409, "Source origin mismatch")
    expected = request.headers.get("x-source-snapshot")
    if expected != manifest["snapshotId"]:
        raise HTTPException(409, "Source snapshot mismatch")
    if not confirm:
        report = destination_inventory(path, store)
        if not any(report[key] for key in ("mappingBlocked", "occupied", "capacityBlocked", "inconsistentObjects")):
            with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
                report["approval"] = approval_digest(conn, documents, store)
        return report
    if request.headers.get("x-confirm-migration") != "isolated-rehearsal":
        raise HTTPException(409, "Explicit rehearsal confirmation required")
    return {"result": execute(engine, store, path, expected, manifest["sourceOrigin"], approval=request.headers.get("x-migration-plan"))}


async def receive(request, confirm):
    store = request.app.state.storage
    if store.cfg.environment != "test":
        raise HTTPException(403, "Rehearsal disabled")
    with NamedTemporaryFile(dir=store.staging, suffix=".part", delete=False) as stream:
        path = Path(stream.name)
        try:
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > 240 * 1024 ** 2:
                    raise HTTPException(413, "Archive exceeds rehearsal limit")
                if chunk:
                    await run_in_threadpool(stream.write, chunk)
            stream.close()
            return await run_in_threadpool(process, request, path, confirm)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "Archive or migration state rejected") from None
        finally:
            stream.close()
            path.unlink(missing_ok=True)


@router.post("/preview")
async def preview_migration_archive(request: Request):
    return await receive(request, False)


@router.post("/execute")
async def execute_migration_archive(request: Request):
    return await receive(request, True)
