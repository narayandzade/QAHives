"""add test_groups table and link test_cases.group_code

Revision ID: e5f9b2c7d4a1
Revises: d4e8a1b6c3f2
"""
import sqlalchemy as sa
from alembic import op

revision = "e5f9b2c7d4a1"
down_revision = "d4e8a1b6c3f2"
branch_labels = None
depends_on = None

FK_NAME = "fk_test_cases_group_code"

# Copied on purpose: migrations must not import app code that changes later.
DEFAULT_GROUPS = [
    ("LOG", "Login"), ("REG", "Register and email verification"), ("CON", "Contact us"),
    ("PRD", "Product and listing"), ("CRT", "Cart"), ("SVC", "Service page"),
    ("CHK", "Checkout"), ("PAY", "Payment full flow"), ("PSU", "Payment success"),
    ("PFL", "Payment failure"), ("CCH", "Currency change"), ("CDF", "Available and default currency"),
]


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("test_groups"):
        op.create_table(
            "test_groups",
            sa.Column("code", sa.String(8), primary_key=True),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
        op.create_index("ix_test_groups_active_sort", "test_groups", ["is_active", "sort_order"])

    groups = sa.table(
        "test_groups",
        sa.column("code", sa.String), sa.column("title", sa.String),
        sa.column("sort_order", sa.Integer), sa.column("is_active", sa.Boolean),
    )
    existing = {r[0] for r in bind.execute(sa.select(groups.c.code))}

    rows = [
        {"code": c, "title": t, "sort_order": i * 10, "is_active": True}
        for i, (c, t) in enumerate(DEFAULT_GROUPS) if c not in existing
    ]
    # Any group_code already used by test cases but not in the defaults would break the FK.
    # Insert it with its code as the title; rename it later from the UI.
    known = existing | {r["code"] for r in rows}
    used = {r[0] for r in bind.execute(sa.text("SELECT DISTINCT group_code FROM test_cases"))}
    rows += [{"code": c, "title": c, "sort_order": 1000, "is_active": True} for c in sorted(used - known)]
    if rows:
        op.bulk_insert(groups, rows)

    if FK_NAME not in {fk["name"] for fk in insp.get_foreign_keys("test_cases")}:
        op.create_foreign_key(FK_NAME, "test_cases", "test_groups", ["group_code"], ["code"], ondelete="RESTRICT")


def downgrade():
    op.drop_constraint(FK_NAME, "test_cases", type_="foreignkey")
    op.drop_index("ix_test_groups_active_sort", table_name="test_groups")
    op.drop_table("test_groups")