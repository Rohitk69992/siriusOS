"""Prepare verified objects through the normal storage reservation and publication protocol."""
import re
import secrets
from zipfile import ZipFile

from app.cli.migration_archive import require
from app.domains.storage import BLOCK, Ingestion, Storage, filename


def prepare_objects(archive: ZipFile, documents, store: Storage, factory):
    inventory = {item["id"]: item for item in documents["blobs.json"]}
    result = {}
    for attachment in documents["workspace.json"]["attachments"]:
        logical_id = attachment["id"]
        item = inventory[logical_id]
        original_name = filename(attachment["originalName"])
        mime = attachment.get("mimeType") or item["mimeType"]
        require(isinstance(mime, str) and re.fullmatch(r"[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+", mime),
                "invalid source media type")
        require(mime == item["mimeType"], "inconsistent source media type")
        boundary = secrets.token_hex(24)
        upload = Ingestion(store, boundary, session_factory=factory, declared_bytes=item["sizeBytes"], migration=True)
        try:
            header = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{original_name}"'
                      f'\r\nContent-Type: {mime}\r\n\r\n').encode()
            upload.feed(header)
            with archive.open(item["archivePath"]) as content:
                while block := content.read(BLOCK):
                    upload.feed(block)
            upload.feed(f"\r\n--{boundary}--\r\n".encode())
            upload.finish()
            require(upload.sha.hexdigest() == item["sha256"] and upload.size == item["sizeBytes"],
                    "source binary changed before publication")
            require(upload.kind == attachment["fileKind"], "file kind differs from verified content")
            result[logical_id] = store.publish(factory, upload, None, prepare_object_only=True)
        finally:
            upload.close()
    return result
