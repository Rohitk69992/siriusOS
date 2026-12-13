"""Synthetic offline validation cases; no database or owner files."""
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from app.cli.migration_archive import ArchiveError, DOMAINS, inspect_archive


def build_archive(path: Path, *, damage=False, unknown=False, missing=False, schema=2):
    binary = b"synthetic document"
    sha = hashlib.sha256(binary).hexdigest()
    name = "objects/" + sha
    row = {"id": "synthetic", "sizeBytes": len(binary), "contentHash": sha}
    snapshot = {domain: [] for domain in DOMAINS}
    snapshot.update(schemaVersion=schema, attachments=[row])
    if schema < 2:
        snapshot.pop("savedViews")
    if unknown:
        snapshot["futureDomain"] = [{"id": "future"}]
    inventory = [] if missing else [dict(id=row["id"], sizeBytes=len(binary), sha256=sha,
                                       mimeType="text/plain", updatedAt="2020-01-01T00:00:00Z", archivePath=name)]
    entries = {key: json.dumps(value).encode() for key, value in {
        "workspace.json": snapshot, "preferences.json": {}, "meta.json": {}, "blobs.json": inventory,
        "undefined.json": {key: [] for key in ("workspace.json", "preferences.json", "meta.json")},
    }.items()}
    entries[name] = binary
    hashes = {key: hashlib.sha256(value).hexdigest() for key, value in entries.items()}
    identity = json.dumps(sorted(hashes.items()), separators=(",", ":")).encode()
    manifest = {"format": "siriusos-backup-zip", "formatVersion": 2, "purpose": "migration",
                "workspaceSchemaVersion": schema, "databaseVersion": 1, "sourceOrigin": "http://127.0.0.1:4175",
                "exportedAt": "2020-01-01T00:00:00Z", "recordCounts": {key: len(snapshot[key]) for key in DOMAINS if key in snapshot},
                "checksums": hashes, "snapshotId": hashlib.sha256(identity).hexdigest()}
    with zipfile.ZipFile(path, "x") as archive:
        for key, value in entries.items():
            archive.writestr(key, b"x" * len(value) if damage and key == name else value)
        archive.writestr("manifest.json", json.dumps(manifest))


@pytest.mark.parametrize("mode", ["damage", "unknown", "missing", "unexpected-member"])
def test_invalid_archive_fails_closed(tmp_path, mode):
    path = tmp_path / "synthetic.zip"
    build_archive(path, **({mode: True} if mode != "unexpected-member" else {}))
    if mode == "unexpected-member":
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("extra.txt", b"fixture")
    with pytest.raises(ArchiveError):
        inspect_archive(path)


def test_valid_synthetic_archive(tmp_path):
    path = tmp_path / "synthetic.zip"
    build_archive(path)
    assert inspect_archive(path) == {"records": 1, "logicalFiles": 1, "physicalFiles": 1}


@pytest.mark.parametrize("version", [0, 1, 3])
def test_source_version_handling(tmp_path, version):
    path = tmp_path / "synthetic.zip"
    build_archive(path, schema=version)
    if version > 2:
        with pytest.raises(ArchiveError, match="unsupported schema"):
            inspect_archive(path)
    else:
        assert inspect_archive(path)["logicalFiles"] == 1
