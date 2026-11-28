"""The Alembic migrations must build exactly the tables in app/db/models.py."""

import argparse
from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]


def alembic_config(db_path: Path) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.cmd_opts = argparse.Namespace(x=[f"db_url=sqlite:///{db_path.as_posix()}"])
    config.attributes["configure_logger"] = False  # don't let alembic.ini reset pytest logging
    return config


def test_migrations_upgrade_match_models_and_downgrade(tmp_path: Path) -> None:
    config = alembic_config(tmp_path / "migrate.db")
    command.upgrade(config, "head")
    command.check(config)  # raises if the models have changes with no migration
    command.downgrade(config, "base")
