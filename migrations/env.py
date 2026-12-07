import logging
import logging.config
import os

from alembic import context
from flask import current_app

config = context.config

if config.config_file_name is not None:
    logging.config.fileConfig(config.config_file_name)

db = current_app.extensions["migrate"].db
target_metadata = db.metadata


def get_engine():
    try:
        return db.engine
    except (AttributeError, TypeError):
        return db.get_engine()


def get_engine_url():
    return str(get_engine().url).replace("%", "%%")


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url") or get_engine_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        compare_server_default=True,
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = get_engine()
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


with current_app.app_context():
    if context.is_offline_mode():
        run_migrations_offline()
    else:
        run_migrations_online()
