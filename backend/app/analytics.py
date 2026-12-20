from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from .auth import identity
from .dependencies import DB, Limit, Offset
from .schemas import ID

router = APIRouter(prefix="/api/analytics", tags=["Analytics"], dependencies=[Depends(identity)])

# Each order enters the cohort once, even when it contains multiple products.
COHORT = """
WITH cohort AS (
 SELECT o.id, o.supplier_id FROM orders o
 WHERE (:supplier IS NULL OR o.supplier_id = :supplier)
 AND (:product IS NULL OR EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=o.id AND i.product_id=:product))
 AND (:start IS NULL OR o.ordered_at >= :start)
 AND (:end IS NULL OR o.ordered_at < DATE_ADD(:end, INTERVAL 1 DAY))
 AND (:status IS NULL OR EXISTS (SELECT 1 FROM shipments s WHERE s.order_id=o.id AND s.status=:status))
), shipping AS (
 SELECT s.*, c.supplier_id FROM shipments s JOIN cohort c ON c.id=s.order_id
 WHERE (:status IS NULL OR s.status=:status)
), vendors AS (
 SELECT * FROM suppliers v WHERE (:supplier IS NULL OR v.id=:supplier)
 AND (:product IS NULL AND :start IS NULL AND :end IS NULL AND :status IS NULL
      OR EXISTS (SELECT 1 FROM cohort c WHERE c.supplier_id=v.id))
), catalog AS (
 SELECT * FROM products p WHERE (:product IS NULL OR p.id=:product)
 AND (:supplier IS NULL AND :start IS NULL AND :end IS NULL AND :status IS NULL
      OR EXISTS (SELECT 1 FROM cohort c JOIN order_items i ON c.id=i.order_id WHERE i.product_id=p.id))
), risks AS (
 SELECT p.*, ROW_NUMBER() OVER(PARTITION BY p.supplier_id ORDER BY
 JSON_UNQUOTE(JSON_EXTRACT(p.result,'$.as_of')) DESC,p.id DESC) AS rn
 FROM ml_predictions p JOIN vendors v ON v.id=p.supplier_id
), demand AS (
 SELECT f.*, ROW_NUMBER() OVER(PARTITION BY f.product_id,f.horizon_days ORDER BY f.as_of DESC,f.id DESC) AS rn
 FROM demand_forecasts f JOIN catalog p ON p.id=f.product_id
), balances AS (
 SELECT i.product_id,SUM(i.quantity) units FROM inventory i JOIN catalog p ON p.id=i.product_id GROUP BY i.product_id
)
"""


@router.get("/dashboard")
def dashboard(db: DB, supplier: ID | None = None, product: ID | None = None,
              start: date | None = None, end: date | None = None,
              status: Literal["Dispatched", "In transit", "Delivered"] | None = None):
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end")
    params = dict(supplier=supplier, product=product, start=start, end=end, status=status)

    def rows(query):
        return [dict(r) for r in db.execute(text(COHORT + query), params).mappings()]

    kpi = rows("""SELECT (SELECT COUNT(*) FROM vendors) suppliers, (SELECT COUNT(*) FROM catalog) products,
      (SELECT COUNT(*) FROM cohort) orders, COUNT(CASE WHEN delivered_at IS NULL THEN 1 END) active,
      COUNT(delivered_at) delivered, COUNT(CASE WHEN COALESCE(delivered_at,UTC_TIMESTAMP())>expected_at THEN 1 END) AS `delayed`,
      (SELECT COUNT(*) FROM risks WHERE rn=1 AND JSON_UNQUOTE(JSON_EXTRACT(result,'$.risk_level'))='High') high_risk,
      (SELECT COUNT(*) FROM demand d JOIN balances b USING(product_id) WHERE d.rn=1 AND d.horizon_days=30
       AND d.as_of=UTC_DATE()-INTERVAL 1 DAY AND d.predicted_quantity>b.units) shortages FROM shipping""")[0]
    return {
        "kpi": kpi,
        "statuses": rows("SELECT status name,COUNT(*) value FROM shipping GROUP BY status ORDER BY status"),
        "trend": rows("""SELECT DATE_FORMAT(o.ordered_at,'%Y-%m') name,COUNT(s.id) shipments,
            SUM(CASE WHEN COALESCE(s.delivered_at,UTC_TIMESTAMP())>s.expected_at THEN 1 ELSE 0 END) AS `delayed`
            FROM shipping s JOIN orders o ON o.id=s.order_id GROUP BY name ORDER BY name"""),
        "performance": rows("""SELECT v.code name,COUNT(s.delivered_at) delivered,
            SUM(CASE WHEN s.delivered_at<=s.expected_at THEN 1 ELSE 0 END) on_time
            FROM vendors v JOIN shipping s ON s.supplier_id=v.id GROUP BY v.id,v.code ORDER BY delivered DESC,v.id LIMIT 10"""),
        "risks": rows("""SELECT JSON_UNQUOTE(JSON_EXTRACT(result,'$.risk_level')) name,COUNT(*) value
            FROM risks WHERE rn=1 GROUP BY name ORDER BY name"""),
        "inventory": rows("SELECT p.sku name,b.units value FROM balances b JOIN catalog p ON p.id=b.product_id ORDER BY b.units,p.id LIMIT 10"),
        "forecasts": rows("""SELECT p.sku name,d.predicted_quantity value,d.horizon_days,d.as_of FROM demand d
            JOIN catalog p ON p.id=d.product_id WHERE d.rn=1 AND d.horizon_days=30 ORDER BY d.as_of DESC,p.id"""),
        "latest": rows("""SELECT s.id,s.tracking_number,v.name supplier,s.destination,s.status,s.expected_at FROM shipping s
            JOIN vendors v ON v.id=s.supplier_id ORDER BY s.id DESC LIMIT 8""")
    }


@router.get("/shipments")
def shipment_report(db: DB, supplier: ID | None = None, product: ID | None = None,
                    start: date | None = None, end: date | None = None,
                    status: Literal["Dispatched", "In transit", "Delivered"] | None = None,
                    limit: Limit = 200, offset: Offset = 0):
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end")
    params = dict(supplier=supplier, product=product, start=start, end=end,
                  status=status, limit=limit, offset=offset)
    query = COHORT + """SELECT s.id,s.tracking_number,v.name supplier,s.destination,s.status,s.expected_at
        FROM shipping s JOIN vendors v ON v.id=s.supplier_id ORDER BY s.id DESC LIMIT :limit OFFSET :offset"""
    return [dict(row) for row in db.execute(text(query), params).mappings()]


