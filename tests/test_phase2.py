from datetime import datetime, timedelta, timezone
from uuid import uuid4
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import passwords
from app.database import engine
from app.dependencies import session
from app.main import app
from app.models import Order, OrderItem, User


@asynccontextmanager
async def no_background_scanner(app):
    yield


@pytest.fixture
def api(monkeypatch):
    assert engine.dialect.name == "mysql"
    monkeypatch.setattr(app.router, "lifespan_context", no_background_scanner)
    from app.config import settings
    monkeypatch.setattr(settings, "allow_public_registration", True)
    with engine.connect() as connection:
        transaction = connection.begin()

        def sessions():
            with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[session] = sessions
        try:
            with TestClient(app) as client:
                yield client, connection, uuid4().hex
        finally:
            app.dependency_overrides.pop(session)
            transaction.rollback()


def account(client, tag):
    data = {"email": f"{tag}@example.org", "password": "a-development-password"}
    response = client.post("/api/auth/register", json=data)
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "Analyst"
    token = client.post("/api/auth/login", json=data).json()["access_token"]
    return response.json()["id"], {"Authorization": f"Bearer {token}"}


def test_permissions_and_sessions(api):
    client, connection, tag = api
    assert client.get("/api/orders").status_code == 401
    credentials = {"email": f"{tag}@example.org", "password": "a-development-password"}
    assert client.post("/api/auth/register", json={**credentials, "role": "Admin"}).status_code == 422
    uid, headers = account(client, tag)
    assert passwords.verify(credentials["password"], connection.scalar(select(User.password_hash).where(User.id == uid)))
    assert client.post("/api/auth/register", json=credentials).status_code == 409
    assert client.post("/api/auth/login", json={**credentials, "password": "invalid-password"}).status_code == 401
    assert client.put(f"/api/auth/users/{uid}/role", headers=headers, json={"role": "Admin"}).status_code == 403
    assert client.get("/api/suppliers", headers=headers).status_code == 200
    assert client.post("/api/products", headers=headers, json={}).status_code == 403
    assert client.put("/api/auth/me", headers=headers, json={"email": f"new-{tag}@example.org"}).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_purchase_to_delivery_and_rollback(api):
    client, connection, tag = api
    admin_id, admin = account(client, tag + "a")
    connection.execute(User.__table__.update().where(User.id == admin_id).values(role="Admin"))
    buyers_id, buyer = account(client, tag + "b")
    ship_id, ship = account(client, tag + "s")
    for uid, role in [(buyers_id, "Procurement Manager"), (ship_id, "Supply Chain Manager")]:
        assert client.put(f"/api/auth/users/{uid}/role", headers=admin, json={"role": role}).status_code == 200

    def post(path, data, headers=buyer, status=201):
        response = client.post("/api/" + path, headers=headers, json=data)
        assert response.status_code == status, response.text
        return response.json()

    supplier = post("suppliers", dict(code=tag, name="Test", location="Pune"))
    product = dict(sku=tag, name="Part", price="12.50", category="Components")
    post("products", product, ship, 403)
    post("products", {**product, "price": "-1"}, buyer, 422)
    pid = post("products", product)["id"]
    line = dict(product_id=pid, quantity=2)
    order = dict(number=tag, supplier_id=supplier["id"], items=[line])
    post("orders", {**order, "items": [line, line]}, buyer, 422)
    post("orders", {**order, "items": [{**line, "quantity": 0}]}, buyer, 422)
    before = connection.scalar(select(func.count(OrderItem.id)))
    post("orders", {**order, "items": [line, dict(product_id=2147483647, quantity=1)]}, buyer, 404)
    assert connection.scalar(select(func.count(Order.id)).where(Order.number == tag)) == 0
    assert connection.scalar(select(func.count(OrderItem.id))) == before
    created = post("orders", order)
    assert created["items"][0]["unit_price"] == "12.50"
    oid = created["id"]
    dispatch = dict(order_id=oid, tracking_number=tag, origin="Pune", destination="Mumbai",
                    transport_mode="Road", distance_km=150,
                    expected_at=(datetime.now(timezone.utc) + timedelta(days=2)).isoformat())
    post("shipments", dispatch, buyer, 403)
    post("shipments", dispatch, ship, 409)
    assert client.put(f"/api/orders/{oid}", headers=buyer, json={"status": "Confirmed"}).status_code == 200
    sid = post("shipments", dispatch, ship)["id"]
    assert client.delete(f"/api/products/{pid}", headers=buyer).status_code == 409
    for status in ("In transit", "Delivered"):
        result = client.put(f"/api/shipments/{sid}", headers=ship, json=dict(status=status, location="Mumbai"))
        assert result.status_code == 200
    assert result.json()["delivered_at"]
    history = client.get(f"/api/shipments/{sid}/events", headers=buyer).json()
    assert [event["status"] for event in history] == ["Dispatched", "In transit", "Delivered"]
    assert client.get(f"/api/orders/{oid}", headers=buyer).json()["status"] == "Delivered"
    assert client.delete(f"/api/suppliers/{supplier['id']}", headers=buyer).status_code == 204
    post("orders", {**order, "number": tag+"2"}, buyer, 409)
