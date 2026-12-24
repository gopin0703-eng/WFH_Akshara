"""Add granular activity frequency and continuous inactivity columns to activity_events."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_activity_telemetry"
down_revision = "0003_enterprise"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("activity_events") as batch_op:
        batch_op.add_column(sa.Column("continuous_inactivity_seconds", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("keyboard_count", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("mouse_move_count", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("mouse_click_count", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("scroll_count", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("last_interaction_at", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("activity_events") as batch_op:
        batch_op.drop_column("last_interaction_at")
        batch_op.drop_column("scroll_count")
        batch_op.drop_column("mouse_click_count")
        batch_op.drop_column("mouse_move_count")
        batch_op.drop_column("keyboard_count")
        batch_op.drop_column("continuous_inactivity_seconds")
