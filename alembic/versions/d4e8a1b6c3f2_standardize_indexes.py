"""standardize indexes and constraints

Revision ID: d4e8a1b6c3f2
Revises: cca1c3ee4092
"""
import sqlalchemy as sa
from alembic import op

revision = "d4e8a1b6c3f2"
down_revision = "cca1c3ee4092"
branch_labels = None
depends_on = None

NEW_INDEXES = [
    ("ix_activity_entity", "activity_log", ["entity_type", "entity_id", "created_at"]),
    ("ix_projects_active_created", "projects", ["is_active", "created_at"]),
    ("ix_project_tests_case", "project_tests", ["test_case_id"]),
    ("ix_project_tests_project_applicable", "project_tests", ["project_id", "applicable"]),
    ("ix_runs_project_queued", "runs", ["project_id", "queued_at"]),
    ("ix_runs_status_queued", "runs", ["status", "queued_at"]),
    ("ix_runs_queued", "runs", ["queued_at"]),
    ("ix_run_results_run_status", "run_results", ["run_id", "status"]),
    ("ix_run_results_case_run", "run_results", ["test_case_id", "run_id"]),
    ("ix_test_cases_group_active", "test_cases", ["group_code", "is_active"]),
    ("ix_users_active_role", "users", ["is_active", "role"]),
]
OLD_INDEXES = [
    ("ix_runs_project_id", "runs", "project_id"),
    ("ix_runs_status", "runs", "status"),
    ("ix_run_results_run_id", "run_results", "run_id"),
]


def _index_names(table):
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def _columns(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade():
    if "ix_activity_entity" in _index_names("activity_log"):
        op.drop_index("ix_activity_entity", table_name="activity_log")

    for name, table, cols in NEW_INDEXES:
        if name not in _index_names(table):
            op.create_index(name, table, cols)

    for name, table, _ in OLD_INDEXES:
        if name in _index_names(table):
            op.drop_index(name, table_name=table)

    with op.batch_alter_table("activity_log") as batch:
        batch.alter_column(
            "id",
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=False,
            autoincrement=True,
        )

    if "updated_at" not in _columns("settings"):
        with op.batch_alter_table("settings") as batch:
            batch.add_column(
                sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now())
            )
        with op.batch_alter_table("settings") as batch:
            batch.alter_column("updated_at", existing_type=sa.DateTime(), server_default=None)


def downgrade():
    with op.batch_alter_table("settings") as batch:
        batch.drop_column("updated_at")

    with op.batch_alter_table("activity_log") as batch:
        batch.alter_column(
            "id",
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=False,
            autoincrement=True,
        )

    for name, table, col in OLD_INDEXES:
        op.create_index(name, table, [col])

    for name, table, _ in reversed(NEW_INDEXES):
        op.drop_index(name, table_name=table)