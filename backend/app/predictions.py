import hashlib
from datetime import datetime
from functools import lru_cache

import joblib
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from .auth import identity
from .config import ROOT
from .dependencies import DB, Limit, Offset, record, save
from .models import ModelVersion, Order, Prediction, Shipment, ShipmentEvent
from .schemas import ID, Schema
from .shipment_features import FEATURES, dispatch_features

router = APIRouter(prefix="/api/predictions", tags=["Predictions"], dependencies=[Depends(identity)])


class DelayRequest(Schema):
    shipment_id: ID


class Outcome(Schema):
    delay_probability: float
    predicted_status: str
    risk_level: str
    threshold: float
    model_version: str


class DelayPrediction(Schema):
    id: ID
    shipment_id: ID
    model_version_id: ID
    features: dict[str, float]
    result: Outcome
    created_at: datetime


@lru_cache(maxsize=4)
def load_model(version, checksum, prefix="delay"):
    # Only deployment-controlled filenames and verified artifacts are loadable.
    if version != prefix + "-" + checksum[:16] or len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
        raise HTTPException(503, "Invalid model registration")
    path = ROOT / "ml/saved_models" / (version + ".joblib")
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise HTTPException(503, "Registered model artifact unavailable")
    return joblib.load(path)


@router.post("/shipment-delay", response_model=DelayPrediction, status_code=201)
def predict(data: DelayRequest, db: DB):
    shipment = record(db, Shipment, data.shipment_id, lock=True)
    if shipment.delivered_at is not None:
        raise HTTPException(409, "Delivery outcome already known")
    dispatch = db.scalar(select(ShipmentEvent.occurred_at).where(
        ShipmentEvent.shipment_id == shipment.id, ShipmentEvent.status == "Dispatched"
    ).order_by(ShipmentEvent.id).limit(1))
    order = record(db, Order, shipment.order_id)
    if dispatch is None or dispatch < order.ordered_at or shipment.expected_at <= dispatch:
        raise HTTPException(409, "Shipment lacks a valid dispatch window")
    version = db.scalar(select(ModelVersion).where(ModelVersion.task == "shipment-delay")
                        .order_by(ModelVersion.id.desc()).limit(1))
    if version is None:
        raise HTTPException(503, "Shipment delay model has not been registered")
    features = dispatch_features(order.ordered_at, dispatch, shipment.expected_at)
    model = load_model(version.version, version.metrics["sha256"])
    probability = float(model.predict_proba(pd.DataFrame([features], columns=FEATURES))[0, 1])
    threshold = version.metrics["threshold"]
    # The operating threshold marks high risk; half the threshold marks medium risk.
    risk = "High" if probability >= threshold else "Medium" if probability >= threshold / 2 else "Low"
    outcome = Outcome(delay_probability=probability, risk_level=risk, threshold=threshold,
                      predicted_status="Delayed" if probability >= threshold else "On time",
                      model_version=version.version)
    row = Prediction(model_version_id=version.id, shipment_id=shipment.id,
                     features=features, result=outcome.model_dump())
    db.add(row)
    save(db)
    db.refresh(row)
    return row


@router.get("/history", response_model=list[DelayPrediction])
def history(db: DB, shipment_id: ID | None = None, limit: Limit = 50, offset: Offset = 0):
    query = select(Prediction).join(ModelVersion).where(ModelVersion.task == "shipment-delay")
    if shipment_id is not None:
        query = query.where(Prediction.shipment_id == shipment_id)
    return db.scalars(query.order_by(Prediction.id.desc()).limit(limit).offset(offset)).all()


