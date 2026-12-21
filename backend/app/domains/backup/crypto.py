"""Authenticated streaming chunked AES-256-GCM encryption and key management for SiriusOS backups."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import struct
from typing import BinaryIO

from argon2.low_level import Type as Argon2Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.domains.backup.exceptions import BackupCryptoError
from app.domains.storage import Unavailable, safe_component

MAGIC = b"SRSENC01"
FORMAT_VERSION = 1
CIPHER_NAME = "AES-256-GCM"
DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MiB bounded chunk size
MAX_HEADER_BYTES = 65536
MAX_CHUNK_SIZE = 16 * 1024 * 1024
GCM_TAG_BYTES = 16

ARGON2_MEMORY_KIB = 65536
ARGON2_TIME_COST = 3
ARGON2_PARALLELISM = 1

KEYFILE_FORMAT = "siriusos-backup-key-v1"


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def _b64d(raw: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(raw.encode("ascii"))
    except Exception as exc:
        raise BackupCryptoError("Invalid base64 cryptographic material.") from exc


def derive_key_id(master_key: bytes) -> str:
    """Return a non-secret 16-hex identifier for key matching and rotation visibility."""
    return hashlib.sha256(b"siriusos-backup-key-id:" + master_key).hexdigest()[:16]


def _derive_file_key(master_key: bytes, file_nonce: bytes, entry_name: str) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=file_nonce,
        info=b"siriusos-backup-v1:" + entry_name.encode("utf-8"),
    )
    return hkdf.derive(master_key)


def _chunk_nonce(chunk_index: int, is_final: bool) -> bytes:
    return struct.pack(">QB3x", chunk_index, 1 if is_final else 0)


def _chunk_aad(header_digest: bytes, chunk_index: int, is_final: bool) -> bytes:
    return header_digest + struct.pack(">QB", chunk_index, 1 if is_final else 0)


@dataclass
class BackupKeySpec:
    """Holds backup encryption credentials in memory without exposing secrets in repr/logs."""

    mode: str  # "keyfile" or "passphrase"
    _raw_key: bytes | None = None
    _passphrase: str | None = None
    _passphrase_cache: dict[tuple[bytes, int, int, int], bytes] | None = None
    _session_salt: bytes | None = None

    def __repr__(self) -> str:
        return f"BackupKeySpec(mode={self.mode!r}, key_id={self.static_key_id!r})"

    @property
    def static_key_id(self) -> str | None:
        if self._raw_key is not None:
            return derive_key_id(self._raw_key)
        return None

    def master_key_for_encryption(self) -> tuple[bytes, str, dict[str, object]]:
        if self.mode == "keyfile":
            if self._raw_key is None or len(self._raw_key) != 32:
                raise BackupCryptoError("Invalid 256-bit backup key material.")
            return self._raw_key, "raw-hkdf-sha256", {}

        if self.mode == "passphrase":
            if not self._passphrase:
                raise BackupCryptoError("Backup encryption passphrase cannot be empty.")
            if self._session_salt is None:
                self._session_salt = secrets.token_bytes(16)
            master = self._derive_passphrase_key(
                self._session_salt,
                memory_kib=ARGON2_MEMORY_KIB,
                time_cost=ARGON2_TIME_COST,
                parallelism=ARGON2_PARALLELISM,
            )
            return (
                master,
                "argon2id-hkdf-sha256",
                {
                    "salt": _b64e(self._session_salt),
                    "memory_kib": ARGON2_MEMORY_KIB,
                    "time_cost": ARGON2_TIME_COST,
                    "parallelism": ARGON2_PARALLELISM,
                },
            )
        raise BackupCryptoError("Unsupported backup key specification mode.")

    def master_key_for_decryption(self, header: dict[str, object]) -> bytes:
        kdf = header.get("kdf")
        if kdf == "raw-hkdf-sha256":
            if self._raw_key is None or len(self._raw_key) != 32:
                raise BackupCryptoError("Backup requires a 256-bit backup keyfile; none provided.")
            expected_kid = header.get("key_id")
            actual_kid = derive_key_id(self._raw_key)
            if expected_kid and expected_kid != actual_kid:
                raise BackupCryptoError("Backup encryption key mismatch (wrong key ID).")
            return self._raw_key

        if kdf == "argon2id-hkdf-sha256":
            if not self._passphrase:
                raise BackupCryptoError("Backup requires an encryption passphrase; none provided.")
            kdf_params = header.get("kdf_params")
            if not isinstance(kdf_params, dict):
                raise BackupCryptoError("Malformed Argon2id KDF parameters in backup header.")
            salt_raw = kdf_params.get("salt")
            mem = kdf_params.get("memory_kib")
            t_cost = kdf_params.get("time_cost")
            para = kdf_params.get("parallelism")
            if (
                not isinstance(salt_raw, str)
                or type(mem) is not int
                or type(t_cost) is not int
                or type(para) is not int
                or not (16384 <= mem <= 1048576)
                or not (1 <= t_cost <= 20)
                or not (1 <= para <= 16)
            ):
                raise BackupCryptoError("Unsupported or unsafe Argon2id parameters in backup header.")
            salt = _b64d(salt_raw)
            if len(salt) < 16 or len(salt) > 64:
                raise BackupCryptoError("Invalid KDF salt length in backup header.")
            master = self._derive_passphrase_key(
                salt,
                memory_kib=mem,
                time_cost=t_cost,
                parallelism=para,
            )
            expected_kid = header.get("key_id")
            if expected_kid and expected_kid != derive_key_id(master):
                raise BackupCryptoError("Wrong backup passphrase (key ID verification failed).")
            return master

        raise BackupCryptoError("Unsupported KDF in encrypted backup header.")

    def _derive_passphrase_key(
        self,
        salt: bytes,
        *,
        memory_kib: int,
        time_cost: int,
        parallelism: int,
    ) -> bytes:
        if self._passphrase is None:
            raise BackupCryptoError("Passphrase key derivation requires a passphrase.")
        if self._passphrase_cache is None:
            self._passphrase_cache = {}
        cache_key = (salt, memory_kib, time_cost, parallelism)
        cached = self._passphrase_cache.get(cache_key)
        if cached is not None:
            return cached
        derived = hash_secret_raw(
            secret=self._passphrase.encode("utf-8"),
            salt=salt,
            time_cost=time_cost,
            memory_cost=memory_kib,
            parallelism=parallelism,
            hash_len=32,
            type=Argon2Type.ID,
        )
        self._passphrase_cache[cache_key] = derived
        return derived


def generate_key_file(out_path: Path, *, overwrite: bool = False) -> dict[str, str]:
    """Generate a CSPRNG 256-bit backup key file outside the repository with owner-only permissions."""
    resolved = out_path.resolve(strict=False)
    repo_root = Path(__file__).resolve().parents[4]
    if resolved.is_relative_to(repo_root):
        raise BackupCryptoError("Refusing to write backup key file inside the Git repository tree.")
    if out_path.exists() and not overwrite:
        raise BackupCryptoError("Backup key file already exists; pass --force to replace it.")
    out_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    raw_key = secrets.token_bytes(32)
    key_id = derive_key_id(raw_key)
    payload = {
        "format": KEYFILE_FORMAT,
        "keyId": key_id,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "keyB64": _b64e(raw_key),
    }
    encoded = json.dumps(payload, indent=2).encode("utf-8")
    tmp_path = out_path.parent / f".{out_path.name}.{secrets.token_hex(6)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(tmp_path, flags, 0o600)
    try:
        os.write(fd, encoded)
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, out_path)
    if os.name != "nt":
        os.chmod(out_path, 0o600)
    return {"keyId": key_id, "format": KEYFILE_FORMAT}


def load_key_from_file(key_path: Path) -> BackupKeySpec:
    """Safely load a 256-bit backup key from an external restricted file."""
    try:
        st = safe_component(key_path)
    except (FileNotFoundError, Unavailable, OSError) as exc:
        raise BackupCryptoError("Backup key file does not exist or uses an unsafe symlink/reparse point.") from exc
    if not stat.S_ISREG(st.st_mode) or st.st_size > 16384:
        raise BackupCryptoError("Invalid backup key file format or size.")
    if os.name != "nt" and (st.st_mode & 0o077):
        raise BackupCryptoError("Backup key file must have owner-only (0600) permissions.")
    try:
        raw_text = key_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise BackupCryptoError("Unable to read backup key file.") from exc

    if raw_text.startswith("{"):
        try:
            doc = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise BackupCryptoError("Malformed JSON backup key file.") from exc
        if not isinstance(doc, dict) or doc.get("format") != KEYFILE_FORMAT:
            raise BackupCryptoError("Unsupported backup key file format.")
        key_b64 = doc.get("keyB64")
        if not isinstance(key_b64, str):
            raise BackupCryptoError("Missing key payload in backup key file.")
        raw_key = _b64d(key_b64)
        if len(raw_key) != 32:
            raise BackupCryptoError("Backup key file must decode to exactly 32 bytes.")
        expected_id = doc.get("keyId")
        if expected_id is not None and expected_id != derive_key_id(raw_key):
            raise BackupCryptoError("Backup key file keyId mismatch.")
        return BackupKeySpec(mode="keyfile", _raw_key=raw_key)

    raw_key = _b64d(raw_text)
    if len(raw_key) != 32:
        raise BackupCryptoError("Raw backup key file must decode to exactly 32 bytes.")
    return BackupKeySpec(mode="keyfile", _raw_key=raw_key)


def key_spec_from_passphrase(passphrase: str) -> BackupKeySpec:
    if not passphrase or len(passphrase) < 12:
        raise BackupCryptoError("Backup passphrase must be at least 12 characters.")
    return BackupKeySpec(mode="passphrase", _passphrase=passphrase)


def encrypt_stream(
    src: BinaryIO,
    dst: BinaryIO,
    *,
    key_spec: BackupKeySpec,
    entry_name: str,
    purpose: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict[str, object]:
    """Stream-encrypt plaintext into SRSENC01 authenticated AES-256-GCM chunks.

    Returns plaintext_sha256, plaintext_bytes, ciphertext_sha256, ciphertext_bytes, key_id.
    """
    if not 65536 <= chunk_size <= MAX_CHUNK_SIZE:
        raise BackupCryptoError("Invalid encryption chunk size.")

    master_key, kdf_name, kdf_params = key_spec.master_key_for_encryption()
    file_nonce = secrets.token_bytes(16)
    file_key = _derive_file_key(master_key, file_nonce, entry_name)
    key_id = derive_key_id(master_key)
    aesgcm = AESGCM(file_key)

    header = {
        "version": FORMAT_VERSION,
        "cipher": CIPHER_NAME,
        "kdf": kdf_name,
        "kdf_params": kdf_params,
        "key_id": key_id,
        "chunk_size": chunk_size,
        "file_nonce": _b64e(file_nonce),
        "entry_name": entry_name,
        "purpose": purpose,
    }
    header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(header_bytes) > MAX_HEADER_BYTES:
        raise BackupCryptoError("Encrypted envelope header exceeds maximum size.")
    header_digest = hashlib.sha256(header_bytes).digest()

    pt_hasher = hashlib.sha256()
    ct_hasher = hashlib.sha256()
    pt_bytes = 0
    ct_bytes = 0

    def _write_ct(data: bytes) -> None:
        nonlocal ct_bytes
        dst.write(data)
        ct_hasher.update(data)
        ct_bytes += len(data)

    _write_ct(MAGIC)
    _write_ct(struct.pack(">I", len(header_bytes)))
    _write_ct(header_bytes)

    chunk_index = 0
    current = src.read(chunk_size)
    while True:
        pt_hasher.update(current)
        pt_bytes += len(current)
        next_chunk = src.read(chunk_size) if len(current) == chunk_size else b""
        is_final = len(next_chunk) == 0
        nonce = _chunk_nonce(chunk_index, is_final)
        aad = _chunk_aad(header_digest, chunk_index, is_final)
        ciphertext = aesgcm.encrypt(nonce, current, aad)
        _write_ct(struct.pack(">IB", len(ciphertext), 1 if is_final else 0))
        _write_ct(ciphertext)
        if is_final:
            break
        current = next_chunk
        chunk_index += 1

    return {
        "plaintext_sha256": pt_hasher.hexdigest(),
        "plaintext_bytes": pt_bytes,
        "ciphertext_sha256": ct_hasher.hexdigest(),
        "ciphertext_bytes": ct_bytes,
        "key_id": key_id,
    }


def _read_exact(stream: BinaryIO, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        piece = stream.read(n - len(buf))
        if not piece:
            raise BackupCryptoError("Encrypted backup artifact is truncated or incomplete.")
        buf.extend(piece)
    return bytes(buf)


def decrypt_stream(
    src: BinaryIO,
    dst: BinaryIO | None,
    *,
    key_spec: BackupKeySpec,
    expected_entry_name: str,
    expected_purpose: str | None = None,
) -> dict[str, object]:
    """Stream-decrypt and authenticate an SRSENC01 file, optionally discarding plaintext (verify-only)."""
    ct_hasher = hashlib.sha256()
    pt_hasher = hashlib.sha256()
    ct_bytes = 0
    pt_bytes = 0

    def _read_ct(n: int) -> bytes:
        nonlocal ct_bytes
        data = _read_exact(src, n)
        ct_hasher.update(data)
        ct_bytes += len(data)
        return data

    magic = _read_ct(len(MAGIC))
    if magic != MAGIC:
        raise BackupCryptoError("Unrecognized encrypted backup header magic.")

    header_len = struct.unpack(">I", _read_ct(4))[0]
    if header_len < 2 or header_len > MAX_HEADER_BYTES:
        raise BackupCryptoError("Invalid encrypted backup header length.")

    header_bytes = _read_ct(header_len)
    header_digest = hashlib.sha256(header_bytes).digest()
    try:
        header = json.loads(header_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupCryptoError("Corrupted encrypted backup header.") from exc
    if not isinstance(header, dict):
        raise BackupCryptoError("Malformed encrypted backup header.")

    if header.get("version") != FORMAT_VERSION or header.get("cipher") != CIPHER_NAME:
        raise BackupCryptoError("Unsupported encrypted backup format version or cipher.")
    entry_name = header.get("entry_name")
    if entry_name != expected_entry_name:
        raise BackupCryptoError("Encrypted backup entry binding mismatch (possible file swap or tampering).")
    if expected_purpose is not None and header.get("purpose") != expected_purpose:
        raise BackupCryptoError("Encrypted backup entry purpose mismatch.")

    chunk_size = header.get("chunk_size")
    if type(chunk_size) is not int or not (65536 <= chunk_size <= MAX_CHUNK_SIZE):
        raise BackupCryptoError("Invalid chunk size in encrypted backup header.")
    file_nonce_raw = header.get("file_nonce")
    if not isinstance(file_nonce_raw, str):
        raise BackupCryptoError("Missing file nonce in encrypted backup header.")
    file_nonce = _b64d(file_nonce_raw)
    if len(file_nonce) != 16:
        raise BackupCryptoError("Invalid file nonce length in encrypted backup header.")

    master_key = key_spec.master_key_for_decryption(header)
    file_key = _derive_file_key(master_key, file_nonce, expected_entry_name)
    aesgcm = AESGCM(file_key)

    chunk_index = 0
    saw_final = False
    while True:
        meta = src.read(5)
        if not meta:
            break
        if len(meta) < 5:
            raise BackupCryptoError("Truncated chunk framing in encrypted backup.")
        ct_hasher.update(meta)
        ct_bytes += len(meta)
        ct_len, final_flag = struct.unpack(">IB", meta)
        if saw_final:
            raise BackupCryptoError("Unexpected trailing data after final encrypted chunk.")
        if final_flag not in (0, 1):
            raise BackupCryptoError("Invalid chunk final marker in encrypted backup.")
        is_final = final_flag == 1
        max_ct = chunk_size + GCM_TAG_BYTES
        if ct_len < GCM_TAG_BYTES or ct_len > max_ct:
            raise BackupCryptoError("Corrupted encrypted chunk length.")
        if not is_final and ct_len != max_ct:
            # Non-final chunks must align to chunk_size unless tampered.
            raise BackupCryptoError("Unexpected short non-final encrypted chunk.")

        ciphertext = _read_ct(ct_len)
        nonce = _chunk_nonce(chunk_index, is_final)
        aad = _chunk_aad(header_digest, chunk_index, is_final)
        try:
            plaintext = aesgcm.decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise BackupCryptoError(
                "Backup authentication failed: wrong decryption key or tampered/corrupted artifact."
            ) from exc

        pt_hasher.update(plaintext)
        pt_bytes += len(plaintext)
        if dst is not None and plaintext:
            dst.write(plaintext)
        chunk_index += 1
        if is_final:
            saw_final = True

    if not saw_final:
        raise BackupCryptoError("Encrypted backup stream ended without final authenticated chunk.")

    return {
        "plaintext_sha256": pt_hasher.hexdigest(),
        "plaintext_bytes": pt_bytes,
        "ciphertext_sha256": ct_hasher.hexdigest(),
        "ciphertext_bytes": ct_bytes,
        "key_id": header.get("key_id"),
    }


def encrypt_file(
    src_path: Path,
    dst_path: Path,
    *,
    key_spec: BackupKeySpec,
    entry_name: str,
    purpose: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict[str, object]:
    dst_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with src_path.open("rb") as src, dst_path.open("xb") as dst:
        stats = encrypt_stream(
            src,
            dst,
            key_spec=key_spec,
            entry_name=entry_name,
            purpose=purpose,
            chunk_size=chunk_size,
        )
        dst.flush()
        os.fsync(dst.fileno())
    if os.name != "nt":
        os.chmod(dst_path, 0o600)
    return stats


def decrypt_file(
    src_path: Path,
    dst_path: Path | None,
    *,
    key_spec: BackupKeySpec,
    expected_entry_name: str,
    expected_purpose: str | None = None,
) -> dict[str, object]:
    safe_component(src_path)
    with src_path.open("rb") as src:
        if dst_path is None:
            return decrypt_stream(
                src,
                None,
                key_spec=key_spec,
                expected_entry_name=expected_entry_name,
                expected_purpose=expected_purpose,
            )
        dst_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with dst_path.open("xb") as dst:
            stats = decrypt_stream(
                src,
                dst,
                key_spec=key_spec,
                expected_entry_name=expected_entry_name,
                expected_purpose=expected_purpose,
            )
            dst.flush()
            os.fsync(dst.fileno())
        if os.name != "nt":
            os.chmod(dst_path, 0o600)
        return stats


def encrypt_bytes_to_file(
    raw_bytes: bytes,
    dst_path: Path,
    *,
    key_spec: BackupKeySpec,
    entry_name: str,
    purpose: str,
) -> dict[str, object]:
    import io

    dst_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with io.BytesIO(raw_bytes) as src, dst_path.open("xb") as dst:
        stats = encrypt_stream(
            src,
            dst,
            key_spec=key_spec,
            entry_name=entry_name,
            purpose=purpose,
        )
        dst.flush()
        os.fsync(dst.fileno())
    if os.name != "nt":
        os.chmod(dst_path, 0o600)
    return stats


def decrypt_file_to_bytes(
    src_path: Path,
    *,
    key_spec: BackupKeySpec,
    expected_entry_name: str,
    expected_purpose: str | None = None,
) -> tuple[bytes, dict[str, object]]:
    import io

    safe_component(src_path)
    buf = io.BytesIO()
    with src_path.open("rb") as src:
        stats = decrypt_stream(
            src,
            buf,
            key_spec=key_spec,
            expected_entry_name=expected_entry_name,
            expected_purpose=expected_purpose,
        )
    return buf.getvalue(), stats
