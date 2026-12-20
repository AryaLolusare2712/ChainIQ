from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import identity, logistics, procurement
from .dependencies import DB, Limit, Offset, now, page, record, save
from .models import Order, OrderItem, Product, Shipment, ShipmentEvent, Supplier
from .schemas import (EventView, ID, OrderInput, OrderSummary, OrderUpdate, OrderView,
                      PricedLine, ShipmentInput, ShipmentUpdate, ShipmentView)

router = APIRouter(prefix="/api", tags=["Operations"], dependencies=[Depends(identity)])


def order_detail(db, order):
    lines = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)
                       .order_by(OrderItem.id))
    return OrderView(**OrderSummary.model_validate(order).model_dump(),
                     items=[PricedLine.model_validate(line) for line in lines])


@router.get("/orders", response_model=list[OrderSummary])
def orders(db: DB, limit: Limit = 50, offset: Offset = 0):
    return page(db, Order, limit, offset)


@router.get("/orders/{key}", response_model=OrderView)
def get_order(key: ID, db: DB):
    return order_detail(db, record(db, Order, key))


@router.post("/orders", status_code=201, response_model=OrderView, dependencies=[procurement])
def create_order(data: OrderInput, db: DB):
    if not record(db, Supplier, data.supplier_id, lock=True).active:
        raise HTTPException(409, "Supplier is inactive")
    order = Order(number=data.number, supplier_id=data.supplier_id, status="Pending", ordered_at=now())
    db.add(order)
    try:
        db.flush()
        for line in sorted(data.items, key=lambda item: item.product_id):
            product = record(db, Product, line.product_id, lock=True)
            db.add(OrderItem(order_id=order.id, unit_price=product.price, **line.model_dump()))
        save(db)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Conflicting purchase order") from exc
    return order_detail(db, order)


@router.put("/orders/{key}", response_model=OrderView, dependencies=[procurement])
def update_order(key: ID, data: OrderUpdate, db: DB):
    order = record(db, Order, key, lock=True)
    allowed = {"Pending": {"Confirmed", "Cancelled"}, "Confirmed": {"Processing", "Cancelled"},
               "Processing": {"Cancelled"}}
    if data.status not in allowed.get(order.status, set()):
        raise HTTPException(409, "Invalid order transition")
    order.status = data.status
    save(db)
    return order_detail(db, order)


@router.get("/shipments", response_model=list[ShipmentView])
def shipments(db: DB, limit: Limit = 50, offset: Offset = 0):
    return page(db, Shipment, limit, offset)


@router.get("/shipments/{key}", response_model=ShipmentView)
def get_shipment(key: ID, db: DB):
    return record(db, Shipment, key)


@router.post("/shipments", response_model=ShipmentView, status_code=201, dependencies=[logistics])
def dispatch(data: ShipmentInput, db: DB):
    order = record(db, Order, data.order_id, lock=True)
    if order.status not in {"Confirmed", "Processing"}:
        raise HTTPException(409, "Order must be confirmed before dispatch")
    expected = data.expected_at
    if expected.tzinfo:
        expected = expected.astimezone(timezone.utc).replace(tzinfo=None)
    dispatched = now()
    if expected <= dispatched:
        raise HTTPException(422, "Expected delivery must follow dispatch")
    shipment = Shipment(**data.model_dump(exclude={"expected_at"}), expected_at=expected,
                        status="Dispatched")
    db.add(shipment)
    order.status = "Shipped"
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Tracking number already exists") from exc
    db.add(ShipmentEvent(shipment_id=shipment.id, occurred_at=dispatched,
                         status=shipment.status, location=data.origin))
    save(db)
    return shipment


@router.put("/shipments/{key}", response_model=ShipmentView, dependencies=[logistics])
def track(key: ID, data: ShipmentUpdate, db: DB):
    shipment = record(db, Shipment, key, lock=True)
    if shipment.status == "Delivered" or (data.status == "In transit" and shipment.status != "Dispatched"):
        raise HTTPException(409, "Invalid shipment transition")
    timestamp = now()
    shipment.status = data.status
    if data.status == "Delivered":
        shipment.delivered_at = timestamp
        record(db, Order, shipment.order_id, lock=True).status = "Delivered"
    db.add(ShipmentEvent(shipment_id=key, occurred_at=timestamp, status=data.status,
                         location=data.location))
    save(db)
    return shipment


@router.get("/shipments/{key}/events", response_model=list[EventView])
def events(key: ID, db: DB, limit: Limit = 50, offset: Offset = 0):
    record(db, Shipment, key)
    return page(db, ShipmentEvent, limit, offset, ShipmentEvent.shipment_id == key)
