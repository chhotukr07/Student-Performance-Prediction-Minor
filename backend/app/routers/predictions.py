import csv
import io

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies import get_current_user, require_admin
from backend.app.models import AuditLog, PredictionRecord, User
from backend.app.schemas import PredictionRequest, PredictionResponse
from backend.app.services import load_models, normalize_prediction_features_for_model

router = APIRouter(prefix="/api", tags=["predictions"])


@router.post("/predict", response_model=PredictionResponse, status_code=201)
def predict(
    payload: PredictionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    model_sets = load_models()
    experiment_models = model_sets.get(f"experiment_{payload.experiment.lower()}", {})
    model = experiment_models.get(payload.model_name)
    if model is None:
        raise HTTPException(status_code=503, detail="Requested trained model is unavailable")
    try:
        features = normalize_prediction_features_for_model(payload.features, model)
        predicted = float(model.predict(pd.DataFrame([features]))[0])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    predicted = max(0.0, min(20.0, predicted))
    record = PredictionRecord(
        user_id=user.id,
        model_name=payload.model_name,
        experiment=payload.experiment,
        input_data=features,
        predicted_grade=predicted,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/me/predictions", response_model=list[PredictionResponse])
def history(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 100,
    offset: int = 0,
):
    if limit < 1 or limit > 500 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    return (
        db.query(PredictionRecord)
        .filter(PredictionRecord.user_id == user.id)
        .order_by(PredictionRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.delete("/me/predictions/{prediction_id}", status_code=204)
def delete_own_prediction(
    prediction_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = (
        db.query(PredictionRecord)
        .filter(PredictionRecord.id == prediction_id, PredictionRecord.user_id == user.id)
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Prediction not found")
    db.add(AuditLog(actor_id=user.id, action="prediction.deleted", detail={"prediction_id": prediction_id, "ip": request.client.host if request.client else None}))
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.get("/me/predictions/export")
def export_history(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    records = (
        db.query(PredictionRecord)
        .filter(PredictionRecord.user_id == user.id)
        .order_by(PredictionRecord.created_at.desc())
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "created_at", "experiment", "model", "predicted_grade", "input_data"])
    for record in records:
        writer.writerow(
            [
                record.id,
                record.created_at.isoformat(),
                record.experiment,
                record.model_name,
                record.predicted_grade,
                record.input_data,
            ]
        )
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="prediction-history.csv"'},
    )


@router.get("/admin/predictions")
def all_predictions(
    user_id: int | None = None,
    model: str | None = None,
    experiment: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
    limit: int = 500,
    offset: int = 0,
):
    from datetime import date

    query = db.query(PredictionRecord).join(User, PredictionRecord.user_id == User.id)
    if user_id is not None:
        query = query.filter(PredictionRecord.user_id == user_id)
    if model:
        query = query.filter(PredictionRecord.model_name == model)
    if experiment:
        query = query.filter(PredictionRecord.experiment == experiment)
    try:
        if date_from:
            query = query.filter(PredictionRecord.created_at >= date.fromisoformat(date_from))
        if date_to:
            query = query.filter(PredictionRecord.created_at < date.fromisoformat(date_to).fromordinal(
                date.fromisoformat(date_to).toordinal() + 1
            ))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Dates must use ISO YYYY-MM-DD format") from exc
    rows = query.order_by(PredictionRecord.created_at.desc()).offset(offset).limit(min(limit, 500)).all()
    return [
        {
            "id": item.id,
            "user_id": item.user_id,
            "user_email": item.user.email,
            "user_name": item.user.full_name,
            "created_at": item.created_at,
            "experiment": item.experiment,
            "model": item.model_name,
            "features": item.input_data,
            "prediction": item.predicted_grade,
        }
        for item in rows
    ]


@router.delete("/admin/predictions/{prediction_id}", status_code=204)
def admin_delete_prediction(
    prediction_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    record = db.get(PredictionRecord, prediction_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Prediction not found")
    db.add(AuditLog(actor_id=admin.id, action="prediction.deleted", detail={"prediction_id": prediction_id, "ip": request.client.host if request.client else None}))
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/predictions/export")
def export_all_predictions(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    records = db.query(PredictionRecord).order_by(PredictionRecord.created_at.desc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "user_id", "created_at", "experiment", "model", "prediction", "features"])
    for record in records:
        writer.writerow(
            [
                record.id,
                record.user_id,
                record.created_at.isoformat(),
                record.experiment,
                record.model_name,
                record.predicted_grade,
                record.input_data,
            ]
        )
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="all-predictions.csv"'},
    )
