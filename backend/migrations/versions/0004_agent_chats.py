"""Repository-scoped chat history and resumable context."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_chats",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("scope", sa.String(), nullable=False, index=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("summarized", sa.Integer(), nullable=False),
        sa.Column("use_memory", sa.Boolean(), nullable=False),
        sa.Column("suggest_memory", sa.Boolean(), nullable=False),
        sa.Column(
            "updated",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "chat_exchanges",
        sa.Column(
            "chat_id", sa.String(), sa.ForeignKey("agent_chats.id"), primary_key=True
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("page", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
    )


def downgrade():
    op.drop_table("chat_exchanges")
    op.drop_table("agent_chats")
