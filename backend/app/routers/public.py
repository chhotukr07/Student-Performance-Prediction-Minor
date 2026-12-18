from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models import AppSetting, ContentItem, DatasetUpload
from backend.app.services import dataset_eda, metrics_document, read_stored_dataset

router = APIRouter(prefix="/api", tags=["public"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    document = metrics_document()
    if not document:
        return {"available": False, "reason": "No trained model metrics are available"}
    result = dict(document)
    active = {item.key: item.value for item in db.query(AppSetting).filter(
        AppSetting.key.in_(["active_model", "active_experiment"])
    ).all()}
    result["active_model"] = active.get("active_model", "random_forest")
    result["active_experiment"] = active.get("active_experiment", "A")
    return result


@router.get("/eda")
def eda(db: Session = Depends(get_db)):
    uploaded = db.query(DatasetUpload).order_by(DatasetUpload.created_at.desc()).first()
    try:
        if uploaded:
            frame = read_stored_dataset(uploaded.stored_name)
        else:
            candidate = Path(settings.data_dir) / "student-mat.csv"
            if not candidate.is_file():
                return {"available": False, "reason": "No dataset has been uploaded"}
            import pandas as pd

            frame = pd.read_csv(candidate, sep=";")
        return dataset_eda(frame)
    except (OSError, ValueError):
        return {"available": False, "reason": "The dataset is unavailable"}


@router.get("/dataset/preview")
def dataset_preview(
    q: str = "",
    page: int = 1,
    page_size: int = 10,
    db: Session = Depends(get_db),
):
    if page < 1 or page_size < 1 or page_size > 100:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Invalid pagination")
    uploaded = db.query(DatasetUpload).order_by(DatasetUpload.created_at.desc()).first()
    try:
        if uploaded:
            frame = read_stored_dataset(uploaded.stored_name)
        else:
            candidate = Path(settings.data_dir) / "student-mat.csv"
            if not candidate.is_file():
                return {"available": False, "columns": [], "rows": [], "total": 0}
            import pandas as pd

            frame = pd.read_csv(candidate, sep=";")
    except (OSError, ValueError):
        return {"available": False, "columns": [], "rows": [], "total": 0}
    filtered = frame
    if q.strip():
        term = q.strip().casefold()
        mask = frame.astype(str).apply(lambda col: col.str.casefold().str.contains(term, regex=False)).any(axis=1)
        filtered = frame[mask]
    start = (page - 1) * page_size
    rows = filtered.iloc[start : start + page_size].where(filtered.notna(), None).to_dict(orient="records")
    return {
        "available": True,
        "columns": [str(column) for column in frame.columns],
        "rows": rows,
        "total": int(len(filtered)),
        "page": page,
        "page_size": page_size,
    }


@router.get("/content")
def public_content(db: Session = Depends(get_db)):
    records = db.query(ContentItem).filter(ContentItem.is_public.is_(True)).order_by(ContentItem.key).all()
    return [{"key": item.key, "title": item.title, "body": item.body} for item in records]


@router.get("/site-settings")
def site_settings(db: Session = Depends(get_db)):
    records = {item.key: item.value for item in db.query(AppSetting).all()}
    status_content = db.get(ContentItem, "project_status")
    return {
        "maintenance_mode": records.get("maintenance_mode", "false").lower() == "true",
        "registrations_allowed": settings.allow_registration
        and records.get("registrations_allowed", "true").lower() == "true",
        "project_status": (
            status_content.body
            if status_content
            else "Dataset loading and initial EDA done; model training and evaluation in progress"
        ),
    }
