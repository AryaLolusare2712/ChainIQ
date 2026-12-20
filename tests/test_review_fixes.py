from datetime import date, timedelta
from uuid import uuid4
from hashlib import sha256
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from sqlalchemy import delete
from sqlalchemy.orm import Session

from sqlalchemy import insert, select

from app.database import engine
from app.models import AuthThrottle, DemandObservation, Product, User
from app.throttle import throttle
from test_phase2 import account, api


def test_authentication_throttle(api):
    client, _, tag = api
    credentials = {"email": f"{tag}@example.org", "password": "invalid-password"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=credentials).status_code == 401
    response = client.post("/api/auth/login", json=credentials)
    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 60


def test_demand_import_authorization_and_upsert(api):
    client, connection, tag = api
    uid, headers = account(client, tag)
    product = connection.execute(insert(Product).values(sku=tag, name=tag,
                                  category="Test", price=1)).inserted_primary_key[0]
    yesterday = date.today() - timedelta(days=1)
    payload = {"product_id": product, "observations": [{"day": str(yesterday), "quantity": 0}]}
    assert client.put("/api/predictions/demand/observations", json=payload, headers=headers).status_code == 403
    connection.execute(User.__table__.update().where(User.id == uid).values(role="Supply Chain Manager"))
    assert client.put("/api/predictions/demand/observations", json=payload, headers=headers).status_code == 200
    payload["observations"][0]["quantity"] = 4
    assert client.put("/api/predictions/demand/observations", json=payload, headers=headers).status_code == 200
    assert connection.scalar(select(DemandObservation.quantity).where(DemandObservation.product_id == product)) == 4
    payload["observations"].append(payload["observations"][0])
    assert client.put("/api/predictions/demand/observations", json=payload, headers=headers).status_code == 422


def test_historical_supplier_risk_rejected(api):
    client, _, tag = api
    _, headers = account(client, tag)
    response = client.post("/api/predictions/supplier-risk", headers=headers,
                           json={"supplier_id": 1, "as_of": "2020-01-01"})
    assert response.status_code == 422
    response = client.post("/api/predictions/demand", headers=headers,
                           json={"product_id": 1, "as_of": "2020-01-01"})
    assert response.status_code == 422


def test_throttle_ignores_spoofed_headers_and_checks_ip_first():
    tag = uuid4().hex
    address = "test-" + tag
    request = SimpleNamespace(client=SimpleNamespace(host=address), headers={})
    account_keys = []
    try:
        for i in range(120):
            request.headers = {"x-real-ip": str(i)}
            email = f"{tag}-{i}@example.org"
            account_keys.append(sha256(f"login:pair:{address}:{email}".encode()).hexdigest())
            throttle(request, email, "login")
        blocked = f"{tag}-blocked@example.org"
        with pytest.raises(HTTPException) as exc:
            throttle(request, blocked, "login")
        assert exc.value.status_code == 429
        blocked_key = sha256(f"login:pair:{address}:{blocked}".encode()).hexdigest()
        with Session(engine) as db:
            assert db.get(AuthThrottle, blocked_key) is None
    finally:
        ip_key = sha256(f"login:ip:{address}".encode()).hexdigest()
        with Session(engine) as db:
            db.execute(delete(AuthThrottle).where(AuthThrottle.bucket_key.in_([ip_key, *account_keys])))
            db.commit()


def test_only_trusted_proxy_can_supply_client_address():
    app = FastAPI()
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=["172.29.247.2"])

    @app.get("/")
    def address(request: Request):
        return {"address": request.client.host}

    trusted = TestClient(app, client=("172.29.247.2", 5000))
    direct = TestClient(app, client=("172.29.247.9", 5000))
    assert trusted.get("/", headers={"X-Forwarded-For": "192.0.2.10"}).json()["address"] == "192.0.2.10"
    assert trusted.get("/", headers={"X-Forwarded-For": "192.0.2.11"}).json()["address"] == "192.0.2.11"
    assert direct.get("/", headers={"X-Forwarded-For": "192.0.2.10"}).json()["address"] == "172.29.247.9"


def test_rolling_window_and_account_isolation(monkeypatch):
    import time
    import app.throttle as limiter

    tag = uuid4().hex
    first = SimpleNamespace(client=SimpleNamespace(host="first-" + tag))
    second = SimpleNamespace(client=SimpleNamespace(host="second-" + tag))
    email = f"{tag}@example.org"
    start = time.time()
    monkeypatch.setattr(limiter.time, "time", lambda: start)
    keys = [sha256(f"login:ip:{req.client.host}".encode()).hexdigest() for req in [first, second]]
    keys += [sha256(f"login:pair:{req.client.host}:{email}".encode()).hexdigest() for req in [first, second]]
    try:
        for _ in range(5):
            throttle(first, email, "login")
        monkeypatch.setattr(limiter.time, "time", lambda: start + 59)
        with pytest.raises(HTTPException) as exc:
            throttle(first, email, "login")
        assert exc.value.status_code == 429
        throttle(second, email, "login")
        monkeypatch.setattr(limiter.time, "time", lambda: start + 61)
        throttle(first, email, "login")
    finally:
        with Session(engine) as db:
            db.execute(delete(AuthThrottle).where(AuthThrottle.bucket_key.in_(keys)))
            db.commit()

