from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select

from .auth import allow, identity
from .dependencies import DB, Limit, Offset, now, page, record, save
from .models import Inventory, InventoryMovement, Product, Warehouse
from .schemas import Code, ID, Name, Schema

router = APIRouter(prefix="/api", tags=["Inventory"], dependencies=[Depends(identity)])
manage = allow("Admin", "Supply Chain Manager")


class WarehouseInput(Schema):
    code: Code
    name: Name
    location: Name


class WarehouseView(WarehouseInput):
    id: ID


class MovementInput(Schema):
    product_id: ID
    warehouse_id: ID
    quantity_delta: int = Field(strict=True, ge=-2147483647, le=2147483647)
    reason: Name
    request_id: UUID


class MovementView(Schema):
    id: ID
    product_id: ID
    warehouse_id: ID
    quantity_delta: int
    reason: str
    occurred_at: datetime
    request_id: UUID | None


@router.get("/warehouses", response_model=list[WarehouseView])
def warehouses(db: DB, limit: Limit = 50, offset: Offset = 0):
    return page(db, Warehouse, limit, offset)


@router.post("/warehouses", response_model=WarehouseView, status_code=201, dependencies=[manage])
def create_warehouse(data: WarehouseInput, db: DB):
    row = Warehouse(**data.model_dump())
    db.add(row)
    save(db)
    return row


def view(movement, balance):
    return MovementView(id=movement.id, product_id=balance.product_id, warehouse_id=balance.warehouse_id,
                        quantity_delta=movement.quantity_delta, reason=movement.reason,
                        occurred_at=movement.occurred_at, request_id=movement.external_key)


@router.get("/inventory/movements", response_model=list[MovementView])
def movements(db: DB, product_id: ID, limit: Limit = 50, offset: Offset = 0):
    record(db, Product, product_id)
    rows = db.execute(select(InventoryMovement, Inventory).join(Inventory)
                      .where(Inventory.product_id == product_id).order_by(InventoryMovement.id.desc())
                      .offset(offset).limit(limit))
    return [view(movement, balance) for movement, balance in rows]


@router.post("/inventory/movements", response_model=MovementView, status_code=201, dependencies=[manage])
def adjust(data: MovementInput, db: DB):
    if data.quantity_delta == 0:
        raise HTTPException(422, "Quantity change must not be zero")
    record(db, Product, data.product_id, lock=True)
    record(db, Warehouse, data.warehouse_id)
    existing = db.scalar(select(InventoryMovement).where(InventoryMovement.external_key == str(data.request_id)))
    if existing:
        balance = record(db, Inventory, existing.inventory_id)
        if (balance.product_id, balance.warehouse_id, existing.quantity_delta, existing.reason) != (
                data.product_id, data.warehouse_id, data.quantity_delta, data.reason):
            raise HTTPException(409, "Request ID already used for a different adjustment")
        return view(existing, balance)
    balance = db.scalar(select(Inventory).where(Inventory.product_id == data.product_id,
                        Inventory.warehouse_id == data.warehouse_id).with_for_update())
    if balance is None:
        balance = Inventory(product_id=data.product_id, warehouse_id=data.warehouse_id, quantity=0)
        db.add(balance)
        db.flush()
    quantity = balance.quantity + data.quantity_delta
    if not 0 <= quantity <= 2147483647:
        raise HTTPException(409, "Adjustment would produce an invalid balance")
    balance.quantity = quantity
    movement = InventoryMovement(inventory_id=balance.id, quantity_delta=data.quantity_delta,
                                 reason=data.reason, occurred_at=now(), external_key=str(data.request_id))
    db.add(movement)
    save(db)
    return view(movement, balance)
