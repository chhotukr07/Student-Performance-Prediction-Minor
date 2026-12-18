import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.dependencies import get_current_user
from backend.app.models import AppSetting, AuditLog, PredictionRecord, User
from backend.app.schemas import LoginRequest, ProfileUpdateRequest, RegisterRequest, TokenResponse, UserResponse
from backend.app.security import access_token, hash_password, refresh_token, verify_password, decode_token

router = APIRouter(prefix="/api/auth", tags=["authentication"])
profile_router = APIRouter(prefix="/api", tags=["profile"])
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


def _setting(db: Session, key: str, default: bool) -> bool:
    value = db.get(AppSetting, key)
    if value is None:
        return default
    return value.value.strip().lower() in {"true", "1", "yes", "on"}


def _set_refresh_cookie(response: Response, token: str):
    response.set_cookie(
        "refresh_token",
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        path="/api/auth",
    )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if not settings.allow_registration or not _setting(db, "registrations_allowed", True):
        raise HTTPException(status_code=403, detail="Registration is disabled")
    email = payload.email.lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    approval_required = _setting(db, "admin_approval_required", False)
    user = User(
        email=email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        is_active=not approval_required,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.add(
        AuditLog(
            actor_id=user.id,
            action="account.registered",
            detail={
                "ip": request.client.host if request.client else None,
                "approval_required": approval_required,
            },
        )
    )
    db.commit()
    return user


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, response: Response, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user:
        locked_until = user.locked_until
        if locked_until and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until and locked_until > datetime.now(timezone.utc):
            raise HTTPException(status_code=423, detail="Account temporarily locked")
    if not user or not verify_password(payload.password, user.hashed_password):
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED_LOGINS:
                user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=LOCKOUT_MINUTES)
                user.failed_login_attempts = 0
        db.add(
            AuditLog(
                actor_id=user.id if user else None,
                action="auth.login_failed",
                detail={
                    "email": email,
                    "ip": request.client.host if request.client else None,
                },
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")
    user.failed_login_attempts = 0
    user.locked_until = None
    db.add(AuditLog(actor_id=user.id, action="auth.login", detail={"ip": request.client.host if request.client else None}))
    db.commit()
    token = refresh_token(user.id)
    user.refresh_token_hash = _token_hash(token)
    _set_refresh_cookie(response, token)
    db.commit()
    return TokenResponse(access_token=access_token(user.id), user=user)


@router.post("/refresh", response_model=TokenResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    origin = request.headers.get("origin")
    if origin and origin not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Origin is not allowed")
    token = request.cookies.get("refresh_token")
    user_id = decode_token(token, "refresh") if token else None
    user = db.get(User, int(user_id)) if user_id and user_id.isdigit() else None
    if (
        not user
        or not user.is_active
        or not token
        or not user.refresh_token_hash
        or user.refresh_token_hash != _token_hash(token)
    ):
        response.delete_cookie("refresh_token", path="/api/auth")
        raise HTTPException(status_code=401, detail="Valid refresh cookie required")
    rotated_token = refresh_token(user.id)
    user.refresh_token_hash = _token_hash(rotated_token)
    _set_refresh_cookie(response, rotated_token)
    db.commit()
    return TokenResponse(access_token=access_token(user.id), user=user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    origin = request.headers.get("origin")
    if origin and origin not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Origin is not allowed")
    token = request.cookies.get("refresh_token")
    user_id = decode_token(token, "refresh") if token else None
    user = db.get(User, int(user_id)) if user_id and user_id.isdigit() else None
    if user and token and user.refresh_token_hash == _token_hash(token):
        user.refresh_token_hash = None
        db.commit()
    response.delete_cookie("refresh_token", path="/api/auth", httponly=True, secure=settings.cookie_secure,
                           samesite=settings.cookie_samesite)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user


@profile_router.get("/me", response_model=UserResponse)
def current_profile_alias(user: User = Depends(get_current_user)):
    return user


@profile_router.patch("/me", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.name is not None:
        user.full_name = payload.name
    if payload.new_password is not None:
        if not payload.current_password or not verify_password(payload.current_password, user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        user.hashed_password = hash_password(payload.new_password)
        user.refresh_token_hash = None
    db.commit()
    db.refresh(user)
    return user


@profile_router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role == "admin":
        raise HTTPException(status_code=403, detail="Administrator accounts cannot delete themselves")
    db.query(PredictionRecord).filter(PredictionRecord.user_id == user.id).delete(synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.actor_id == user.id).update({"actor_id": None}, synchronize_session=False)
    db.add(AuditLog(actor_id=None, action="account.deleted", detail={"user_id": user.id, "ip": request.client.host if request.client else None}))
    db.delete(user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
