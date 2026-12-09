import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db.database import get_db
from backend.models.evidence import Evidence
from backend.services import evidence_service
from backend.services.errors import NotFoundError, ServiceValidationError

router = APIRouter(tags=["Evidence"])

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


_EXCLUSIVE_WRITE_FLAG = "xb"


def _dt(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _serialize_evidence(evi: Evidence) -> dict:
    file_url = None
    if getattr(evi, "file_path", None):
        file_url = f"/api/evidence/file/{evi.id}"
    return {
        "evidence_id": evi.id,
        "case_id": evi.case_id,
        "task_id": evi.task_id,
        "uploaded_by": evi.uploaded_by,
        "note": evi.note,
        "file_url": file_url,
        "created_at": _dt(getattr(evi, "uploaded_at", None)),
    }


def _validate_image_bytes(content: bytes, ext: str, mime: Optional[str]) -> None:
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ServiceValidationError(f"Dung lượng file vượt quá giới hạn cho phép (tối đa 5MB)")

    if mime and mime.lower() not in ALLOWED_MIME_TYPES:
        raise ServiceValidationError(f"Định dạng MIME không hợp lệ: {mime}. Chỉ chấp nhận JPG/PNG/WEBP")

    if ext in {".jpg", ".jpeg"}:
        if not content.startswith(b"\xff\xd8\xff"):
            raise ServiceValidationError("Nội dung file không đúng định dạng JPEG/JPG")
    elif ext == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ServiceValidationError("Nội dung file không đúng định dạng PNG")
    elif ext == ".webp":
        if not (content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WEBP"):
            raise ServiceValidationError("Nội dung file không đúng định dạng WEBP")
    else:
        raise ServiceValidationError(f"Phần mở rộng file không được hỗ trợ: {ext}")


def _safe_storage_key(ext: str) -> str:
    """UUID-based relative storage key under the upload root (no user-supplied name)."""
    return f"{uuid.uuid4().hex}{ext}"


def _resolve_safe_candidate(upload_root: Path, raw_path: Path) -> Path:
    """Resolve candidate file path strictly within upload_root; reject traversal/symlinks escaping."""
    if raw_path.is_absolute():
        raise ServiceValidationError("Đường dẫn file bằng chứng không được là đường dẫn tuyệt đối")
    if ".." in raw_path.parts:
        raise ServiceValidationError("Đường dẫn file bằng chứng không được chứa '..'")

    candidate = (upload_root / raw_path).resolve()
    if not candidate.is_relative_to(upload_root.resolve()):
        raise ServiceValidationError("Đường dẫn file bằng chứng nằm ngoài thư mục upload")

    # Reject symlinks that escape the upload root.
    if candidate.is_symlink():
        real = candidate.resolve()
        if not real.is_relative_to(upload_root.resolve()):
            raise ServiceValidationError("File bằng chứng là symlink thoát khỏi thư mục upload")
    return candidate


def _handle_evidence_upload(
    db: Session,
    case_id: str,
    uploaded_by: str,
    task_id: Optional[str] = None,
    note: Optional[str] = None,
    file: Optional[UploadFile] = None,
) -> dict:
    created_file_path: Optional[Path] = None
    relative_file_path: Optional[str] = None

    uploaded_by = (uploaded_by or "").strip()
    if not uploaded_by:
        raise ServiceValidationError("uploaded_by là bắt buộc và không được để trống")

    if task_id:
        task_id = task_id.strip()
        if not task_id:
            task_id = None

    if note:
        note = note.strip()
        if not note:
            note = None

    # Xử lý file nếu có
    has_file = file is not None and getattr(file, "filename", None) and file.filename.strip() != ""
    if has_file:
        raw_filename = file.filename.strip()
        ext = Path(raw_filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ServiceValidationError(
                f"Định dạng file {ext} không được hỗ trợ. Chỉ chấp nhận .jpg, .jpeg, .png, .webp"
            )

        content = file.file.read(MAX_FILE_SIZE_BYTES + 1)
        _validate_image_bytes(content, ext, file.content_type)

        upload_dir_path = Path(settings.upload_dir)
        upload_dir_path.mkdir(parents=True, exist_ok=True)

        safe_filename = _safe_storage_key(ext)
        target_path = upload_dir_path / safe_filename
        with target_path.open(_EXCLUSIVE_WRITE_FLAG) as handle:
            try:
                handle.write(content)
            except Exception:
                handle.close()
                target_path.unlink(missing_ok=True)
                raise
        created_file_path = target_path
        relative_file_path = safe_filename

    if not relative_file_path and not note:
        raise ServiceValidationError("Phải có ít nhất một trong file_path hoặc note không rỗng")

    try:
        result = evidence_service.record_field_update(
            db,
            case_id=case_id,
            uploaded_by=uploaded_by,
            task_id=task_id,
            file_path=relative_file_path,
            note=note,
        )
        db.commit()
        db.refresh(result["evidence"])
        db.refresh(result["event"])
    except Exception:
        db.rollback()
        if created_file_path and created_file_path.exists():
            try:
                created_file_path.unlink()
            except OSError:
                pass
        raise

    return {
        "success": True,
        "data": _serialize_evidence(result["evidence"]),
        "warnings": [],
    }


@router.post("/api/cases/{case_id}/evidence", status_code=status.HTTP_201_CREATED)
def create_case_evidence(
    case_id: str,
    uploaded_by: str = Form(...),
    task_id: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    return _handle_evidence_upload(
        db=db,
        case_id=case_id,
        uploaded_by=uploaded_by,
        task_id=task_id,
        note=note,
        file=file,
    )


@router.post("/api/evidence", status_code=status.HTTP_201_CREATED)
def create_evidence_legacy(
    case_id: str = Form(...),
    uploaded_by: str = Form(...),
    task_id: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    return _handle_evidence_upload(
        db=db,
        case_id=case_id,
        uploaded_by=uploaded_by,
        task_id=task_id,
        note=note,
        file=file,
    )


@router.get("/api/cases/{case_id}/evidence")
def list_case_evidence(
    case_id: str,
    task_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    evidences = evidence_service.list_case_evidence(
        db,
        case_id=case_id,
        task_id=task_id,
        limit=limit,
        offset=offset,
    )
    items = [_serialize_evidence(e) for e in evidences]
    return {
        "success": True,
        "data": {
            "items": items,
            "total": len(items),
        },
        "warnings": [],
    }


@router.get("/api/evidence/file/{evidence_id}")
def get_evidence_file(evidence_id: str, db: Session = Depends(get_db)):
    evidence = evidence_service.get_evidence(db, evidence_id)
    if evidence is None or not evidence.file_path:
        raise NotFoundError("Không tìm thấy file bằng chứng")

    upload_root = Path(settings.upload_dir).resolve()
    raw_path = Path(evidence.file_path)

    # The stored relative path may include the upload_dir prefix (e.g.
    # "test_uploads/<uuid>.jpg"). Strip it so we join against upload_root once.
    try:
        raw_path = raw_path.relative_to(Path(settings.upload_dir))
    except ValueError:
        pass

    candidate = _resolve_safe_candidate(upload_root, raw_path)

    if not candidate.is_relative_to(upload_root):
        raise ServiceValidationError("Đường dẫn file bằng chứng không hợp lệ")

    if not candidate.exists() or not candidate.is_file():
        raise NotFoundError("File bằng chứng không tồn tại trên hệ thống lưu trữ")

    return FileResponse(path=candidate)
