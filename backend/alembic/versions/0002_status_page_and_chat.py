"""Recovery threshold, chat alerts and the public status page.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Every new column is optional or has a default, so existing rows stay valid.
    op.add_column("users", sa.Column("chat_webhook", sa.String(500)))
    op.add_column("users", sa.Column("status_slug", sa.String(40)))
    op.add_column("users", sa.Column("status_title", sa.String(100)))
    op.create_unique_constraint("users_status_slug_key", "users", ["status_slug"])
    op.add_column(
        "monitors",
        sa.Column("recovery_threshold", sa.Integer(), server_default="2", nullable=False),
    )
    op.add_column(
        "monitors", sa.Column("chat_alerts", sa.Boolean(), server_default="true", nullable=False)
    )
    op.add_column(
        "monitors",
        sa.Column("on_status_page", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "emails", sa.Column("channel", sa.String(10), server_default="email", nullable=False)
    )


def downgrade() -> None:
    op.execute("DELETE FROM emails WHERE channel <> 'email'")
    op.drop_column("emails", "channel")
    for name in ("on_status_page", "chat_alerts", "recovery_threshold"):
        op.drop_column("monitors", name)
    op.drop_constraint("users_status_slug_key", "users")
    for name in ("status_title", "status_slug", "chat_webhook"):
        op.drop_column("users", name)
