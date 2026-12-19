import secrets

import pytest

from app.core.config import AppSecuritySettings, DatabaseSettings


def test_production_boundary(monkeypatch, tmp_path):
    db = DatabaseSettings(db_host="db", db_port=5432, db_name="celestial_recovery",
                          db_app_password=secrets.token_hex(32))
    sec = AppSecuritySettings(environment="production", storage_root=tmp_path,
                              csrf_secret_key=secrets.token_hex(32), trusted_hosts=["workspace.example"],
                              allowed_origins=["https://workspace.example"], trusted_proxy_cidrs=["172.29.214.2/32"])
    monkeypatch.setenv("SIRIUSOS_USE_TEST_DB", "0")
    sec.validate_deployment(db, "server-review")
    for change in ({"trusted_proxy_cidrs": []}, {"trusted_proxy_cidrs": ["172.16.0.0/12"]},
                   {"storage_root": None}, {"backup_require_encryption": False},
                   {"trusted_hosts": ["other.example"]}):
        with pytest.raises(RuntimeError):
            sec.model_copy(update=change).validate_deployment(db, "server")
    for mode in ("legacy", "server-test"):
        with pytest.raises(RuntimeError):
            sec.validate_deployment(db, mode)
    with pytest.raises(RuntimeError):
        sec.validate_deployment(db.model_copy(update={"db_app_user": "cluster_admin"}), "server")
