from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import engine


def session():
    with Session(engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def save(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate value or record still in use") from exc


def record(db, model, key, lock=False):
    row = db.get(model, key, with_for_update=lock)
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def page(db, model, limit, offset, *conditions):
    return db.scalars(select(model).where(*conditions).order_by(model.id)
                      .offset(offset).limit(limit)).all()
