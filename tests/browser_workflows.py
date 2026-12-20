"""Run against the local seeded development stack with PYTHONPATH=backend."""
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import passwords
from app.database import engine
from app.models import (Alert, DemandObservation, Forecast, Inventory, InventoryMovement, LoginSession, Order,
                        OrderItem, Prediction, Product, Shipment, ShipmentEvent, Supplier, SupplierQuality, User, Warehouse)


def verify():
    tag = "UI-" + uuid4().hex[:12]
    email, secret = tag.lower() + "@example.org", token_urlsafe(24)
    with Session(engine) as db:
        user = User(email=email, password_hash=passwords.hash(secret), role="Admin")
        db.add_all([user, Alert(category="Workflow check", severity="Medium", description=tag+" verification alert.",
                                source_key=tag)])
        db.commit()
        uid = user.id
        # End the setup read snapshot before the browser commits its operations.
        db.rollback()
        try:
            subprocess.run(["node", "tests/workflows.mjs"], check=True, cwd=Path(__file__).resolve().parents[1]/"frontend",
                           env={**os.environ, "SM_TEST_EMAIL":email, "SM_TEST_PASSWORD":secret, "SM_TEST_TAG":tag})
            assert db.scalar(select(Order.status).where(Order.number == tag)) == "Delivered"
            assert db.scalar(select(Alert.resolved_at).where(Alert.source_key == tag))
            assert db.scalar(select(Prediction.id).join(Shipment).where(Shipment.tracking_number == tag))
            print("Independent MySQL session verified delivery, prediction and alert resolution.")
        finally:
            db.rollback()
            ship = db.scalar(select(Shipment.id).where(Shipment.tracking_number == tag))
            order = db.scalar(select(Order.id).where(Order.number == tag))
            if ship is not None:
                db.execute(delete(Alert).where(Alert.shipment_id == ship))
                db.execute(delete(Prediction).where(Prediction.shipment_id == ship))
                db.execute(delete(ShipmentEvent).where(ShipmentEvent.shipment_id == ship))
                db.execute(delete(Shipment).where(Shipment.id == ship))
            if order is not None:
                db.execute(delete(OrderItem).where(OrderItem.order_id == order))
                db.execute(delete(Order).where(Order.id == order))
            product = db.scalar(select(Product.id).where(Product.sku == tag))
            if product is not None:
                db.execute(delete(Forecast).where(Forecast.product_id == product))
                db.execute(delete(DemandObservation).where(DemandObservation.product_id == product))
                balances = select(Inventory.id).where(Inventory.product_id == product)
                db.execute(delete(InventoryMovement).where(InventoryMovement.inventory_id.in_(balances)))
                db.execute(delete(Inventory).where(Inventory.product_id == product))
            db.execute(delete(Product).where(Product.sku == tag))
            supplier = db.scalar(select(Supplier.id).where(Supplier.code == tag))
            if supplier is not None:
                db.execute(delete(SupplierQuality).where(SupplierQuality.supplier_id == supplier))
            db.execute(delete(Supplier).where(Supplier.code == tag))
            db.execute(delete(Warehouse).where(Warehouse.code == tag))
            db.execute(delete(Alert).where(Alert.source_key == tag))
            db.execute(delete(LoginSession).where(LoginSession.user_id == uid))
            db.execute(delete(User).where(User.id == uid))
            db.commit()


if __name__ == "__main__":
    verify()

