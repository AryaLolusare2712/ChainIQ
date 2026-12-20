from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import insert, select

from app.config import settings
from app.models import Forecast, Inventory, InventoryMovement, ModelVersion, Order, Shipment, Supplier, User
from test_phase2 import account, api


def test_registration_requires_admin(api, monkeypatch):
    client, connection, tag = api
    uid, admin = account(client, tag)
    _, analyst = account(client, tag + "b")
    monkeypatch.setattr(settings, "allow_public_registration", False)
    credentials = {"email": f"{tag}new@example.org", "password": "a-development-password"}
    assert client.get("/api/auth/registration").json() == {"enabled": False}
    assert client.post("/api/auth/register", json=credentials).status_code == 403
    assert client.post("/api/auth/users", json=credentials, headers=analyst).status_code == 403
    connection.execute(User.__table__.update().where(User.id == uid).values(role="Admin"))
    response = client.post("/api/auth/users", json={**credentials, "role": "Procurement Manager"}, headers=admin)
    assert response.status_code == 201 and response.json()["role"] == "Procurement Manager"
    assert client.post("/api/auth/login", json=credentials).status_code == 200


def test_inventory_atomic_and_retry_safe(api):
    client, connection, tag = api
    uid, headers = account(client, tag)
    connection.execute(User.__table__.update().where(User.id == uid).values(role="Admin"))
    product = client.post("/api/products", headers=headers, json={"sku": tag, "name": tag,
                          "category": "Test", "price": 1}).json()
    assert client.get(f"/api/products/{product['id']}/inventory", headers=headers).json()["quantity"] is None
    warehouse = client.post("/api/warehouses", headers=headers, json={"code": tag, "name": tag,
                            "location": "Test"}).json()
    body = {"product_id": product["id"], "warehouse_id": warehouse["id"], "quantity_delta": 7,
            "reason": "Receipt", "request_id": str(uuid4())}
    first = client.post("/api/inventory/movements", headers=headers, json=body)
    replay = client.post("/api/inventory/movements", headers=headers, json=body)
    assert first.status_code == replay.status_code == 201 and first.json()["id"] == replay.json()["id"]
    assert client.get(f"/api/products/{product['id']}/inventory", headers=headers).json()["quantity"] == 7
    assert client.post("/api/inventory/movements", headers=headers,
                       json={**body, "quantity_delta": 8}).status_code == 409
    assert client.post("/api/inventory/movements", headers=headers,
                       json={**body, "quantity_delta": -8, "request_id": str(uuid4())}).status_code == 409
    assert connection.scalar(select(Inventory.quantity).where(Inventory.product_id == product["id"])) == 7
    assert len(connection.scalars(select(InventoryMovement.id)).all()) >= 1


def test_supplier_performance_uses_deliveries_and_inspection(api):
    client, connection, tag = api
    uid, headers = account(client, tag)
    connection.execute(User.__table__.update().where(User.id == uid).values(role="Admin"))
    supplier = connection.execute(insert(Supplier).values(code=tag, name=tag, location="Test")).inserted_primary_key[0]
    ordered = datetime(2025, 1, 1)
    for i in range(2):
        order = connection.execute(insert(Order).values(number=f"{tag}-{i}", supplier_id=supplier,
                                   status="Delivered", ordered_at=ordered)).inserted_primary_key[0]
        connection.execute(insert(Shipment).values(tracking_number=f"{tag}-{i}", order_id=order,
                           origin="A", destination="B", transport_mode="Road", distance_km=1, status="Delivered",
                           expected_at=ordered, delivered_at=ordered + timedelta(days=i)))
    result = client.get(f"/api/suppliers/{supplier}/performance", headers=headers).json()
    assert result["completed_deliveries"] == 2 and result["on_time_rate"] == .5
    assert result["average_delay_days"] == .5 and result["defect_rate"] is None
    payload = {"day": "2025-01-01", "inspected": 100, "defective": 3}
    assert client.put(f"/api/suppliers/{supplier}/quality", headers=headers, json=payload).status_code == 200
    assert client.get(f"/api/suppliers/{supplier}/performance", headers=headers).json()["defect_rate"] == .03


def test_forecast_input_snapshot_survives_corrections(api, monkeypatch):
    client, connection, tag = api
    uid, headers = account(client, tag)
    connection.execute(User.__table__.update().where(User.id == uid).values(role="Admin"))
    product = client.post("/api/products", headers=headers, json={"sku": tag, "name": tag,
                          "category": "Test", "price": 1}).json()["id"]
    version = connection.execute(insert(ModelVersion).values(task="demand-7", version=tag, artifact_uri="test",
                                 metrics={})).inserted_primary_key[0]
    class Model:
        def predict(self, frame):
            return [42.0]
    monkeypatch.setattr("app.planning.registered", lambda db, task, day: (db.get(ModelVersion, version), Model()))
    today = datetime.now(timezone.utc).date()
    days = [{"day": str(today - timedelta(days=i)), "quantity": i} for i in range(1, 57)]
    payload = {"product_id": product, "observations": days}
    assert client.put("/api/predictions/demand/observations", headers=headers, json=payload).status_code == 200
    forecast = client.post("/api/predictions/demand", headers=headers, json={"product_id": product,
                           "horizon_days": 7}).json()[0]
    assert forecast["input_snapshot"] == list(range(56, 0, -1))
    assert client.put("/api/predictions/demand/observations", headers=headers,
                      json={"product_id": product, "observations": [{**days[0], "quantity": 999}]}).status_code == 200
    stored = connection.execute(select(Forecast.input_snapshot).where(Forecast.id == forecast["id"])).scalar_one()
    assert stored == list(range(56, 0, -1))


def test_assistant_open_orders_and_help(api, monkeypatch):
    client, connection, tag = api
    _, headers = account(client, tag)
    monkeypatch.setattr(settings, "gemini_api_key", None)
    supplier = connection.execute(insert(Supplier).values(code=tag, name=tag, location="Test")).inserted_primary_key[0]
    connection.execute(insert(Order).values(number=tag, supplier_id=supplier, status="Pending",
                       ordered_at=datetime(2025, 1, 1)))
    response = client.post("/api/ai/chat", headers=headers, json={"question": "What orders are outstanding?"})
    assert response.status_code == 200
    assert any(tag in fact["text"] for fact in response.json()["answer"]["mysql_facts"])
    help_response = client.post("/api/ai/chat", headers=headers, json={"question": "How can you help me?"})
    assert help_response.status_code == 200 and "Try asking" in help_response.json()["answer"]["note"]
