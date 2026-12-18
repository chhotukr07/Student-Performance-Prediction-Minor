from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.dependencies import require_admin
from backend.app.models import AuditLog, DatasetUpload, User
from backend.app.services import assess_dataset, store_dataset

router = APIRouter(prefix="/api/admin", tags=["admin datasets"])


@router.post("/dataset/upload", status_code=201)
async def upload_dataset(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    original_name = Path(file.filename or "").name
    if Path(original_name).suffix.lower() != ".csv":
        raise HTTPException(status_code=415, detail="Only CSV uploads are supported")
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Upload exceeds the configured size limit")
    try:
        frame, quality = assess_dataset(raw, settings.max_dataset_rows)
        if not quality["trainable"]:
            raise HTTPException(
                status_code=422,
                detail={"message": "Dataset failed schema or data-quality validation", "quality": quality},
            )
        stored_name = store_dataset(raw)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record = DatasetUpload(
        stored_name=stored_name,
        original_name=original_name[:255],
        row_count=len(frame),
        column_count=len(frame.columns),
        quality=quality,
        uploaded_by=admin.id,
    )
    db.add(record)
    db.add(AuditLog(actor_id=admin.id, action="dataset.uploaded", detail={"dataset_id": stored_name, "ip": request.client.host if request.client else None}))
    db.commit()
    db.refresh(record)
    return {"id": record.id, "filename": record.original_name, "quality": quality, "created_at": record.created_at}


@router.get("/datasets")
def list_datasets(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    records = db.query(DatasetUpload).order_by(DatasetUpload.created_at.desc()).limit(100).all()
    return [
        {"id": item.id, "filename": item.original_name, "row_count": item.row_count,
         "column_count": item.column_count, "quality": item.quality, "created_at": item.created_at}
        for item in records
    ]


@router.get("/dataset/quality")
def dataset_quality(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    upload = db.query(DatasetUpload).order_by(DatasetUpload.created_at.desc()).first()
    if upload is None:
        candidate = Path(settings.data_dir) / "student-mat.csv"
        if not candidate.is_file():
            return {"available": False, "reason": "No dataset has been uploaded or placed in the data directory"}
        try:
            frame, report = assess_dataset(candidate.read_bytes(), settings.max_dataset_rows)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        report["available"] = True
        return report
    result = dict(upload.quality)
    result["available"] = True
    result["filename"] = upload.original_name
    return result
