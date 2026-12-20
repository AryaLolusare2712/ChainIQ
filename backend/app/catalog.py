from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import case, func, literal_column, select
from sqlalchemy.dialects.mysql import insert

from .auth import identity, procurement
from .dependencies import DB, Limit, Offset, page, record, save
from .models import Inventory, Order, Product, Shipment, Supplier, SupplierMetric, SupplierQuality
from .schemas import ID, OrderSummary, ProductInput, ProductView, SupplierInput, SupplierView, Schema

router = APIRouter(prefix="/api", tags=["Catalog"], dependencies=[Depends(identity)])


@router.get("/suppliers", response_model=list[SupplierView])
def list_suppliers(db: DB, limit: Limit = 50, offset: Offset = 0):
    return page(db, Supplier, limit, offset)


@router.get("/suppliers/{key}", response_model=SupplierView)
def get_supplier(key: ID, db: DB):
    return record(db, Supplier, key)


@router.post("/suppliers", response_model=SupplierView, status_code=201, dependencies=[procurement])
def create_supplier(data: SupplierInput, db: DB):
    row = Supplier(**data.model_dump())
    db.add(row)
    save(db)
    return row


@router.put("/suppliers/{key}", response_model=SupplierView, dependencies=[procurement])
def update_supplier(key: ID, data: SupplierInput, db: DB):
    row = record(db, Supplier, key, lock=True)
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    save(db)
    return row


@router.delete("/suppliers/{key}", status_code=204, dependencies=[procurement])
def remove_supplier(key: ID, db: DB):
    row = record(db, Supplier, key, lock=True)
    row.active = False
    save(db)


@router.get("/products", response_model=list[ProductView])
def list_products(db: DB, limit: Limit = 50, offset: Offset = 0):
    return page(db, Product, limit, offset)


@router.get("/products/{key}", response_model=ProductView)
def get_product(key: ID, db: DB):
    return record(db, Product, key)


@router.post("/products", response_model=ProductView, status_code=201, dependencies=[procurement])
def create_product(data: ProductInput, db: DB):
    row = Product(**data.model_dump())
    db.add(row)
    save(db)
    return row


@router.put("/products/{key}", response_model=ProductView, dependencies=[procurement])
def update_product(key: ID, data: ProductInput, db: DB):
    row = record(db, Product, key, lock=True)
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    save(db)
    return row


@router.delete("/products/{key}", status_code=204, dependencies=[procurement])
def remove_product(key: ID, db: DB):
    row = record(db, Product, key, lock=True)
    db.delete(row)
    save(db)


@router.get("/suppliers/{key}/orders", response_model=list[OrderSummary])
def supplier_orders(key: ID, db: DB, limit: Limit = 50, offset: Offset = 0):
    record(db, Supplier, key)
    return page(db, Order, limit, offset, Order.supplier_id == key)


@router.get("/suppliers/{key}/performance")
def performance(key: ID, db: DB):
    record(db, Supplier, key)
    count = db.scalar(select(func.count(Order.id)).where(Order.supplier_id == key))
    delivered, on_time, average_delay = db.execute(
        select(func.count(Shipment.id),
               func.sum(case((Shipment.delivered_at <= Shipment.expected_at, 1), else_=0)),
               func.avg(func.greatest(func.timestampdiff(literal_column("SECOND"),
                        Shipment.expected_at, Shipment.delivered_at), 0) / 86400))
        .join(Order, Shipment.order_id == Order.id)
        .where(Order.supplier_id == key, Shipment.delivered_at.is_not(None))).one()
    inspected, defective = db.execute(select(func.sum(SupplierQuality.inspected), func.sum(SupplierQuality.defective))
                                      .where(SupplierQuality.supplier_id == key)).one()
    legacy = db.scalar(select(SupplierMetric).where(SupplierMetric.supplier_id == key)
                       .order_by(SupplierMetric.as_of.desc()).limit(1))
    return {"total_orders": count, "completed_deliveries": delivered,
            "on_time_rate": float(on_time / delivered) if delivered else float(legacy.on_time_rate) if legacy else None,
            "average_delay_days": float(average_delay) if average_delay is not None else float(legacy.average_delay_days) if legacy else None,
            "inspected_units": int(inspected or 0),
            "defect_rate": float(defective / inspected) if inspected else float(legacy.defect_rate) if legacy else None,
            "quality_source": "inspection counts" if inspected else "legacy metric" if legacy else None}


class QualityInput(Schema):
    day: date
    inspected: int = Field(strict=True, gt=0, le=2147483647)
    defective: int = Field(strict=True, ge=0, le=2147483647)

    @model_validator(mode="after")
    def counts(self):
        if self.defective > self.inspected:
            raise ValueError("Defective count cannot exceed inspected count")
        return self


@router.put("/suppliers/{key}/quality", dependencies=[procurement])
def record_quality(key: ID, data: QualityInput, db: DB):
    from .dependencies import now
    record(db, Supplier, key, lock=True)
    if data.day > now().date():
        raise HTTPException(422, "Inspection date cannot be in the future")
    stmt = insert(SupplierQuality).values(supplier_id=key, **data.model_dump())
    db.execute(stmt.on_duplicate_key_update(inspected=stmt.inserted.inspected, defective=stmt.inserted.defective))
    save(db)
    return {"saved": True}


@router.get("/products/{key}/inventory")
def inventory(key: ID, db: DB):
    record(db, Product, key)
    quantity = db.scalar(select(func.sum(Inventory.quantity)).where(Inventory.product_id == key))
    return {"product_id": key, "quantity": int(quantity) if quantity is not None else None}

