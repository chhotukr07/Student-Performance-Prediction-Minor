import re
from datetime import datetime, timezone
import os
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal, get_db
from backend.app.dependencies import require_admin
from backend.app.models import AppSetting, AuditLog, ContentItem, DatasetUpload, PredictionRecord, User, utcnow
from backend.app.schemas import (
    ContentRequest,
    SettingsUpdateRequest,
    SettingRequest,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from backend.app.security import hash_password
from backend.app.services import load_models

router = APIRouter(prefix="/api/admin", tags=["administration"])

_training = {"status": "not_started", "logs": "", "started_at": None, "finished_at": None, "error": None}


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/users", response_model=list[UserResponse])
def users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return db.query(User).order_by(User.id).offset(offset).limit(limit).all()


@router.post("/users", response_model=UserResponse, status_code=201)
def create_user(
    payload: UserCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    email = str(payload.email).lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    target = User(
        email=email,
        full_name=payload.name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(target)
    db.flush()
    db.add(AuditLog(actor_id=admin.id, action="user.created", detail={"user_id": target.id, "role": target.role, "ip": _client_ip(request)}))
    db.commit()
    db.refresh(target)
    return target


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    changes = payload.model_dump(exclude_unset=True)
    next_role = changes.get("role", target.role)
    next_active = changes.get("is_active", target.is_active)
    if target.id == admin.id and (next_role != "admin" or next_active is False):
        raise HTTPException(status_code=400, detail="You cannot demote or deactivate your own account")
    if target.role == "admin" and (next_role != "admin" or next_active is False):
        remaining = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True), User.id != target.id)
            .count()
        )
        if remaining == 0:
            raise HTTPException(status_code=400, detail="The last active administrator cannot be removed")
    if "email" in changes:
        email = str(changes["email"]).lower()
        duplicate = (
            db.query(User)
            .filter(func.lower(User.email) == email, User.id != target.id)
            .first()
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="Email is already in use")
        target.email = email
    if "name" in changes:
        target.full_name = changes["name"]
    if "role" in changes:
        target.role = changes["role"]
    if "is_active" in changes:
        target.is_active = changes["is_active"]
    if "password" in changes:
        target.hashed_password = hash_password(changes["password"])
        target.refresh_token_hash = None
    db.add(
        AuditLog(
            actor_id=admin.id,
            action="user.updated",
            detail={"user_id": target.id, "fields": sorted(changes.keys()), "ip": _client_ip(request)},
        )
    )
    db.commit()
    db.refresh(target)
    return target


@router.delete("/users/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if target.role == "admin" and target.is_active:
        remaining = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True), User.id != target.id)
            .count()
        )
        if remaining == 0:
            raise HTTPException(status_code=400, detail="The last active administrator cannot be removed")
    db.add(AuditLog(actor_id=admin.id, action="user.deleted", detail={"user_id": target.id, "email": target.email, "ip": _client_ip(request)}))
    db.query(PredictionRecord).filter(PredictionRecord.user_id == target.id).delete(synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.actor_id == target.id).update({"actor_id": None}, synchronize_session=False)
    db.delete(target)
    db.commit()
    return Response(status_code=204)


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def set_role(
    user_id: int,
    request: Request,
    role: str = Query(pattern="^(user|admin)$"),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and role != "admin":
        raise HTTPException(status_code=400, detail="Cannot demote your own account")
    if target.role == "admin" and target.is_active and role != "admin":
        remaining = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True), User.id != target.id)
            .count()
        )
        if remaining == 0:
            raise HTTPException(status_code=400, detail="The last active administrator cannot be removed")
    target.role = role
    db.add(AuditLog(actor_id=admin.id, action="user.role_changed", detail={"user_id": user_id, "role": role, "ip": _client_ip(request)}))
    db.commit()
    db.refresh(target)
    return target


@router.patch("/users/{user_id}/active")
def set_active(
    user_id: int,
    request: Request,
    is_active: bool = Query(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and not is_active:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account")
    if target.role == "admin" and target.is_active and not is_active:
        remaining = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True), User.id != target.id)
            .count()
        )
        if remaining == 0:
            raise HTTPException(status_code=400, detail="The last active administrator cannot be removed")
    target.is_active = is_active
    db.add(AuditLog(actor_id=admin.id, action="user.active_changed", detail={"user_id": user_id, "active": is_active, "ip": _client_ip(request)}))
    db.commit()
    return {"id": target.id, "is_active": target.is_active}


@router.get("/settings")
def list_settings(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    values = {item.key: item.value for item in db.query(AppSetting).order_by(AppSetting.key).all()}
    return {
        "registrations_allowed": values.get("registrations_allowed", "true").lower() == "true",
        "admin_approval_required": values.get("admin_approval_required", "false").lower() == "true",
        "maintenance_mode": values.get("maintenance_mode", "false").lower() == "true",
    }


@router.put("/settings")
def update_settings(
    payload: SettingsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    values = payload.model_dump()
    for key, value in values.items():
        item = db.get(AppSetting, key)
        if item is None:
            item = AppSetting(key=key, value=str(value).lower())
            db.add(item)
        else:
            item.value = str(value).lower()
    db.add(AuditLog(actor_id=admin.id, action="settings.updated", detail={"keys": sorted(values), "ip": _client_ip(request)}))
    db.commit()
    return values


@router.put("/settings/{key}")
def put_setting(
    key: str,
    payload: SettingRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", key):
        raise HTTPException(status_code=422, detail="Invalid setting key")
    item = db.get(AppSetting, key)
    if item is None:
        item = AppSetting(key=key, value=payload.value)
        db.add(item)
    else:
        item.value = payload.value
    db.add(AuditLog(actor_id=admin.id, action="setting.updated", detail={"key": key, "ip": _client_ip(request)}))
    db.commit()
    return {"key": key, "value": item.value}


@router.get("/content")
def list_content(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    defaults = {
        "about": "This project studies supervised regression for predicting a final Mathematics grade (G3) from historical student records. Its purpose is educational model comparison, not student judgement.",
        "ethics": "Predictions are statistical estimates from historical data. Do not use them to determine grades, placement, support eligibility or a student's ability.",
        "limitations": "The data covers two Portuguese secondary schools and 395 records. Observational associations are not causal; results may not generalise and errors can differ across students or contexts.",
        "future_scope": "Future research could validate on independent cohorts, assess fairness and uncertainty, and consult students and educators before considering any applied use.",
        "project_status": "Dataset loading and initial EDA done; model training and evaluation in progress",
    }
    changed = False
    for key, body in defaults.items():
        if db.get(ContentItem, key) is None:
            db.add(ContentItem(key=key, title=key.replace("_", " ").title(), body=body, is_public=True))
            changed = True
    if changed:
        db.commit()
    items = db.query(ContentItem).order_by(ContentItem.key).all()
    return {item.key: item.body for item in items}


@router.put("/content")
def update_content(
    payload: dict[str, str],
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if len(payload) > 20 or any(len(key) > 120 or len(body) > 50000 for key, body in payload.items()):
        raise HTTPException(status_code=422, detail="Content payload exceeds allowed limits")
    for key, body in payload.items():
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", key):
            raise HTTPException(status_code=422, detail="Invalid content key")
        item = db.get(ContentItem, key)
        if item is None:
            item = ContentItem(key=key, title=key.replace("_", " ").title(), body=body, is_public=True)
            db.add(item)
        else:
            item.body = body
            item.is_public = True
    db.add(AuditLog(actor_id=admin.id, action="content.updated", detail={"keys": sorted(payload), "ip": _client_ip(request)}))
    db.commit()
    return {item.key: item.body for item in db.query(ContentItem).order_by(ContentItem.key).all()}


@router.put("/content/{key}")
def put_content(
    key: str,
    payload: ContentRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", key):
        raise HTTPException(status_code=422, detail="Invalid content key")
    item = db.get(ContentItem, key)
    if item is None:
        item = ContentItem(key=key, title=payload.title, body=payload.body, is_public=payload.is_public)
        db.add(item)
    else:
        item.title = payload.title
        item.body = payload.body
        item.is_public = payload.is_public
    db.add(AuditLog(actor_id=admin.id, action="content.updated", detail={"key": key, "ip": _client_ip(request)}))
    db.commit()
    return {"key": item.key, "title": item.title, "body": item.body, "is_public": item.is_public}


@router.get("/audit")
def audit_logs(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    entries = db.query(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return [
        {
            "id": entry.id,
            "actor_id": entry.actor_id,
            "actor_email": db.get(User, entry.actor_id).email if entry.actor_id and db.get(User, entry.actor_id) else None,
            "action": entry.action,
            "details": entry.detail,
            "ip_address": (entry.detail or {}).get("ip"),
            "created_at": entry.created_at,
        }
        for entry in entries
    ]


@router.get("/audit-log")
def audit_log_alias(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return audit_logs(db=db, _admin=_admin, limit=limit, offset=offset)


@router.get("/overview")
def overview(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    from sqlalchemy import cast, Date, func

    daily = (
        db.query(cast(PredictionRecord.created_at, Date).label("day"), func.count(PredictionRecord.id))
        .group_by("day")
        .order_by("day")
        .limit(30)
        .all()
    )
    metrics_path = Path(settings.reports_dir) / "metrics.json"
    trained_at = None
    settings_values = {
        item.key: item.value
        for item in db.query(AppSetting).filter(
            AppSetting.key.in_(["active_model", "active_experiment"])
        ).all()
    }
    active_model = settings_values.get("active_model", "random_forest")
    active_experiment = settings_values.get("active_experiment", "A")
    project_status = db.get(ContentItem, "project_status")
    if metrics_path.exists():
        import json

        try:
            document = json.loads(metrics_path.read_text(encoding="utf-8"))
            trained_at = document.get("trained_at")
            active_model = document.get("active_model", active_model)
            active_experiment = document.get("active_experiment", active_experiment)
        except (OSError, ValueError):
            pass
    return {
        "total_users": db.query(User).count(),
        "total_predictions": db.query(PredictionRecord).count(),
        "predictions_per_day": [{"date": str(day), "count": count} for day, count in daily],
        "active_model": active_model,
        "active_experiment": active_experiment,
        "last_training_date": trained_at,
        "project_status": project_status.body
        if project_status
        else "Dataset loading and initial EDA done; model training and evaluation in progress",
    }


@router.post("/train", status_code=202)
def start_training(
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if _training["status"] == "running":
        raise HTTPException(status_code=409, detail="Training is already running")
    _training.update(status="running", logs="Training both Experiment A and B models.", started_at=utcnow().isoformat(),
                     finished_at=None, error=None)
    db.add(AuditLog(actor_id=admin.id, action="model.training_started", detail={"ip": _client_ip(request)}))
    db.commit()
    background_tasks.add_task(_run_training, admin.id, _client_ip(request))
    return {"status": "running"}


def _run_training(actor_id: int, ip_address: str | None):
    try:
        from train_model import train

        dataset = Path(os.getenv("STUDENT_DATASET", str(Path(settings.data_dir) / "student-mat.csv")))
        train(dataset, Path(settings.model_dir), Path(settings.reports_dir))
        _training.update(status="completed", logs="Training completed successfully.", finished_at=utcnow().isoformat())
        with SessionLocal() as db:
            status_item = db.get(ContentItem, "project_status")
            initial_status = "Dataset loading and initial EDA done; model training and evaluation in progress"
            if status_item is None:
                status_item = ContentItem(
                    key="project_status",
                    title="Project Status",
                    body="Model training and evaluation completed for Experiments A and B; metrics are available for review",
                    is_public=True,
                )
                db.add(status_item)
            elif status_item.body == initial_status:
                status_item.body = "Model training and evaluation completed for Experiments A and B; metrics are available for review"
            db.add(
                AuditLog(
                    actor_id=actor_id,
                    action="model.training_completed",
                    detail={"ip": ip_address},
                )
            )
            db.commit()
    except Exception as exc:
        _training.update(status="failed", logs=f"Training failed: {exc}", error=str(exc), finished_at=utcnow().isoformat())


@router.get("/train/status")
def training_status(_admin: User = Depends(require_admin)):
    return dict(_training)


@router.post("/models/activate")
def activate_model(
    payload: dict[str, str],
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    experiment = payload.get("experiment")
    model = payload.get("model")
    if experiment not in {"A", "B"} or model not in {
        "baseline", "baseline_mean", "linear_regression", "decision_tree", "random_forest",
        "Baseline", "Linear Regression", "Decision Tree", "Random Forest",
    }:
        raise HTTPException(status_code=422, detail="Invalid model or experiment")
    model = {
        "Baseline": "baseline",
        "Linear Regression": "linear_regression",
        "Decision Tree": "decision_tree",
        "Random Forest": "random_forest",
    }.get(model, model)
    if model == "baseline":
        model = "baseline_mean"
    available = load_models().get(f"experiment_{experiment.lower()}", {})
    if model not in available:
        raise HTTPException(status_code=409, detail="Train this model before activating it")
    key_map = {"active_experiment": experiment, "active_model": model}
    for key, value in key_map.items():
        setting = db.get(AppSetting, key)
        if setting is None:
            db.add(AppSetting(key=key, value=value))
        else:
            setting.value = value
    key_map["ip"] = _client_ip(request)
    db.add(AuditLog(actor_id=admin.id, action="model.activated", detail=key_map))
    db.commit()
    return key_map


@router.get("/models/download")
def download_model(
    experiment: str = Query(pattern="^[AB]$"),
    _admin: User = Depends(require_admin),
):
    path = Path(settings.model_dir) / f"experiment_{experiment.lower()}_models.joblib"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Experiment {experiment} model artifact is not available")
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")
