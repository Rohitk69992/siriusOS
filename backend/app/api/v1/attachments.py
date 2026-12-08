"""Authenticated Digital Library attachment upload, streaming, range delivery, and storage maintenance APIs."""

from __future__ import annotations

from datetime import timezone
from email.utils import format_datetime, parsedate_to_datetime
import re
import uuid
from typing import AsyncIterator
from urllib.parse import quote

from anyio import CancelScope, fail_after
from fastapi import APIRouter, Depends, Query, Request, Response
import multipart
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from app.api.v1.deps import (
    PaginationParams,
    PreBodyGuardedRoute,
    format_etag,
    get_idempotency_key,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    require_api_mutation,
)
from app.core.exceptions import (
    AppSecurityError,
    DomainValidationError,
    OriginRejectedError,
)
from app.database.session import transaction_scope
from app.domains import library_service
from app.domains.storage import (
    BLOCK,
    Ingestion,
    Unavailable,
    ascii_fallback_filename,
    filename,
)
from app.models.library import FileObject
from app.schemas.common import PaginatedResponse
from app.schemas.notes_library import (
    AttachmentMetadataUpdate,
    AttachmentRead,
    AttachmentReadingProgressUpdate,
    AttachmentStatsResponse,
    StorageUsageResponse,
    StorageVerifyDetail,
    StorageVerifyRequest,
    StorageVerifyResponse,
)

router = APIRouter(prefix="/attachments", tags=["attachments"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[AttachmentRead], response_model_by_alias=True)
def list_attachments_endpoint(
    collection_id: uuid.UUID | None = Query(default=None, alias="collectionId"),
    tag_id: uuid.UUID | None = Query(default=None, alias="tagId"),
    file_kind: str | None = Query(default=None, alias="fileKind"),
    favorite: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[AttachmentRead]:
    with transaction_scope(session_factory) as db:
        items, total = library_service.list_attachments(
            db,
            collection_id=collection_id,
            tag_id=tag_id,
            file_kind=file_kind,
            favorite=favorite,
            search=search,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[AttachmentRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/stats", response_model=AttachmentStatsResponse, response_model_by_alias=True)
def get_attachment_stats_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentStatsResponse:
    with transaction_scope(session_factory) as db:
        return library_service.get_attachment_stats(db)


@router.get("/storage", response_model=StorageUsageResponse, response_model_by_alias=True)
def storage_usage(
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> StorageUsageResponse:
    store = getattr(request.app.state, "storage", None)
    if store is None:
        raise Unavailable("Storage subsystem is not initialized.")
    with transaction_scope(session_factory) as db:
        return library_service.get_storage_usage(db, store=store)


@router.post(
    "/storage/verify",
    response_model=StorageVerifyResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def verify_storage_integrity_endpoint(
    payload: StorageVerifyRequest,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> StorageVerifyResponse:
    store = getattr(request.app.state, "storage", None)
    if store is None:
        raise Unavailable("Storage subsystem is not initialized.")
    with transaction_scope(session_factory) as db:
        report = store.verify_integrity(
            db,
            attachment_id=payload.attachment_id,
            file_object_id=payload.file_object_id,
            limit=payload.limit,
            offset=payload.offset,
        )
    return StorageVerifyResponse(
        checked=report["checked"],
        verified=report["verified"],
        missing=report["missing"],
        corrupted=report["corrupted"],
        details=[
            StorageVerifyDetail(
                file_object_id=d["fileObjectId"],
                storage_key=d["storageKey"],
                status=d["status"],
            )
            for d in report["details"]
        ],
    )


class UploadTimeout(AppSecurityError):
    status_code = 408
    error_code = "upload_timeout"


@router.post(
    "/upload",
    status_code=201,
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "additionalProperties": False,
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "name": {"type": "string", "maxLength": 300},
                            "collectionId": {"type": "string", "format": "uuid"},
                            "tagIds": {"type": "string"},
                        },
                    }
                }
            },
        }
    },
    responses={
        code: {"description": msg}
        for code, msg in {
            401: "Locked",
            403: "Origin or CSRF rejected",
            408: "Upload timeout",
            409: "Identity conflict",
            413: "Too large",
            415: "Unsupported media",
            422: "Invalid file",
            429: "Busy",
            503: "Unavailable",
            507: "Capacity exceeded",
        }.items()
    },
)
async def upload_attachment(
    request: Request, response: Response, key: str | None = Depends(get_idempotency_key)
) -> AttachmentRead:
    """Owner session, trusted Origin and X-CSRF-Token required. Streams multipart file to private storage.
    Accepted defaults are PDF, PNG, JPEG, UTF-8 TXT and MD. Retry safely with Idempotency-Key.
    """
    if not request.headers.get("origin"):
        raise OriginRejectedError()
    _, params = multipart.parse_options_header(request.headers.get("content-type", ""))
    boundary = params.get("boundary", "")
    if not re.fullmatch(r"[a-zA-Z0-9'()+_,./:=?-]{1,70}", boundary):
        raise DomainValidationError("Invalid multipart boundary.")
    try:
        declared_bytes = max(0, int(request.headers.get("content-length") or 0))
    except ValueError:
        declared_bytes = 0

    store = getattr(request.app.state, "storage", None)
    if store is None:
        raise Unavailable("Storage subsystem is not initialized.")
    session_factory = request.app.state.session_factory
    try:
        upload = await run_in_threadpool(
            Ingestion,
            store,
            boundary,
            session_factory=session_factory,
            declared_bytes=declared_bytes,
        )
        try:
            with fail_after(store.cfg.storage_timeout_seconds):
                async for chunk in request.stream():
                    for i in range(0, len(chunk), BLOCK):
                        await run_in_threadpool(upload.feed, chunk[i : i + BLOCK])
            await run_in_threadpool(upload.finish)
            item = await run_in_threadpool(store.publish, session_factory, upload, key)
            response.headers["ETag"] = format_etag(item.version)
            return item
        finally:
            with CancelScope(shield=True):
                await run_in_threadpool(upload.close)
    except (multipart.MultipartError, UnicodeError) as exc:
        raise DomainValidationError("Invalid multipart or text encoding.") from exc
    except TimeoutError as exc:
        raise UploadTimeout() from exc
    except OSError as exc:
        raise Unavailable() from exc


def byte_range(header: str, size: int) -> tuple[int, int] | None:
    if size <= 0:
        return None
    match = re.fullmatch(r"bytes=([0-9]{0,19})-([0-9]{0,19})", header.strip())
    if not match or not any(match.groups()):
        return None
    left, right = match.groups()
    if not left:
        suffix = int(right)
        if suffix <= 0:
            return None
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(left)
        end = min(size - 1, int(right)) if right else size - 1
    return (start, end) if 0 <= start <= end < size else None


class DocumentResponse(StreamingResponse):
    """Non-blocking chunked file stream releasing file handle and bounded read slot on exit or abort."""

    def __init__(self, stream: object, start: int, length: int, *, store: object, **kwargs: object) -> None:
        self.stream = stream
        self._store = store

        async def chunks() -> AsyncIterator[bytes]:
            await run_in_threadpool(self.stream.seek, start)
            remaining = length
            while remaining > 0:
                block = await run_in_threadpool(self.stream.read, min(remaining, BLOCK))
                if not block:
                    raise Unavailable()
                remaining -= len(block)
                yield block

        super().__init__(chunks(), **kwargs)  # type: ignore[arg-type]

    async def __call__(self, scope: object, receive: object, send: object) -> None:
        try:
            await super().__call__(scope, receive, send)  # type: ignore[arg-type]
        finally:
            with CancelScope(shield=True):
                try:
                    await run_in_threadpool(self.stream.close)
                finally:
                    self._store.release_read_slot()  # type: ignore[attr-defined]


BINARY = {
    "content": {
        mime: {"schema": {"type": "string", "format": "binary"}}
        for mime in ["application/pdf", "image/jpeg", "image/png", "text/plain", "text/markdown"]
    }
}
DELIVERY = {
    200: BINARY,
    206: BINARY,
    304: {"description": "Unchanged"},
    416: {"description": "Invalid single byte range"},
    503: {"description": "File unavailable"},
}


@router.head("/{attachment_id}/download", response_class=Response)
@router.get("/{attachment_id}/download", response_class=Response, responses=DELIVERY)
@router.head("/{attachment_id}/content", response_class=Response)
@router.get("/{attachment_id}/content", response_class=Response, responses=DELIVERY)
def content(
    attachment_id: uuid.UUID,
    request: Request,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> Response:
    """Owner session required. Inline PDF view or binary download with strong ETag, If-Range,
    If-Modified-Since, If-None-Match, and bounded HTTP 206 single byte-range streaming.
    """
    store = getattr(request.app.state, "storage", None)
    if store is None:
        raise Unavailable()

    stream = None
    slot_held = False
    try:
        with transaction_scope(session_factory) as db:
            item = library_service.get_attachment(db, attachment_id)
            obj = db.get(FileObject, item.file_object_id) if item.file_object_id else None
            if (
                not obj
                or (obj.content_hash, obj.mime_type, obj.byte_size)
                != (item.content_hash, item.mime_type, item.size_bytes)
            ):
                raise Unavailable()
            created_at = obj.created_at or item.created_at
            db.expunge(obj)

        size = item.size_bytes
        tag = f'"{item.content_hash}"'
        last_mod_dt = created_at.astimezone(timezone.utc).replace(microsecond=0)
        last_modified = format_datetime(last_mod_dt, usegmt=True)
        is_download = request.url.path.endswith("/download")
        mode = "inline" if item.mime_type == "application/pdf" and not is_download else "attachment"
        safe_name = filename(item.original_name)
        fallback_name = ascii_fallback_filename(safe_name)

        headers = {
            "ETag": tag,
            "Last-Modified": last_modified,
            "Accept-Ranges": "bytes",
            "Content-Type": item.mime_type,
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Content-Disposition": f"{mode}; filename=\"{fallback_name}\"; filename*=UTF-8''{quote(safe_name, safe='')}",
        }

        if_none_match = request.headers.get("if-none-match", "")
        has_valid_range_req = (
            request.method == "GET"
            and "range" in request.headers
            and request.headers.get("if-range", tag) == tag
        )

        if any(v.strip().removeprefix("W/") in ("*", tag) for v in if_none_match.split(",")):
            with store.open_for_stream(obj, verify_hash=False, factory=session_factory):
                pass
            return Response(status_code=304, headers=headers)
        if not if_none_match and "if-modified-since" in request.headers:
            try:
                ims = parsedate_to_datetime(request.headers["if-modified-since"])
                if ims.tzinfo is None:
                    ims = ims.replace(tzinfo=timezone.utc)
                if last_mod_dt <= ims.astimezone(timezone.utc):
                    with store.open_for_stream(obj, verify_hash=False, factory=session_factory):
                        pass
                    return Response(status_code=304, headers=headers)
            except (TypeError, ValueError):
                pass

        start, end, status = 0, size - 1, 200
        if has_valid_range_req:
            bounds = byte_range(request.headers["range"], size)
            if not bounds:
                with store.open_for_stream(obj, verify_hash=False, factory=session_factory):
                    pass
                return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
            start, end = bounds
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"

        headers["Content-Length"] = str(end - start + 1)
        if request.method == "HEAD":
            with store.open_for_stream(obj, verify_hash=False, factory=session_factory):
                pass
            return Response(headers=headers)

        verify_hash = status == 200 and (is_download or store.cfg.storage_verify_on_full_download)
        store.acquire_read_slot()
        slot_held = True
        stream = store.open_for_stream(obj, verify_hash=verify_hash, factory=session_factory)

        result = DocumentResponse(
            stream,
            start,
            end - start + 1,
            store=store,
            status_code=status,
            headers=headers,
        )
        stream = None
        slot_held = False
        return result
    except OSError as exc:
        raise Unavailable() from exc
    finally:
        if stream is not None:
            stream.close()
        if slot_held:
            store.release_read_slot()


@router.get("/{attachment_id}", response_model=AttachmentRead, response_model_by_alias=True)
def get_attachment_endpoint(
    attachment_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.get_attachment(db, attachment_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{attachment_id}/reading-progress",
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_attachment_reading_progress_endpoint(
    attachment_id: uuid.UUID,
    payload: AttachmentReadingProgressUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.update_attachment_reading_progress(
            db,
            attachment_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{attachment_id}",
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_attachment_metadata_endpoint(
    attachment_id: uuid.UUID,
    payload: AttachmentMetadataUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.update_attachment_metadata(
            db,
            attachment_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{attachment_id}",
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_attachment_endpoint(
    attachment_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.soft_delete_attachment(
            db,
            attachment_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
