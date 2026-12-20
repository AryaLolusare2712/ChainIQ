import argparse
import hashlib
import json
from pathlib import Path

from sqlalchemy.dialects.mysql import insert
from app.config import ROOT
from app.database import engine
from app.models import ModelVersion


def register(report):
    metrics = json.loads(report.read_text())
    version = metrics["version"]
    artifact = ROOT / "ml/saved_models" / (version + ".joblib")
    if hashlib.sha256(artifact.read_bytes()).hexdigest() != metrics["sha256"]:
        raise ValueError("Model checksum mismatch")
    stmt = insert(ModelVersion).values(task=metrics.get("task", "shipment-delay"), version=version,
                                       artifact_uri=artifact.relative_to(ROOT).as_posix(), metrics=metrics)
    with engine.begin() as connection:
        connection.execute(stmt.on_duplicate_key_update(version=stmt.inserted.version))
    print("Registered", version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    register(parser.parse_args().report)

