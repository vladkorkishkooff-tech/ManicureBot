"""replace cancelled slot constraint

Revision ID: 9b1f2d3e4a5b
Revises: c6b834a20538
Create Date: 2026-04-30 22:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9b1f2d3e4a5b"
down_revision: Union[str, Sequence[str], None] = "c6b834a20538"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("appointments", schema=None) as batch_op:
        batch_op.drop_constraint("uq_master_appointment_date", type_="unique")

    op.create_index(
        "ix_unique_active_master_appointment_date",
        "appointments",
        ["master_id", "appointment_date"],
        unique=True,
        sqlite_where=sa.text("is_cancelled = 0"),
        postgresql_where=sa.text("is_cancelled = false"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_unique_active_master_appointment_date",
        table_name="appointments",
    )

    with op.batch_alter_table("appointments", schema=None) as batch_op:
        batch_op.create_unique_constraint(
            "uq_master_appointment_date",
            ["master_id", "appointment_date", "is_cancelled"],
        )
