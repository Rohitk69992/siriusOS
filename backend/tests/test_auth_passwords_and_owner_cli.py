from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import logging
import time

from argon2 import PasswordHasher, Type
import pytest
from sqlalchemy import Engine, func, select

from app.auth.password import Argon2PasswordService, normalize_password, validate_password_policy
from app.auth.service import initialize_owner, reset_owner_password_admin
from app.cli import owner_admin
from app.core.config import AppSecuritySettings
from app.core.exceptions import OwnerAlreadyExistsError, PasswordPolicyError
from app.database.session import create_session_factory
from app.models.owner import Owner, SecurityEvent

# Isolated synthetic test-only credentials (never used outside test suite)
VALID_TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"
ALT_TEST_PASSPHRASE = "vermilion orbit quartz solstice-cascade 2026!"


def test_cli_owner_initialization_and_duplicate_rejection(
    clean_test_db: None,
    app_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SIRIUSOS_USE_TEST_DB", "1")
    prompts = iter([VALID_TEST_PASSPHRASE, VALID_TEST_PASSPHRASE])
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: next(prompts))

    rc = owner_admin.main(["--target", "test", "create-owner", "--username", "owner", "--display-name", "Sirius Owner"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "owner_created"
    assert out["username"] == "owner"
    assert VALID_TEST_PASSPHRASE not in json.dumps(out)

    with app_engine.connect() as conn:
        owner_row = conn.execute(select(Owner.username, Owner.password_hash, Owner.credential_version)).one()
        assert owner_row.username == "owner"
        assert owner_row.password_hash.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
        assert VALID_TEST_PASSPHRASE not in owner_row.password_hash
        assert owner_row.credential_version == 1

    # Duplicate owner creation must be rejected
    dup_prompts = iter([ALT_TEST_PASSPHRASE, ALT_TEST_PASSPHRASE])
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: next(dup_prompts))
    rc_dup = owner_admin.main(["--target", "test", "create-owner"])
    assert rc_dup == 1


def test_cli_confirmation_mismatch_rolls_back_cleanly(
    clean_test_db: None,
    app_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts = iter([VALID_TEST_PASSPHRASE, ALT_TEST_PASSPHRASE])
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: next(prompts))
    rc = owner_admin.main(["--target", "test", "create-owner"])
    assert rc == 1

    with app_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(Owner)).scalar_one() == 0


def test_concurrent_owner_initialization_allows_only_one(
    clean_test_db: None,
    app_engine: Engine,
) -> None:
    sec_settings = AppSecuritySettings(environment="test")
    pw_service = Argon2PasswordService(sec_settings)
    sf = create_session_factory(app_engine)

    def _attempt(idx: int) -> str:
        try:
            initialize_owner(
                sf,
                username="owner",
                display_name=f"Owner {idx}",
                password=VALID_TEST_PASSPHRASE,
                confirm_password=VALID_TEST_PASSPHRASE,
                password_service=pw_service,
                settings=sec_settings,
            )
            return "created"
        except OwnerAlreadyExistsError:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_attempt, [1, 2]))

    assert sorted(results) == ["created", "duplicate"]
    with app_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(Owner)).scalar_one() == 1


def test_password_policy_enforcement_and_unicode_whitespace_rules() -> None:
    settings = AppSecuritySettings(environment="test")

    for weak in (
        "",
        "               ",
        "short123456789",  # 14 chars (< 15)
        "aaaaaaaaaaaaaaaa",
        "abcdefghijklmno",
        "correcthorsebatterystaple",
        "Correct Horse Battery Staple",
        "sirius-demo",
        "owner-1234567890",
        "bad\x00passphrase12345",
        "x" * 129,  # > max 128 rejected rather than truncated
    ):
        with pytest.raises(PasswordPolicyError):
            validate_password_policy(weak, username="owner", settings=settings)

    # Spaces, mixed case, Unicode NFKC, and long 128-char passphrases are preserved intact
    spaced = "  solar nebula   lantern 2026!  "
    assert validate_password_policy(spaced, username="owner", settings=settings) == spaced
    assert normalize_password("\uff21" * 20) == "A" * 20

    max_len_pw = "K" + "9mPq!zXy" * 15 + "1234567"  # 128 chars
    assert len(max_len_pw) == 128
    assert validate_password_policy(max_len_pw, username="owner", settings=settings) == max_len_pw


def test_argon2id_hashing_verification_upgrade_and_no_leak(
    clean_test_db: None,
    app_engine: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sec_settings = AppSecuritySettings(environment="test")
    pw_service = Argon2PasswordService(sec_settings)

    h1 = pw_service.hash_password(VALID_TEST_PASSPHRASE)
    h2 = pw_service.hash_password(VALID_TEST_PASSPHRASE)
    assert h1 != h2
    assert h1.startswith("$argon2id$v=19$m=65536,t=3,p=1$")

    assert pw_service.verify_password(h1, VALID_TEST_PASSPHRASE) is True
    assert pw_service.verify_password(h1, VALID_TEST_PASSPHRASE.strip()) is True
    assert pw_service.verify_password(h1, VALID_TEST_PASSPHRASE + " ") is False  # Spaces preserved
    assert pw_service.verify_password(h1, VALID_TEST_PASSPHRASE.upper()) is False  # Case preserved
    assert pw_service.verify_password("$2b$12$notargon2hash", VALID_TEST_PASSPHRASE) is False
    assert pw_service.verify_password("malformed", VALID_TEST_PASSPHRASE) is False

    # Parameter upgrade detection (from weaker 19 MiB t=2 hash to 64 MiB t=3 hash)
    weaker_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
    legacy_hash = weaker_hasher.hash(VALID_TEST_PASSPHRASE)
    assert pw_service.verify_password(legacy_hash, VALID_TEST_PASSPHRASE) is True
    assert pw_service.needs_rehash(legacy_hash) is True
    assert pw_service.needs_rehash(h1) is False

    # Verify logging never leaks secrets & measure baseline latency
    with caplog.at_level(logging.INFO, logger="siriusos.security"):
        sf = create_session_factory(app_engine)
        initialize_owner(
            sf,
            username="owner",
            display_name="Owner",
            password=VALID_TEST_PASSPHRASE,
            confirm_password=VALID_TEST_PASSPHRASE,
            password_service=pw_service,
            settings=sec_settings,
        )
        t0 = time.perf_counter()
        assert pw_service.verify_password(h1, VALID_TEST_PASSPHRASE) is True
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert elapsed_ms < 2000

    assert VALID_TEST_PASSPHRASE not in caplog.text
    assert "$argon2id$" not in caplog.text


def test_admin_reset_preserves_workspace_data_and_records_event(
    clean_test_db: None,
    app_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.models.knowledge import Tag

    sec_settings = AppSecuritySettings(environment="test")
    pw_service = Argon2PasswordService(sec_settings)
    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=VALID_TEST_PASSPHRASE,
        confirm_password=VALID_TEST_PASSPHRASE,
        password_service=pw_service,
        settings=sec_settings,
    )
    with sf() as db:
        db.add(Tag(name="preserved-knowledge-tag"))
        db.commit()

    reset_owner_password_admin(
        sf,
        new_password=ALT_TEST_PASSPHRASE,
        confirm_password=ALT_TEST_PASSPHRASE,
        password_service=pw_service,
        settings=sec_settings,
    )

    with sf() as db:
        owner = db.scalar(select(Owner))
        assert owner is not None
        assert owner.credential_version == 2
        assert pw_service.verify_password(owner.password_hash, ALT_TEST_PASSPHRASE) is True
        assert db.scalar(select(func.count()).select_from(Tag)) == 1
        ev = db.scalar(select(SecurityEvent).where(SecurityEvent.event_type == "admin_password_reset"))
        assert ev is not None and ev.outcome == "success"
