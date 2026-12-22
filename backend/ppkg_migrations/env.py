"""Alembic environment for the `ppkg` schema only.

The target database must be named explicitly: there is no fallback to DATABASE_URL, so
running this cannot touch whatever database the application happens to point at.
"""

import os

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.ppkg.models import Base

url = os.environ.get("PPKG_MIGRATION_DATABASE_URL")
if not url:
    raise RuntimeError("Set PPKG_MIGRATION_DATABASE_URL")


def include_name(name, type_, parent_names):
    return name == "ppkg" if type_ == "schema" else True


with create_engine(url, poolclass=pool.NullPool).connect() as connection:
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS ppkg"))
    connection.commit()
    context.configure(connection=connection, target_metadata=Base.metadata, include_schemas=True,
                      include_name=include_name, version_table_schema="ppkg")
    with context.begin_transaction():
        context.run_migrations()
