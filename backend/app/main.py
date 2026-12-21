from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from . import alerts, analytics, assistant, auth, catalog, inventory, operations, predictions, planning
from .config import settings
from .database import engine

app = FastAPI(title="ChainIQ - An Intelligent Supply Chain Platform", lifespan=alerts.lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["*"])


app.include_router(analytics.router)
app.include_router(alerts.router)
app.include_router(auth.router)
app.include_router(assistant.router)
app.include_router(catalog.router)
app.include_router(inventory.router)
app.include_router(operations.router)
app.include_router(predictions.router)
app.include_router(planning.router)


class Health(BaseModel):
    database: str
    revision: str


@app.get("/api/health", response_model=Health)
def health():
    try:
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database or schema unavailable") from exc
    return Health(database="Connected", revision=revision)








