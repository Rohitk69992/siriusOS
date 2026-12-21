"""persistent_file_storage_lifecycle

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-08 20:30:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "file_objects",
        sa.Column(
            "integrity_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
    )
    op.add_column("file_objects", sa.Column("integrity_error", sa.Text(), nullable=True))
    op.add_column("file_objects", sa.Column("verified_page_count", sa.Integer(), nullable=True))
    op.add_column(
        "file_objects",
        sa.Column("orphaned_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.drop_constraint(op.f("ck_file_objects_valid_upload_status"), "file_objects", type_="check")
    op.create_check_constraint(
        op.f("ck_file_objects_valid_upload_status"),
        "file_objects",
        "upload_status IN ('pending', 'ready', 'orphaned', 'pending_deletion', 'missing', 'corrupted', 'quarantined')",
    )
    op.create_check_constraint(
        op.f("ck_file_objects_valid_integrity_status"),
        "file_objects",
        "integrity_status IN ('unknown', 'verified', 'missing', 'corrupted')",
    )
    op.create_check_constraint(
        op.f("ck_file_objects_positive_verified_page_count"),
        "file_objects",
        "verified_page_count IS NULL OR verified_page_count >= 1",
    )
    op.create_index("ix_file_objects_upload_status", "file_objects", ["upload_status"], unique=False)

    op.create_table(
        "storage_upload_reservations",
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("declared_bytes", sa.BigInteger(), nullable=False),
        sa.Column("reserved_bytes", sa.BigInteger(), nullable=False),
        sa.Column("staging_key", sa.Text(), nullable=False),
        sa.Column("owner_token", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'committed', 'released', 'expired')",
            name=op.f("ck_storage_upload_reservations_valid_reservation_status"),
        ),
        sa.CheckConstraint(
            "declared_bytes >= 0",
            name=op.f("ck_storage_upload_reservations_nonnegative_declared_bytes"),
        ),
        sa.CheckConstraint(
            "reserved_bytes >= 0",
            name=op.f("ck_storage_upload_reservations_nonnegative_reserved_bytes"),
        ),
        sa.CheckConstraint(
            "char_length(trim(staging_key)) > 0",
            name=op.f("ck_storage_upload_reservations_nonempty_staging_key"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_upload_reservations")),
        sa.UniqueConstraint("staging_key", name=op.f("uq_storage_upload_reservations_staging_key")),
    )
    op.create_index(
        "ix_storage_upload_reservations_active_expires",
        "storage_upload_reservations",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "storage_quarantine_records",
        sa.Column("quarantine_key", sa.Text(), nullable=False),
        sa.Column("original_name", sa.Text(), nullable=False),
        sa.Column("claimed_mime_type", sa.Text(), nullable=False),
        sa.Column("detected_kind", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.Text(), nullable=True),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("reason_code", sa.Text(), nullable=False),
        sa.Column("reason_detail", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'quarantined'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('quarantined', 'purged', 'missing')",
            name=op.f("ck_storage_quarantine_records_valid_quarantine_status"),
        ),
        sa.CheckConstraint(
            "byte_size >= 0",
            name=op.f("ck_storage_quarantine_records_nonnegative_quarantine_bytes"),
        ),
        sa.CheckConstraint(
            "char_length(trim(quarantine_key)) > 0",
            name=op.f("ck_storage_quarantine_records_nonempty_quarantine_key"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_quarantine_records")),
        sa.UniqueConstraint("quarantine_key", name=op.f("uq_storage_quarantine_records_quarantine_key")),
    )
    op.create_index(
        "ix_storage_quarantine_records_active_expires",
        "storage_quarantine_records",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'quarantined'"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_storage_quarantine_records_active_expires",
        table_name="storage_quarantine_records",
        postgresql_where=sa.text("status = 'quarantined'"),
    )
    op.drop_table("storage_quarantine_records")

    op.drop_index(
        "ix_storage_upload_reservations_active_expires",
        table_name="storage_upload_reservations",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_table("storage_upload_reservations")

    op.drop_index("ix_file_objects_upload_status", table_name="file_objects")
    op.drop_constraint(
        op.f("ck_file_objects_positive_verified_page_count"),
        "file_objects",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_file_objects_valid_integrity_status"),
        "file_objects",
        type_="check",
    )
    op.execute(
        """
        UPDATE public.file_objects
        SET upload_status = 'orphaned'
        WHERE upload_status NOT IN ('pending', 'ready', 'orphaned');
        """
    )
    op.drop_constraint(
        op.f("ck_file_objects_valid_upload_status"),
        "file_objects",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_file_objects_valid_upload_status"),
        "file_objects",
        "upload_status IN ('pending', 'ready', 'orphaned')",
    )
    op.drop_column("file_objects", "orphaned_at")
    op.drop_column("file_objects", "verified_page_count")
    op.drop_column("file_objects", "integrity_error")
    op.drop_column("file_objects", "integrity_status")
