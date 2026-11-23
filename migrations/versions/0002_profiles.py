"""Profiles: every record now belongs to a person.

Existing rows (from before profiles) are given to an owner profile created here. Its name
is a placeholder and it has the old app-wide PIN, if one was set; the app asks the owner to
finish setting it up (name + PIN) on first open.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-23
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OWNED = ("session_log", "exercise_feedback", "push_subscription", "reminder_log")


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "profile",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("pin_hash", sa.Text(), nullable=True),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    has_data = any(
        bind.execute(sa.text(f"SELECT 1 FROM {t} LIMIT 1")).first()  # noqa: S608
        for t in (*OWNED, "progression", "setting")
    )
    if has_data:
        row = bind.execute(
            sa.text("SELECT value_json FROM setting WHERE key = 'pin_hash'")
        ).first()
        pin = None
        if row and row[0] not in (None, "null"):
            pin = row[0].strip('"')
        bind.execute(
            sa.text(
                "INSERT INTO profile (id, name, pin_hash, is_admin, created_at) "
                "VALUES (1, 'Owner', :pin, 1, :now)"
            ),
            {"pin": pin, "now": datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")},
        )
        bind.execute(sa.text("DELETE FROM setting WHERE key = 'pin_hash'"))

    for table in OWNED:
        with op.batch_alter_table(table, recreate="always") as b:
            b.add_column(sa.Column("profile_id", sa.Integer(), nullable=False, server_default="1"))
            b.create_index(f"ix_{table}_profile_id", ["profile_id"])
            b.create_foreign_key(
                f"fk_{table}_profile", "profile", ["profile_id"], ["id"], ondelete="CASCADE"
            )
    with op.batch_alter_table("reminder_log", recreate="always") as b:
        b.drop_constraint("uq_reminder_once", type_="unique")
        b.create_unique_constraint("uq_reminder_once", ["profile_id", "day", "slot", "method"])

    # progression and setting get a composite primary key (profile_id, ...).
    for table, key_col in (("progression", "slot_id"), ("setting", "key")):
        old = f"{table}_old"
        op.rename_table(table, old)
        cols = {
            "progression": [
                sa.Column("slot_id", sa.String(64), nullable=False),
                sa.Column("current_exercise_id", sa.String(64), nullable=False),
                sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
            ],
            "setting": [
                sa.Column("key", sa.String(64), nullable=False),
                sa.Column("value_json", sa.Text(), nullable=False),
            ],
        }[table]
        op.create_table(
            table,
            sa.Column(
                "profile_id",
                sa.Integer(),
                sa.ForeignKey("profile.id", ondelete="CASCADE"),
                nullable=False,
            ),
            *cols,
            sa.PrimaryKeyConstraint("profile_id", key_col),
        )
        names = ", ".join(c.name for c in cols)
        bind.execute(sa.text(f"INSERT INTO {table} (profile_id, {names}) SELECT 1, {names} FROM {old}"))  # noqa: S608
        op.drop_table(old)


def downgrade() -> None:
    raise NotImplementedError("Profiles can't be removed automatically; restore a backup.")
