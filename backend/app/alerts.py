import asyncio
import logging
from contextlib import asynccontextmanager
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from .database import engine
from fastapi import APIRouter, Depends
from sqlalchemy import select, text

from .auth import allow, identity
from .dependencies import DB, Limit, Offset, now, record, save
from .models import Alert
from .schemas import ID

router = APIRouter(prefix="/api/alerts", tags=["Alerts"], dependencies=[Depends(identity)])
manage = allow("Admin", "Supply Chain Manager", "Procurement Manager")

# Stable source keys preserve resolutions when rules are evaluated again.
RULES = [
    """SELECT CONCAT('overdue-',id),'Overdue delivery','High',CONCAT(tracking_number,' is past its expected delivery time.'),
       id,NULL,NULL FROM shipments WHERE delivered_at IS NULL AND expected_at<UTC_TIMESTAMP()""",
    """SELECT CONCAT('delay-',p.id),'Predicted delay','High',CONCAT(s.tracking_number,' has a high dispatch-time delay score.'),
       s.id,NULL,NULL FROM ml_predictions p JOIN shipments s ON s.id=p.shipment_id
       WHERE s.delivered_at IS NULL AND JSON_UNQUOTE(JSON_EXTRACT(p.result,'$.risk_level'))='High'
       AND p.id=(SELECT MAX(q.id) FROM ml_predictions q WHERE q.shipment_id=p.shipment_id)""",
    """SELECT CONCAT('supplier-',p.id),'Supplier performance','High',CONCAT(v.code,' has elevated predicted risk or a rising late rate.'),
       NULL,v.id,NULL FROM ml_predictions p JOIN suppliers v ON v.id=p.supplier_id
       WHERE (JSON_UNQUOTE(JSON_EXTRACT(p.result,'$.risk_level'))='High'
       OR CAST(JSON_EXTRACT(p.features,'$.late_rate_28d') AS DECIMAL(8,4)) >
          CAST(JSON_EXTRACT(p.features,'$.previous_late_rate') AS DECIMAL(8,4))+0.10)
       AND p.id=(SELECT q.id FROM ml_predictions q WHERE q.supplier_id=v.id
       ORDER BY JSON_UNQUOTE(JSON_EXTRACT(q.result,'$.as_of')) DESC,q.id DESC LIMIT 1)""",
    """SELECT CONCAT('shortage-',f.id),'Inventory shortage','High',CONCAT(p.sku,' forecast demand exceeds recorded stock.'),
       NULL,NULL,p.id FROM demand_forecasts f JOIN products p ON p.id=f.product_id
       JOIN (SELECT product_id,SUM(quantity) units FROM inventory GROUP BY product_id) b ON b.product_id=p.id
       WHERE f.horizon_days=30 AND f.as_of=UTC_DATE()-INTERVAL 1 DAY AND f.predicted_quantity>b.units
       AND f.id=(SELECT MAX(q.id) FROM demand_forecasts q WHERE q.product_id=p.id AND q.as_of=f.as_of AND q.horizon_days=30)""",
    """SELECT CONCAT('volume-',id),'Unusual order volume','Medium',CONCAT(number,' exceeds twice the average of the preceding ten orders.'),
       NULL,supplier_id,NULL FROM (SELECT o.id,o.number,o.supplier_id,SUM(i.quantity) units,
       AVG(SUM(i.quantity)) OVER w prior_mean,COUNT(*) OVER w prior_count FROM orders o JOIN order_items i ON i.order_id=o.id
       GROUP BY o.id,o.number,o.supplier_id,o.ordered_at WINDOW w AS
       (PARTITION BY o.supplier_id ORDER BY o.ordered_at,o.id ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING)) x
       WHERE prior_count=10 AND units>2*prior_mean"""
]


def scan(db):
    import time
    db.execute(text("DELETE FROM auth_throttles WHERE window_id < :cutoff"), {"cutoff": int(time.time()) // 60 - 2})
    for rule in RULES:
        db.execute(text("INSERT INTO alerts (source_key,category,severity,description,shipment_id,supplier_id,product_id) "
                        + rule + " ON DUPLICATE KEY UPDATE source_key=alerts.source_key"))
    save(db)
    return {"refreshed": True}


@router.get("")
def alerts(db: DB, limit: Limit = 50, offset: Offset = 0):
    rows = db.scalars(select(Alert).order_by(Alert.id.desc()).limit(limit).offset(offset))
    return [{k: getattr(r,k) for k in ("id","category","severity","description","supplier_id","shipment_id",
                                       "product_id","created_at","resolved_at")} for r in rows]


@router.put("/{key}/resolve", dependencies=[manage])
def resolve(key: ID, db: DB):
    alert = record(db, Alert, key, lock=True)
    alert.resolved_at = alert.resolved_at or now()
    save(db)
    return {"id": key, "resolved_at": alert.resolved_at}



@router.post("/refresh", dependencies=[manage])
def refresh(db: DB):
    return scan(db)


def scan_once():
    with Session(engine) as db:
        scan(db)


@asynccontextmanager
async def lifespan(app):
    stop = asyncio.Event()

    async def monitor():
        while not stop.is_set():
            try:
                await asyncio.to_thread(scan_once)
            except SQLAlchemyError:
                logging.getLogger(__name__).exception("Scheduled alert scan failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=300)
            except TimeoutError:
                pass

    task = asyncio.create_task(monitor())
    try:
        yield
    finally:
        stop.set()
        await task
