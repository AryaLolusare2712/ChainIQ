from datetime import timedelta, timezone
from typing import Annotated
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import delete, select

from .config import settings
from .dependencies import DB, now, record, save
from .models import LoginSession, User
from .throttle import throttle
from .schemas import Account, Credentials, ID, Profile, RoleChange, Token, Role
from pydantic import Field

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(str(uuid4()))
bearer = HTTPBearer(auto_error=False)


def identity(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    denied = HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    if not credentials:
        raise denied
    try:
        claims = jwt.decode(credentials.credentials, settings.jwt_secret.get_secret_value(),
                            algorithms=["HS256"], issuer="supplymind",
                            options={"require": ["exp", "iat", "sub", "jti"]})
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise denied from exc
    login = db.scalar(select(LoginSession).where(LoginSession.token_id == claims["jti"],
                      LoginSession.user_id == user_id, LoginSession.expires_at > now()))
    if login is None:
        raise denied
    return db.get(User, user_id), login


Identity = Annotated[tuple, Depends(identity)]


def allow(*roles):
    def check(auth: Identity):
        if auth[0].role not in roles:
            raise HTTPException(403, "Insufficient permissions")
    return Depends(check)


procurement = allow("Admin", "Procurement Manager")
logistics = allow("Admin", "Supply Chain Manager")


@router.post("/register", response_model=Account, status_code=201)
def register(data: Credentials, db: DB, request: Request):
    if not settings.allow_public_registration:
        raise HTTPException(403, "Public registration is disabled")
    throttle(request, data.email, "register")
    user = User(email=data.email.lower(), role="Analyst",
                password_hash=passwords.hash(data.password.get_secret_value()))
    db.add(user)
    save(db)
    return user


class ManagedAccount(Credentials):
    role: Role = Field(default="Analyst")


@router.get("/registration")
def registration_settings():
    return {"enabled": settings.allow_public_registration}


@router.post("/users", response_model=Account, status_code=201, dependencies=[allow("Admin")])
def create_account(data: ManagedAccount, db: DB):
    user = User(email=data.email.lower(), role=data.role,
                password_hash=passwords.hash(data.password.get_secret_value()))
    db.add(user)
    save(db)
    return user


@router.post("/login", response_model=Token)
def login(data: Credentials, db: DB, request: Request):
    throttle(request, data.email, "login")
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    valid = passwords.verify(data.password.get_secret_value(), user.password_hash if user else dummy_hash)
    if not user or not valid:
        raise HTTPException(401, "Invalid credentials")
    issued = now().replace(tzinfo=timezone.utc)
    expiry = issued + timedelta(minutes=settings.jwt_expire_minutes)
    token_id = str(uuid4())
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now()))
    db.add(LoginSession(user_id=user.id, token_id=token_id, expires_at=expiry.replace(tzinfo=None)))
    token = jwt.encode(dict(sub=str(user.id), jti=token_id, iss="supplymind", iat=issued, exp=expiry),
                       settings.jwt_secret.get_secret_value(), algorithm="HS256")
    save(db)
    return Token(access_token=token)


@router.get("/me", response_model=Account)
def me(auth: Identity):
    return auth[0]


@router.put("/me", response_model=Account)
def profile(data: Profile, auth: Identity, db: DB):
    user = auth[0]
    user.email = data.email.lower()
    save(db)
    return user


@router.post("/logout", status_code=204)
def logout(auth: Identity, db: DB):
    db.delete(auth[1])
    save(db)


@router.put("/users/{user_id}/role", response_model=Account, dependencies=[allow("Admin")])
def role(user_id: ID, data: RoleChange, db: DB):
    user = record(db, User, user_id, lock=True)
    user.role = data.role
    save(db)
    return user

