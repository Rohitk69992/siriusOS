"""Offline Phase 2.5 source archive inspection. Prints aggregate counts only."""
import argparse
import hashlib
import json
import re
import stat
import zipfile
from pathlib import Path
from datetime import datetime
from urllib.parse import urlsplit

DOMAINS = frozenset("""
inbox resources collections tags notes attachments tasks projects learningTracks
learningSessions goals calendarEvents focusSessions databases activities savedViews
""".split())
STRUCTURED = {"workspace.json", "preferences.json", "blobs.json", "meta.json", "undefined.json"}
OBJECT = re.compile(r"objects/[0-9a-f]{64}")
MIB = 1024 * 1024
MAX_ARCHIVE_BYTES = 680 * MIB


class ArchiveError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise ArchiveError(reason)


def unique_object(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "duplicate JSON key")
    return value


def read_verified_archive(path: Path):
    require(path.is_file() and path.stat().st_size <= MAX_ARCHIVE_BYTES, "archive size")
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = set(archive.namelist())
        require(len(names) == len(entries) <= 4102, "duplicate or excessive entries")
        require(STRUCTURED | {"manifest.json"} <= names, "incomplete archive")
        hashes = {}
        documents = {}
        total = 0
        for info in entries:
            name = info.filename
            binary = bool(OBJECT.fullmatch(name))
            require(binary or name in STRUCTURED | {"manifest.json"}, "unknown archive entry")
            require(info.compress_type == zipfile.ZIP_STORED and not info.flag_bits & 1, "unsupported encoding")
            require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG), "nonregular entry")
            limit = (128 if binary else 32) * MIB
            require(info.file_size <= limit, "entry limit exceeded")
            total += info.file_size
            require(total <= 672 * MIB, "expanded archive limit exceeded")
            digest = hashlib.sha256()
            body = bytearray()
            with archive.open(info) as stream:
                while block := stream.read(MIB):
                    digest.update(block)
                    if not binary:
                        body.extend(block)
            if binary:
                require(name == "objects/" + digest.hexdigest(), "object integrity failure")
            else:
                documents[name] = json.loads(body, object_pairs_hook=unique_object)
            if name != "manifest.json":
                hashes[name] = digest.hexdigest()
        manifest = documents["manifest.json"]
        require(manifest["format"] == "siriusos-backup-zip" and manifest["formatVersion"] == 2
                and manifest["purpose"] == "migration", "unsupported archive format")
        require(type(manifest["databaseVersion"]) is int and manifest["databaseVersion"] in (1, 2) and type(manifest["workspaceSchemaVersion"]) is int and manifest["workspaceSchemaVersion"] in (0, 1, 2), "unsupported schema")
        origin = urlsplit(manifest["sourceOrigin"])
        require(origin.scheme in ("http", "https") and origin.hostname and not origin.username
                and not origin.password and not origin.path and not origin.query and not origin.fragment,
                "invalid source origin")
        require(datetime.fromisoformat(manifest["exportedAt"]).tzinfo is not None, "invalid export time")
        require(hashes == manifest["checksums"], "manifest checksum mismatch")
        identity = json.dumps(sorted(hashes.items()), separators=(",", ":")).encode()
        require(hashlib.sha256(identity).hexdigest() == manifest["snapshotId"], "snapshot identity mismatch")
        absent = documents["undefined.json"]
        require(isinstance(absent, dict) and set(absent) == {"workspace.json", "preferences.json", "meta.json"},
                "invalid optional-field map")
        for name, paths in absent.items():
            require(isinstance(paths, list), "invalid optional-field paths")
            for parts in paths:
                require(isinstance(parts, list) and 0 < len(parts) <= 128, "invalid optional-field path")
                parent = documents[name]
                for key in parts:
                    if isinstance(parent, dict):
                        require(isinstance(key, str) and key in parent, "unknown optional field")
                    else:
                        require(isinstance(parent, list) and type(key) is int and 0 <= key < len(parent),
                                "invalid optional-field index")
                    parent = parent[key]
                require(parent is None, "optional-field value mismatch")
        workspace = documents["workspace.json"]
        require(workspace.get("schemaVersion") == manifest["workspaceSchemaVersion"], "schema mismatch")
        require(set(workspace) <= DOMAINS | {"schemaVersion"}, "unknown workspace collection")
        present = set(workspace) - {"schemaVersion"}
        prefs = documents["preferences.json"]
        require(isinstance(prefs, dict), "invalid preferences document")
        if workspace["schemaVersion"] < 2:
            for key in DOMAINS - present:
                workspace[key] = []
        # Historical schema 0/1/early-2 snapshots may omit or leave undefined optional preference containers.
        undefined_pref_paths = {tuple(p) for p in absent.get("preferences.json", [])}
        for key, fallback in (("pinnedItemRefs", []), ("reviewReflections", {})):
            if key not in prefs or (key,) in undefined_pref_paths:
                prefs[key] = fallback
        require(isinstance(prefs["pinnedItemRefs"], list), "invalid pinned items")
        require(isinstance(prefs["reviewReflections"], dict), "invalid review reflections")
        require(set(workspace) == DOMAINS | {"schemaVersion"}, "workspace schema")
        require(all(isinstance(workspace[k], list) for k in DOMAINS), "invalid workspace collections")
        counts = {key: len(workspace[key]) for key in present}
        require(counts == manifest["recordCounts"], "collection count mismatch")
        for key in DOMAINS:
            require(all(isinstance(row, dict) for row in workspace[key]), "invalid entity record")
            ids = [row["id"] for row in workspace[key]]
            require(all(isinstance(i, str) and i for i in ids) and len(ids) == len(set(ids)), "invalid entity identity")
        files = {}
        referenced = set()
        inventory = documents["blobs.json"]
        require(isinstance(inventory, list) and len(inventory) <= 4096, "file count limit")
        logical_bytes = 0
        for entry in inventory:
            name = entry["archivePath"]
            require(entry["id"] not in files and name in names and OBJECT.fullmatch(name), "invalid file mapping")
            require(entry["sha256"] == hashes[name] and entry["sizeBytes"] == archive.getinfo(name).file_size,
                    "file metadata mismatch")
            logical_bytes += archive.getinfo(name).file_size
            require(logical_bytes <= 512 * MIB, "logical byte limit")
            files[entry["id"]] = entry
            referenced.add(name)
        require(referenced == {n for n in names if OBJECT.fullmatch(n)}, "unmapped object")
        for row in workspace["attachments"]:
            entry = files.get(row["id"])
            require(entry and row["sizeBytes"] == entry["sizeBytes"] and row["contentHash"] == entry["sha256"],
                    "attachment integrity mismatch")
        require(set(files) == {row["id"] for row in workspace["attachments"]}, "unbound source binary")
        return documents


def inspect_archive(path: Path):
    docs = read_verified_archive(path)
    return {"records": sum(docs["manifest.json"]["recordCounts"].values()),
            "logicalFiles": len(docs["blobs.json"]),
            "physicalFiles": len({blob["sha256"] for blob in docs["blobs.json"]})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect_archive(args.archive)))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, RuntimeError, zipfile.BadZipFile):
        parser.exit(1, "Migration source archive rejected. No destination writes occurred.\n")
