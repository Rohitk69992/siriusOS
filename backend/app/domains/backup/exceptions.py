"""Typed, redacted exceptions for backup, verification, retention, scheduling, and restoration."""

from __future__ import annotations


class BackupError(RuntimeError):
    """Base exception for backup and recovery operations with safe diagnostic category."""

    category: str = "backup_error"

    def __init__(self, message: str, *, category: str | None = None) -> None:
        super().__init__(message)
        if category is not None:
            self.category = category
        self.detail = message


class BackupConfigurationError(BackupError):
    category = "configuration_error"


class BackupDestinationError(BackupError):
    category = "destination_error"


class BackupConflictError(BackupError):
    category = "concurrency_conflict"


class BackupIntegrityError(BackupError):
    category = "integrity_failure"


class BackupCryptoError(BackupError):
    category = "crypto_error"


class BackupPreflightError(BackupError):
    category = "preflight_rejected"


class BackupRestoreError(BackupError):
    category = "restore_failed"


class BackupCompatibilityError(BackupError):
    category = "compatibility_error"


class BackupReconciliationError(BackupError):
    category = "reconciliation_failed"


class BackupDatabaseError(BackupError):
    category = "database_error"
