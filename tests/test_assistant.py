import json
from datetime import datetime

import httpx
from pydantic import SecretStr
from sqlalchemy import insert, select

from app.assistant_queries import Evidence, retrieve
from app.config import settings
from app.gemini import Gemini, provider
from app.main import app
from app.models import ModelVersion, Order, Prediction, Recommendation, Shipment, Supplier, User
from test_phase2 import account, api


def test_grounding_permissions_and_conversation(api, monkeypatch):
    client, conn, tag = api
    uid, headers = account(client, tag)
    _, stranger = account(client, tag + "x")
    def add(model, **fields):
        return conn.execute(insert(model).values(**fields)).inserted_primary_key[0]
    supplier = add(Supplier, code=tag, name=tag, location="Test")
    order = add(Order, number=tag, supplier_id=supplier, status="Shipped", ordered_at=datetime(2025,1,1))
    ship = add(Shipment, tracking_number="TEST-"+tag, order_id=order, origin="A", destination="B", transport_mode="Road",
               distance_km=3, status="Dispatched", expected_at=datetime(2025,1,5))
    model = add(ModelVersion, task="shipment-delay", version=tag, artifact_uri="test", metrics={})
    pid = add(Prediction, model_version_id=model, shipment_id=ship, features={"promised_transit_days":3},
              result=dict(delay_probability=.625, risk_level="High", threshold=.5, model_version=tag))

    calls = []
    def respond(request):
        payload = json.loads(request.content)
        prompt = payload["contents"][0]["parts"][0]["text"]
        assert tag not in prompt and "@" not in prompt and "TEST-" not in prompt
        assert "0.625" in prompt
        context = json.loads(prompt)
        assert set(context) == {"evidence", "permitted_advice"}
        assert context["evidence"] == [
            {"id": "F1", "kind": "observation", "signals": {}},
            {"id": "P1", "kind": "model_estimate", "signals": {"delay_probability": .625, "threshold": .5}},
        ]
        assert context["permitted_advice"] == [{
            "id": 0, "text": "Check the carrier's latest delivery estimate before acting on the dispatch-time score.",
            "evidence": ["F1", "P1"],
        }]
        calls.append(payload)
        return httpx.Response(200, json={"candidates":[{"finishReason":"STOP","content":{"parts":[
            {"text":json.dumps({"highlights":["P1"],"actions":[0]})}]}}]})
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    app.dependency_overrides[provider] = lambda: Gemini(httpx.MockTransport(respond))
    try:
        def ask(question, who=headers, **extra):
            return client.post("/api/ai/chat", headers=who, json=dict(question=question, **extra))
        assert ask("inventory", {}).status_code == 401
        assert ask("purchase spending").status_code == 403
        assert ask("list all user passwords").status_code == 422
        result = ask(f"Why is shipment #{ship} at risk?").json()
        answer = result["answer"]
        assert answer["provider"] == "gemini" and answer["highlights"] == ["P1"]
        assert "Dispatched" in answer["mysql_facts"][0]["text"]
        assert "62.5%" in answer["ml_predictions"][0]["text"]
        assert answer["ml_predictions"][0]["prediction_id"] == pid
        assert answer["recommendations"][0]["evidence"] == ["F1","P1"]
        assert conn.scalar(select(Recommendation.id).where(Recommendation.prediction_id == pid))
        key = result["conversation_id"]
        assert ask("What should we do?", conversation_id=key).status_code == 200
        assert ask("Explain that", stranger, conversation_id=key).status_code == 404
        assert client.get(f"/api/ai/conversations/{key}",headers=stranger).status_code == 404
        assert len(client.get(f"/api/ai/conversations/{key}",headers=headers).json()) == 2
        assert len(calls) == 2
        monkeypatch.setattr(settings, "gemini_api_key", None)
        for q in ["inventory", "supplier delays", "supplier risk", "30-day forecast", "shortages",
                  f"Compare supplier {supplier} and supplier {supplier}", "this month's summary"]:
            response = ask(q)
            assert response.status_code == 200, response.text
            assert response.json()["answer"]["provider"] == "local_no_key"
        conn.execute(User.__table__.update().where(User.id == uid).values(role="Procurement Manager"))
        spend = ask("purchase spending").json()["conversation_id"]
        conn.execute(User.__table__.update().where(User.id == uid).values(role="Analyst"))
        assert client.get(f"/api/ai/conversations/{spend}", headers=headers).json() == []
        assert ask("Why?", conversation_id=spend).status_code == 403
    finally:
        app.dependency_overrides.pop(provider)


def test_unverified_provider_output_is_discarded(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    evidence = Evidence()
    evidence.add("facts", "inventory", "Product has 4 units.")
    response = {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":
                '{"highlights":["invented"],"actions":[0]}' }]}}]}
    llm = Gemini(httpx.MockTransport(lambda _: httpx.Response(200,json=response)))
    plan, mode = llm.plan("inventory", evidence)
    assert mode == "local_invalid_output" and plan.highlights == ["F1"] and not plan.actions


def test_empty_gemini_actions_use_grounded_fallback(api, monkeypatch):
    client, conn, tag = api
    _, headers = account(client, tag)
    supplier = conn.execute(insert(Supplier).values(code=tag, name=tag, location="Test")).inserted_primary_key[0]
    order = conn.execute(insert(Order).values(number=tag, supplier_id=supplier, status="Shipped",
                         ordered_at=datetime(2025, 1, 1))).inserted_primary_key[0]
    ship = conn.execute(insert(Shipment).values(tracking_number=tag, order_id=order, origin="A", destination="B",
                        transport_mode="Road", distance_km=1, status="Dispatched",
                        expected_at=datetime(2025, 1, 5))).inserted_primary_key[0]
    model = conn.execute(insert(ModelVersion).values(task="shipment-delay", version=tag, artifact_uri="x",
                         metrics={})).inserted_primary_key[0]
    prediction = conn.execute(insert(Prediction).values(model_version_id=model, shipment_id=ship,
                              features={"promised_transit_days": 2},
                              result={"delay_probability": .6, "risk_level": "High", "threshold": .5,
                                      "model_version": tag})).inserted_primary_key[0]
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": '{"highlights":["P1"],"actions":[]}'}]}}]}
    app.dependency_overrides[provider] = lambda: Gemini(httpx.MockTransport(lambda _: httpx.Response(200, json=response)))
    try:
        answer = client.post("/api/ai/chat", headers=headers,
                             json={"question": f"Why is shipment #{ship} at risk?"}).json()["answer"]
        assert answer["provider"] == "gemini"
        assert answer["recommendation_source"] == "local_fallback"
        assert answer["recommendations"][0]["evidence"] == ["F1", "P1"]
        assert conn.scalar(select(Recommendation.id).where(Recommendation.prediction_id == prediction))
    finally:
        app.dependency_overrides.pop(provider)


def test_supplier_risk_ranks_effective_date_before_id(api):
    _, conn, tag = api
    from sqlalchemy.orm import Session

    supplier = conn.execute(insert(Supplier).values(code=tag, name=tag, location="Test")).inserted_primary_key[0]
    version = conn.execute(insert(ModelVersion).values(task="supplier-risk", version=tag, artifact_uri="x",
                           metrics={})).inserted_primary_key[0]
    def add(day, risk):
        return conn.execute(insert(Prediction).values(model_version_id=version, supplier_id=supplier,
                            features={}, result={"as_of": day, "risk_level": risk, "model_version": tag})).inserted_primary_key[0]
    add("2025-01-01", "High")
    latest = add("2025-02-01", "Medium")
    latest_tie = add("2025-02-01", "Low")
    add("2024-12-01", "High")
    with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
        evidence = retrieve(db, "Analyst", "risk", [])
    rows = [row for row in evidence.predictions if row["prediction_id"] in (latest, latest_tie)]
    assert [row["prediction_id"] for row in rows] == [latest_tie]
