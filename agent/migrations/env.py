"""Use an isolated migration ledger alongside existing host tables."""

from alembic import context

context.configure(
    connection=context.config.attributes["connection"], version_table="aido_py_version"
)
with context.begin_transaction():
    context.run_migrations()
