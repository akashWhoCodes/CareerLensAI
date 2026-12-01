# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Alembic environment using synchronous SQLAlchemy connections."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, create_engine, make_url, pool

from app.models import Base
from app.settings import Settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = Settings()
database_url = make_url(
    settings.migration_database_url.get_secret_value()
    if settings.migration_database_url is not None
    and settings.migration_database_url.get_secret_value()
    else settings.database_url.get_secret_value()
)
if database_url.drivername == "sqlite+aiosqlite":
    database_url = database_url.set(drivername="sqlite")
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Render migration SQL without opening a database connection."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Apply migrations through the synchronous connection bridge.

    Args:
        connection: Synchronous SQLAlchemy connection owned by the migration engine.
    """
    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Apply migrations through a short-lived synchronous SQLAlchemy engine."""
    connectable = create_engine(
        database_url, poolclass=pool.NullPool, hide_parameters=True
    )
    try:
        with connectable.connect() as connection:
            do_run_migrations(connection)
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
