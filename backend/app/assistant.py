from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, StringConstraints
from sqlalchemy import select

from .assistant_queries import route, retrieve, PERMISSIONS, READ_ROLES
from .auth import Identity
from .dependencies import DB, Limit, Offset, save
from .gemini import Gemini, provider
from .models import AssistantTurn, Conversation, Recommendation
from .schemas import ID, Schema

router = APIRouter(prefix="/api/ai", tags=["Supply chain assistant"])


class Chat(Schema):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    conversation_id: ID | None = None


class EvidenceRow(Schema):
    ref: str
    source: str
    text: str
    prediction_id: int | None = None
    forecast_id: int | None = None
    signals: dict = Field(default_factory=dict)


class Advice(Schema):
    text: str
    evidence: list[str]


class Answer(Schema):
    provider: str
    mysql_facts: list[EvidenceRow]
    ml_predictions: list[EvidenceRow]
    recommendations: list[Advice]
    recommendation_source: str = "none"
    highlights: list[str]
    note: str | None = None


class Reply(Schema):
    conversation_id: int
    turn_id: int
    answer: Answer


def owned(db, user, key):
    conversation = db.scalar(select(Conversation).where(Conversation.id == key, Conversation.user_id == user.id))
    if conversation is None:
        raise HTTPException(404, "Conversation not found")
    return conversation


@router.post("/chat", response_model=Reply)
def chat(data: Chat, db: DB, auth: Identity, llm: Annotated[Gemini, Depends(provider)]):
    user = auth[0]
    previous = None
    if data.conversation_id:
        conversation = owned(db, user, data.conversation_id)
        last = db.scalar(select(AssistantTurn).where(AssistantTurn.conversation_id == conversation.id)
                         .order_by(AssistantTurn.id.desc()).limit(1))
        if last:
            previous = (last.intent, last.answer["args"])
    else:
        conversation = Conversation(user_id=user.id)
    intent, args = route(data.question, previous)
    evidence = retrieve(db, user.role, intent, args)
    plan, mode = llm.plan(intent, evidence)
    selected = list(dict.fromkeys(plan.actions))
    recommendation_source = mode if selected else "none"
    if not selected and evidence.options:
        selected = [0]
        recommendation_source = "local_fallback"
    advice = [evidence.options[i] for i in selected]
    answer = Answer(provider=mode, mysql_facts=evidence.facts, ml_predictions=evidence.predictions,
                    recommendations=advice, recommendation_source=recommendation_source,
                    highlights=list(dict.fromkeys(plan.highlights)),
                    note=("Try asking about open shipments, pending orders, stock, supplier delivery performance, "
                          "forecasts, a shipment identifier, or a monthly summary." if intent == "help"
                          else None if evidence.facts or evidence.predictions else "No matching records for this report."))
    db.add(conversation)
    db.flush()
    turn = AssistantTurn(conversation_id=conversation.id, question=data.question, intent=intent,
                         answer={"args":args, "response":answer.model_dump()})
    db.add(turn)
    for action in advice:
        linked = [r for r in evidence.predictions if r["ref"] in action["evidence"]]
        source = linked[0] if linked else {}
        db.add(Recommendation(user_id=user.id, prediction_id=source.get("prediction_id"),
                              forecast_id=source.get("forecast_id"), body=action["text"]))
    save(db)
    return Reply(conversation_id=conversation.id, turn_id=turn.id, answer=answer)


@router.get("/conversations")
def conversations(auth: Identity, db: DB, limit: Limit = 50, offset: Offset = 0):
    rows = db.execute(select(Conversation.id, Conversation.created_at).where(Conversation.user_id == auth[0].id)
                      .order_by(Conversation.id.desc()).offset(offset).limit(limit))
    return [dict(r._mapping) for r in rows]


@router.get("/conversations/{key}")
def history(key: ID, auth: Identity, db: DB, limit: Limit = 50, offset: Offset = 0):
    owned(db, auth[0], key)
    allowed = [i for i in ["shipment","compare","risk","delays","shortages","inventory","forecast","summary","spend",
                           "open_shipments","open_orders","help"]
               if auth[0].role in PERMISSIONS.get(i, READ_ROLES)]
    rows = db.scalars(select(AssistantTurn).where(AssistantTurn.conversation_id == key, AssistantTurn.intent.in_(allowed))
                      .order_by(AssistantTurn.id.desc()).offset(offset).limit(limit))
    return [dict(id=r.id, question=r.question, answer=r.answer["response"]) for r in rows]
