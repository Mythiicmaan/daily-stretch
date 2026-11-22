"""Alembic environment. The app passes an open connection in ``config.attributes``."""

from __future__ import annotations

from alembic import context

from stretch.models import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is None:
        raise RuntimeError("Run migrations through stretch.db.migrate(engine).")
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
