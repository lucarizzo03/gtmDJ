from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pathlib import Path

from app.config import get_settings

BACKEND = Path(__file__).resolve().parents[1]


def _config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    return cfg


def test_migrations_apply_and_match_models(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'm.db'}")
    get_settings.cache_clear()
    try:
        cfg = _config()
        command.upgrade(cfg, "head")
        command.check(cfg)  # raises if models have changes with no migration
    finally:
        get_settings.cache_clear()


def test_single_migration_head():
    assert len(ScriptDirectory.from_config(_config()).get_heads()) == 1
