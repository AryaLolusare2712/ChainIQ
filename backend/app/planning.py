from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select

from .auth import identity, allow
from .dependencies import DB, Limit, Offset, now, record, save
from .models import DemandObservation, Forecast, ModelVersion, Order, Prediction, Product, Shipment, Supplier
from .planning_features import LEVELS, demand_features, risk_features
from .predictions import load_model
from .schemas import ID, Schema

router = APIRouter(prefix="/api/predictions", tags=["Predictions"], dependencies=[Depends(identity)])


class AsOf(Schema):
    as_of: date = Field(default_factory=lambda: now().date() - timedelta(days=1))


class RiskRequest(AsOf):
    supplier_id: ID


class DemandRequest(AsOf):
    product_id: ID
    horizon_days: Literal[7, 30, 90] | None = None


class DemandDay(Schema):
    day: date
    quantity: int = Field(strict=True, ge=0, le=2147483647)


class DemandImport(Schema):
    product_id: ID
    observations: list[DemandDay] = Field(min_length=1, max_length=3660)


@router.put("/demand/observations", dependencies=[allow("Admin", "Supply Chain Manager")])
def import_demand(data: DemandImport, db: DB):
    from sqlalchemy.dialects.mysql import insert

    record(db, Product, data.product_id, lock=True)
    days = [item.day for item in data.observations]
    if len(days) != len(set(days)) or any(day >= now().date() for day in days):
        raise HTTPException(422, "Days must be unique completed UTC dates")
    stmt = insert(DemandObservation).values([
        {"product_id": data.product_id, "day": item.day, "quantity": item.quantity}
        for item in data.observations
    ])
    db.execute(stmt.on_duplicate_key_update(quantity=stmt.inserted.quantity))
    save(db)
    return {"saved": len(days)}


class RiskResult(Schema):
    id: ID
    supplier_id: ID
    model_version_id: ID
    features: dict[str, float]
    result: dict


class ForecastResult(Schema):
    id: ID
    product_id: ID
    as_of: date
    model_version_id: ID
    horizon_days: int
    predicted_quantity: Decimal
    created_at: datetime
    input_snapshot: list[int] | None = None
    data_basis: str = "Current recorded history through as_of, including subsequent corrections"


def window(day):
    if day >= now().date() or day < date(2018, 4, 1):
        raise HTTPException(422, "Use a completed day on or after 2018-04-01")
    return day - timedelta(days=55), day + timedelta(days=1)


def registered(db, task, day):
    row = db.scalar(select(ModelVersion).where(ModelVersion.task == task).order_by(ModelVersion.id.desc()).limit(1))
    if row is None:
        raise HTTPException(503, f"No registered {task} model")
    if day < date.fromisoformat(row.metrics["eligible_from"]):
        raise HTTPException(422, "Requested date precedes model eligibility")
    return row, load_model(row.version, row.metrics["sha256"], task)


@router.post("/supplier-risk", status_code=201, response_model=RiskResult)
def supplier_risk(data: RiskRequest, db: DB):
    start, stop = window(data.as_of)
    if data.as_of != now().date() - timedelta(days=1):
        raise HTTPException(422, "Historical supplier-risk replay is unavailable without historical snapshots")
    record(db, Supplier, data.supplier_id)
    events = db.execute(select(Shipment.delivered_at, Shipment.expected_at).join(Order)
                        .where(Order.supplier_id == data.supplier_id,
                               Shipment.delivered_at >= start, Shipment.delivered_at < stop))
    counts, late, delay = np.zeros((3, 56))
    for delivered, promised in events:
        i = (delivered.date() - start).days
        counts[i] += 1
        late[i] += delivered > promised
        delay[i] += max(0, (delivered - promised).total_seconds() / 86400)
    features = risk_features(counts, late, delay)
    if features is None:
        raise HTTPException(409, "Need at least five completed deliveries in each preceding 28-day period")
    version, model = registered(db, "supplier-risk", data.as_of)
    probabilities = model.predict_proba(pd.DataFrame([features]))[0]
    result = dict(as_of=str(data.as_of), horizon_days=28, risk_level=LEVELS[int(model.classes_[probabilities.argmax()])],
                  data_basis="Current recorded history through as_of, including subsequent corrections",
                  model_version=version.version,
                  evaluation={"test_macro_f1": version.metrics.get("test", {}).get("macro_f1"),
                              "test_high_risk_recall": version.metrics.get("test", {}).get("classes", {}).get("High", {}).get("recall"),
                              "scope": "Historical Olist deliveries; validate against your own operations."},
                  probabilities={LEVELS[int(k)]: float(p) for k, p in zip(model.classes_, probabilities)},
                  global_feature_importance=version.metrics["validation_permutation_importance"])
    row = Prediction(supplier_id=data.supplier_id, model_version_id=version.id, features=features, result=result)
    db.add(row)
    save(db)
    db.refresh(row)
    return row


@router.post("/demand", status_code=201, response_model=list[ForecastResult])
def demand(data: DemandRequest, db: DB):
    start, stop = window(data.as_of)
    if data.as_of != now().date() - timedelta(days=1):
        raise HTTPException(422, "Historical demand replay is unavailable without historical snapshots")
    record(db, Product, data.product_id)
    units = db.scalars(select(DemandObservation.quantity).where(DemandObservation.product_id == data.product_id,
                       DemandObservation.day >= start, DemandObservation.day < stop).order_by(DemandObservation.day)).all()
    if len(units) != 56:
        raise HTTPException(409, "Need 56 consecutive recorded demand days including explicit zeroes")
    frame = pd.DataFrame([demand_features(np.asarray(units))])
    results = []
    for horizon in ([data.horizon_days] if data.horizon_days else [7, 30, 90]):
        version, model = registered(db, f"demand-{horizon}", data.as_of)
        quantity = max(0.0, float(model.predict(frame)[0]))
        if quantity >= 10**10:
            raise HTTPException(422, "Forecast exceeds supported quantity")
        results.append(Forecast(product_id=data.product_id, model_version_id=version.id, as_of=data.as_of,
                                horizon_days=horizon, predicted_quantity=round(quantity, 4), input_snapshot=units))
    db.add_all(results)
    save(db)
    for row in results:
        db.refresh(row)
    return results


@router.get("/supplier-risk/history", response_model=list[RiskResult])
def risk_history(db: DB, limit: Limit = 50, offset: Offset = 0):
    return db.scalars(select(Prediction).join(ModelVersion).where(ModelVersion.task == "supplier-risk")
                      .order_by(Prediction.id.desc()).offset(offset).limit(limit)).all()


@router.get("/demand/history", response_model=list[ForecastResult])
def forecast_history(db: DB, limit: Limit = 50, offset: Offset = 0):
    return db.scalars(select(Forecast).order_by(Forecast.id.desc()).offset(offset).limit(limit)).all()


