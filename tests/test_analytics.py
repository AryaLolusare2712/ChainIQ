from datetime import datetime

from sqlalchemy import insert, select

from app.models import Alert, Order, OrderItem, Product, Shipment, Supplier, User
from test_phase2 import account, api


def test_filtered_dashboard_and_alert_lifecycle(api):
    client, conn, tag = api
    uid, headers = account(client, tag)

    def add(model, **fields):
        return conn.execute(insert(model).values(**fields)).inserted_primary_key[0]

    vendor = add(Supplier, code=tag, name=tag, location="Test")
    product = add(Product, sku=tag, name=tag, category="Test", price=12)
    order = add(Order, number=tag, supplier_id=vendor, status="Shipped", ordered_at=datetime(2025, 4, 10))
    add(OrderItem, order_id=order, product_id=product, quantity=4, unit_price=12)
    ship = add(Shipment, tracking_number=tag, order_id=order, origin="A", destination="B",
               transport_mode="Road", distance_km=50, status="Dispatched", expected_at=datetime(2025, 4, 12))
    path = "/api/analytics/dashboard"
    params = dict(start="2025-04-01", end="2025-04-30", product=product, supplier=vendor, status="Dispatched")
    assert client.get(path).status_code == 401
    report = client.get(path, params=params, headers=headers).json()
    assert report["kpi"]["orders"] == report["kpi"]["active"] == report["kpi"]["delayed"] == 1
    assert report["latest"][0]["id"] == ship
    for n in range(9):
        add(Shipment, tracking_number=f"{tag}-{n}", order_id=order, origin="A", destination="B",
            transport_mode="Road", distance_km=50, status="Dispatched", expected_at=datetime(2025, 4, 12))
    assert len(client.get("/api/analytics/shipments", params=params, headers=headers).json()) == 10
    assert client.get(path, params={**params, "status":"Delivered"}, headers=headers).json()["kpi"]["orders"] == 0
    assert client.get(path, params={**params, "start":"2025-05-01"}, headers=headers).status_code == 422
    assert client.post("/api/alerts/refresh", headers=headers).status_code == 403
    conn.execute(User.__table__.update().where(User.id == uid).values(role="Supply Chain Manager"))
    assert client.post("/api/alerts/refresh", headers=headers).status_code == 200
    key = conn.scalar(select(Alert.id).where(Alert.shipment_id == ship))
    assert key and client.put(f"/api/alerts/{key}/resolve", headers=headers).status_code == 200
    assert client.post("/api/alerts/refresh", headers=headers).status_code == 200
    result = conn.execute(select(Alert.id, Alert.resolved_at).where(Alert.shipment_id == ship)).one()
    assert result.id == key and result.resolved_at

