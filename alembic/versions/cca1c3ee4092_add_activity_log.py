import sqlalchemy as sa
from alembic import op

revision = "cca1c3ee4092"
down_revision = "c7d2e91f4b3a"
branch_labels = None
depends_on = None


def has_table(name):
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade():
    if has_table("activity_log"):
        return
    op.create_table(
        "activity_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_activity_entity", "activity_log", ["entity_type", "entity_id"])
    op.create_index("ix_activity_user", "activity_log", ["user_id", "created_at"])
    op.create_index("ix_activity_project", "activity_log", ["project_id", "created_at"])
    op.create_index("ix_activity_created", "activity_log", ["created_at"])


def downgrade():
    if has_table("activity_log"):
        op.drop_table("activity_log")