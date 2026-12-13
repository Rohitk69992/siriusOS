"""Phase 2.7 cryptographic stream, key management, tampering detection, and destination validation tests."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from app.core.config import AppSecuritySettings
from app.domains.backup.crypto import (
    DEFAULT_CHUNK_SIZE,
    BackupKeySpec,
    decrypt_file,
    encrypt_file,
    generate_key_file,
    key_spec_from_passphrase,
    load_key_from_file,
)
from app.domains.backup.destinations import init_backup_destination, open_validated_destination
from app.domains.backup.exceptions import BackupCryptoError, BackupDestinationError


def test_key_generation_and_loading_boundaries(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    with pytest.raises(BackupCryptoError, match="repository"):
        generate_key_file(repo_root / "bad.bkey")

    key_path = tmp_path / "keys" / "synthetic.bkey"
    meta = generate_key_file(key_path)
    assert meta["format"] == "siriusos-backup-key-v1"
    assert len(meta["keyId"]) == 16
    assert key_path.is_file()

    # Overwrite refused without force
    with pytest.raises(BackupCryptoError, match="already exists"):
        generate_key_file(key_path, overwrite=False)

    loaded = load_key_from_file(key_path)
    assert loaded.mode == "keyfile"
    assert loaded.static_key_id == meta["keyId"]
    assert "keyB64" not in repr(loaded)

    # Corrupted keyId mismatch rejected
    doc = json.loads(key_path.read_text(encoding="utf-8"))
    doc["keyId"] = "0" * 16
    bad_id_path = tmp_path / "keys" / "bad-id.bkey"
    bad_id_path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(BackupCryptoError, match="keyId mismatch"):
        load_key_from_file(bad_id_path)

    # Weak passphrase rejected
    with pytest.raises(BackupCryptoError, match="12 characters"):
        key_spec_from_passphrase("short")


@pytest.mark.parametrize(
    "payload_size",
    [
        0,
        17,
        DEFAULT_CHUNK_SIZE,
        (2 * DEFAULT_CHUNK_SIZE) + 137,
    ],
)
def test_streaming_aead_roundtrip_keyfile_and_passphrase(tmp_path: Path, payload_size: int) -> None:
    payload = os.urandom(payload_size) if payload_size else b""
    expected_sha = hashlib.sha256(payload).hexdigest()

    src = tmp_path / "plain.bin"
    src.write_bytes(payload)

    key_path = tmp_path / "test.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    enc_path = tmp_path / "plain.bin.senc"
    enc_stats = encrypt_file(
        src,
        enc_path,
        key_spec=key_spec,
        entry_name="objects/aa/bb/sample",
        purpose="vault-object",
    )
    assert enc_stats["plaintext_sha256"] == expected_sha
    assert enc_stats["plaintext_bytes"] == payload_size

    dec_path = tmp_path / "restored.bin"
    dec_stats = decrypt_file(
        enc_path,
        dec_path,
        key_spec=key_spec,
        expected_entry_name="objects/aa/bb/sample",
        expected_purpose="vault-object",
    )
    assert dec_stats["plaintext_sha256"] == expected_sha
    assert dec_path.read_bytes() == payload

    # Passphrase mode check on boundary sizes
    if payload_size in (17, DEFAULT_CHUNK_SIZE + 137) or payload_size == 0:
        pass_spec = key_spec_from_passphrase("synthetic-recovery-passphrase-2026!")
        p_enc = tmp_path / "pass.bin.senc"
        encrypt_file(
            src,
            p_enc,
            key_spec=pass_spec,
            entry_name="database/workspace.dump",
            purpose="database-dump",
        )
        p_dec = tmp_path / "pass-restored.bin"
        decrypt_file(
            p_enc,
            p_dec,
            key_spec=key_spec_from_passphrase("synthetic-recovery-passphrase-2026!"),
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )
        assert p_dec.read_bytes() == payload


def test_wrong_key_tampering_truncation_trailing_and_entry_swap_detection(tmp_path: Path) -> None:
    payload = b"SiriusOS-AEAD-Verification-Payload-" * 60_000  # ~2.1 MiB -> 3 chunks
    src = tmp_path / "data.bin"
    src.write_bytes(payload)

    key_a_path = tmp_path / "a.bkey"
    key_b_path = tmp_path / "b.bkey"
    generate_key_file(key_a_path)
    generate_key_file(key_b_path)
    key_a = load_key_from_file(key_a_path)
    key_b = load_key_from_file(key_b_path)

    enc_path = tmp_path / "data.senc"
    encrypt_file(
        src,
        enc_path,
        key_spec=key_a,
        entry_name="database/workspace.dump",
        purpose="database-dump",
    )
    raw = enc_path.read_bytes()

    # 1. Wrong keyfile rejected
    with pytest.raises(BackupCryptoError, match="key mismatch|authentication failed"):
        decrypt_file(
            enc_path,
            None,
            key_spec=key_b,
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )

    # 2. Wrong key mode (passphrase for keyfile-encrypted archive) rejected
    with pytest.raises(BackupCryptoError, match="keyfile"):
        decrypt_file(
            enc_path,
            None,
            key_spec=key_spec_from_passphrase("wrong-passphrase-mode-2026!"),
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )

    # 3. Entry swap attack rejected (valid ciphertext moved to different expected_entry_name)
    with pytest.raises(BackupCryptoError, match="entry binding mismatch"):
        decrypt_file(
            enc_path,
            None,
            key_spec=key_a,
            expected_entry_name="objects/aa/bb/other",
            expected_purpose="database-dump",
        )

    # 4. Same-length 1-byte tampering inside encrypted ciphertext rejected
    tampered = bytearray(raw)
    tampered[-25] ^= 0x01
    tampered_path = tmp_path / "tampered.senc"
    tampered_path.write_bytes(tampered)
    with pytest.raises(BackupCryptoError, match="authentication failed"):
        decrypt_file(
            tampered_path,
            None,
            key_spec=key_a,
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )

    # 5. Truncation attack (missing final chunk) rejected
    trunc_path = tmp_path / "truncated.senc"
    trunc_path.write_bytes(raw[: DEFAULT_CHUNK_SIZE + 500])
    with pytest.raises(BackupCryptoError, match="truncated|ended without final"):
        decrypt_file(
            trunc_path,
            None,
            key_spec=key_a,
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )

    # 6. Trailing byte injection after final chunk rejected
    trailing_path = tmp_path / "trailing.senc"
    trailing_path.write_bytes(raw + b"\x00\x00\x00\x10\x01" + (b"\x00" * 16))
    with pytest.raises(BackupCryptoError, match="trailing"):
        decrypt_file(
            trailing_path,
            None,
            key_spec=key_a,
            expected_entry_name="database/workspace.dump",
            expected_purpose="database-dump",
        )

    # 7. Passphrase wrong-passphrase rejection
    p_enc = tmp_path / "pass.senc"
    encrypt_file(
        src,
        p_enc,
        key_spec=key_spec_from_passphrase("correct-passphrase-2026!"),
        entry_name="manifest.json",
        purpose="manifest",
    )
    with pytest.raises(BackupCryptoError, match="Wrong backup passphrase|authentication failed"):
        decrypt_file(
            p_enc,
            None,
            key_spec=key_spec_from_passphrase("incorrect-passphrase-2026!"),
            expected_entry_name="manifest.json",
            expected_purpose="manifest",
        )


def test_destination_validation_identity_and_isolation(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    vault = tmp_path / "vault"
    vault.mkdir()
    sec = AppSecuritySettings(environment="test", storage_root=vault)

    # Rejects repo-local, relative, traversal, and overlapping storage paths
    with pytest.raises(BackupDestinationError, match="repository"):
        init_backup_destination(repo_root / "backups" / "test", role="primary", environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="absolute"):
        init_backup_destination(Path("relative/backups"), role="primary", environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="overlap"):
        init_backup_destination(vault / "nested-backups", role="primary", environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="cloud"):
        init_backup_destination(tmp_path / "OneDrive" / "sirius-backups", role="primary", environment="test", cfg=sec)

    # Missing secondary destination fails closed (never auto-creates missing external drive)
    missing_usb = tmp_path / "disconnected-usb" / "sirius-secondary"
    with pytest.raises(BackupDestinationError, match="does not exist or is disconnected"):
        open_validated_destination(
            missing_usb, expected_role="secondary", expected_environment="test", cfg=sec
        )
    assert not missing_usb.exists()

    # Non-empty unidentified folder rejected
    dirty = tmp_path / "dirty"
    dirty.mkdir()
    (dirty / "unrelated.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(BackupDestinationError, match="unidentified"):
        init_backup_destination(dirty, role="primary", environment="test", cfg=sec)

    # Role, environment, and destinationId mismatches fail closed
    prim = init_backup_destination(tmp_path / "primary-bk", role="primary", environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="role mismatch"):
        open_validated_destination(prim.root, expected_role="secondary", expected_environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="environment mismatch"):
        open_validated_destination(prim.root, expected_role="primary", expected_environment="development", cfg=sec)

    sec_dest = init_backup_destination(tmp_path / "secondary-bk", role="secondary", environment="test", cfg=sec)
    with pytest.raises(BackupDestinationError, match="identity mismatch"):
        open_validated_destination(
            sec_dest.root,
            expected_role="secondary",
            expected_environment="test",
            expected_destination_id="00000000-0000-0000-0000-000000000000",
            cfg=sec,
        )

    # Disk space preflight rejects insufficient space
    with pytest.raises(BackupDestinationError, match="Insufficient free disk space"):
        open_validated_destination(
            prim.root,
            expected_role="primary",
            expected_environment="test",
            cfg=sec,
            min_free_bytes=10**16,
        )

    # Symlink / junction destination rejected
    link_target = tmp_path / "link-target"
    link_target.mkdir()
    sym_dest = tmp_path / "sym-dest"
    linked = False
    try:
        os.symlink(link_target, sym_dest, target_is_directory=True)
        linked = True
    except OSError:
        if os.name == "nt":
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(sym_dest), str(link_target)],
                capture_output=True,
                text=True,
            )
            linked = res.returncode == 0
    if linked:
        with pytest.raises(BackupDestinationError):
            init_backup_destination(sym_dest, role="primary", environment="test", cfg=sec)
