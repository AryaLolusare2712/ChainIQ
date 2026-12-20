"""Create idempotent synthetic history for Phase 4 API demonstrations."""
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models import DemandObservation, Order, OrderItem, Product, Shipment, ShipmentEvent, Supplier

DAY = datetime.now(timezone.utc).date() - timedelta(days=1)


def seed():
    with Session(engine) as db, db.begin():
        supplier = db.scalar(select(Supplier).where(Supplier.code == "SYNTH-P4"))
        if supplier is None:
            supplier = Supplier(code="SYNTH-P4", name="Synthetic planning supplier", location="Demo")
            db.add(supplier)
        product = db.scalar(select(Product).where(Product.sku == "SYNTH-P4"))
        if product is None:
            product = Product(sku="SYNTH-P4", name="Synthetic planning product", category="Demo", price=10)
            db.add(product)
        db.flush()
        for offset in range(56):
            day = DAY - timedelta(days=offset)
            if db.scalar(select(DemandObservation.id).where(DemandObservation.product_id == product.id,
                                                            DemandObservation.day == day)) is None:
                db.add(DemandObservation(product_id=product.id, day=day, quantity=(offset % 5)))
            if offset % 4:
                continue
            number = f"SYNTH-P4-{day.isoformat()}"
            if db.scalar(select(Order.id).where(Order.number == number)):
                continue
            delivered = datetime.combine(day, time(12))
            dispatched = delivered - timedelta(days=4)
            order = Order(number=number, supplier_id=supplier.id, status="Delivered",
                          ordered_at=dispatched - timedelta(days=1))
            db.add(order)
            db.flush()
            db.add(OrderItem(order_id=order.id, product_id=product.id, quantity=1, unit_price=10))
            shipment = Shipment(tracking_number=number, order_id=order.id, origin="Demo origin",
                                destination="Demo destination", distance_km=120, transport_mode="Road",
                                status="Delivered", delivered_at=delivered,
                                expected_at=delivered + timedelta(days=-1 if offset % 12 == 0 else 1))
            db.add(shipment)
            db.flush()
            for status, stamp, location in [("Dispatched", dispatched, shipment.origin),
                                            ("Delivered", delivered, shipment.destination)]:
                db.add(ShipmentEvent(shipment_id=shipment.id, status=status, occurred_at=stamp, location=location))
        return supplier.id, product.id


if __name__ == "__main__":
    print("Synthetic supplier and product IDs:", *seed(), "as of", DAY)


