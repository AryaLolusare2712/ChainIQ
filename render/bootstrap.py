from pathlib import Path
import sys

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select

from app.database import engine
from app.models import ModelVersion

config = Config("alembic.ini")
head = ScriptDirectory.from_config(config).get_current_head()
with engine.connect() as connection:
    current = MigrationContext.configure(connection).get_current_revision() if inspect(connection).has_table("alembic_version") else None
if current != head:
    command.upgrade(config, "head")

sys.path.insert(0, "/app/ml")
from register_delay import register

directory = Path("/app/ml/saved_models")
reports = [directory / "delay-1101d1c5e453a98d.json", *directory.glob("demand-*.json"),
           directory / "supplier-risk-2d831e226b0d7907.json"]
with engine.connect() as connection:
    registered = set(connection.execute(select(ModelVersion.version)).scalars())
for report in reports:
    if report.stem not in registered:
        register(report)
