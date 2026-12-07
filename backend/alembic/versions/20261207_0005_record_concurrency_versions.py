"""record_concurrency_versions

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-07 11:18:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TARGET_TABLES: tuple[str, ...] = (
    "custom_database_records",
    "learning_modules",
    "learning_topics",
)


def upgrade() -> None:
    for table in _TARGET_TABLES:
        op.add_column(
            table,
            sa.Column(
                "version",
                sa.Integer(),
                server_default=sa.text("1"),
                nullable=False,
            ),
        )
        op.create_check_constraint(
            f"ck_{table}_valid_version",
            table,
            "version >= 1",
        )
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON public.{table};")
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_touch
                BEFORE UPDATE ON public.{table}
                FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at_and_version();
            """
        )


def downgrade() -> None:
    for table in reversed(_TARGET_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_touch ON public.{table};")
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_updated_at
                BEFORE UPDATE ON public.{table}
                FOR EACH ROW EXECUTE FUNCTION public.sirius_set_updated_at();
            """
        )
        op.drop_constraint(f"ck_{table}_valid_version", table, type_="check")
        op.drop_column(table, "version")
