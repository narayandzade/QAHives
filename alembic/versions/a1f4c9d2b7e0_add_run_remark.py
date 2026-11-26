import sqlalchemy as sa
from alembic import op

revision = "a1f4c9d2b7e0"
down_revision = None
branch_labels = None
depends_on = None


def has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return False
    return column in {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    if not has_column("runs", "remark"):
        op.add_column("runs", sa.Column("remark", sa.Text(), nullable=True))


def downgrade() -> None:
    if has_column("runs", "remark"):
        op.drop_column("runs", "remark")