"""Local account bootstrap and database-backed cookie sessions."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_sync_db_session
from app.core.errors import AppError, ValidationAppError
from app.models import User, UserSession

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "surag_session"
LIFETIME = timedelta(hours=12)
_hasher = PasswordHasher()


class UnauthorizedError(AppError):
    status_code = 401
    error_code = "unauthorized"


class ConflictError(AppError):
    status_code = 409
    error_code = "conflict"


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)


def _set_session(response: Response, session: Session, user: User) -> None:
    token = secrets.token_urlsafe(48)
    session.add(UserSession(token_hash=sha256(token.encode()).hexdigest(), user_id=user.id, expires_at=datetime.now(timezone.utc) + LIFETIME))
    session.commit()
    response.set_cookie(COOKIE, token, httponly=True, secure=get_settings().environment == "production", samesite="strict", max_age=int(LIFETIME.total_seconds()), path="/")


def current_user(request: Request, session: Session = Depends(get_sync_db_session)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise UnauthorizedError("Please sign in.")
    row = session.get(UserSession, sha256(token.encode()).hexdigest())
    if not row or row.expires_at <= datetime.now(timezone.utc):
        raise UnauthorizedError("Session expired. Please sign in again.")
    user = session.get(User, row.user_id)
    if user is None:
        raise UnauthorizedError("Account unavailable.")
    return user


@router.get("/setup-required")
def setup_required(session: Session = Depends(get_sync_db_session)):
    return {"setup_required": session.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/bootstrap", status_code=201)
def bootstrap(credentials: Credentials, response: Response, session: Session = Depends(get_sync_db_session)):
    session.execute(text("SELECT pg_advisory_xact_lock(76313)"))
    if session.scalar(select(func.count()).select_from(User)) != 0:
        raise ConflictError("Initial account already exists.")
    user = User(email=str(credentials.email).lower(), password_hash=_hasher.hash(credentials.password))
    session.add(user)
    session.flush()
    _set_session(response, session, user)
    return {"id": user.id, "email": user.email}


@router.post("/login")
def login(credentials: Credentials, response: Response, session: Session = Depends(get_sync_db_session)):
    user = session.scalar(select(User).where(User.email == str(credentials.email).lower()))
    try:
        valid = bool(user and _hasher.verify(user.password_hash, credentials.password))
    except (VerifyMismatchError, VerificationError):
        valid = False
    if not valid:
        raise UnauthorizedError("Invalid email or password.")
    _set_session(response, session, user)
    return {"id": user.id, "email": user.email}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email}


@router.post("/logout")
def logout(request: Request, response: Response, session: Session = Depends(get_sync_db_session)):
    token = request.cookies.get(COOKIE)
    if token:
        session.execute(text("DELETE FROM user_sessions WHERE token_hash = :hash"), {"hash": sha256(token.encode()).hexdigest()})
        session.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"status": "ok"}
