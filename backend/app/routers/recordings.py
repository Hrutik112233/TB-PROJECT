import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..config import Settings
from ..deps import client_ip, get_current_user, get_db, get_ml, get_settings, get_store, load_encounter
from ..models import Encounter, Recording, User, new_id
from ..schemas import recording_out
from ..services.ml_client import MLClient, MLUnavailable
from ..services.processing import check_recording_quality
from ..services.storage import LocalObjectStore

router = APIRouter(tags=["recordings"])


@router.post("/encounters/{encounter_id}/recordings", status_code=201)
async def upload_recording(
    encounter_id: str,
    request: Request,
    file: UploadFile = File(...),
    source: str = Form(default="upload"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    ml: MLClient = Depends(get_ml),
    store: LocalObjectStore = Depends(get_store),
):
    enc: Encounter = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    if enc.status != C.DRAFT:
        raise HTTPException(409, "encounter is locked after submission")
    if source not in ("browser", "upload"):
        raise HTTPException(422, "source must be 'browser' or 'upload'")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in C.ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(422, f"unsupported audio type; allowed: {', '.join(C.ALLOWED_AUDIO_EXTENSIONS)}")

    limit = settings.audio_max_mb * 1024 * 1024
    data = await file.read(limit + 1)  # never buffer more than one byte past the limit
    if len(data) == 0:
        raise HTTPException(422, "empty file")
    if len(data) > limit:
        raise HTTPException(413, f"file exceeds {settings.audio_max_mb} MB")

    count = db.scalar(select(func.count(Recording.id)).where(
        Recording.encounter_id == enc.id, Recording.purged_at.is_(None)))
    if count >= settings.max_recordings:
        raise HTTPException(409, f"maximum of {settings.max_recordings} recordings reached")
    next_seq = (db.scalar(select(func.max(Recording.seq)).where(Recording.encounter_id == enc.id)) or 0) + 1

    rec_id = new_id()  # assigned up front: the object key needs it before the row is flushed
    rec = Recording(
        id=rec_id,
        encounter_id=enc.id,
        seq=next_seq,
        source=source,
        object_key=f"encounters/{enc.id}/{rec_id}{ext}",
        original_filename=(file.filename or "")[:255],
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    db.add(rec)
    db.flush()
    store.put(rec.object_key, data)  # store first: a failed check must never lose the original (SPEC §5.1)

    try:
        check_recording_quality(db, ml, store, rec)
    except MLUnavailable:
        pass  # stays pending; checked on submit or by the worker

    record(db, action="recording.upload", object_type="recording", object_id=rec.id, actor=user,
           ip_address=client_ip(request), details={"encounter_id": enc.id, "seq": next_seq,
                                                   "quality_status": rec.quality_status})
    db.commit()
    return recording_out(rec)


@router.delete("/recordings/{recording_id}", status_code=204)
def delete_recording(recording_id: str, request: Request,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db),
                     store: LocalObjectStore = Depends(get_store)):
    rec = db.get(Recording, recording_id)
    if rec is None:
        raise HTTPException(404, "recording not found")
    enc = load_encounter(db, user, rec.encounter_id, allow_roles=(C.HEALTH_WORKER,))
    if enc.status != C.DRAFT:
        raise HTTPException(409, "encounter is locked after submission")
    store.delete(rec.object_key)
    db.delete(rec)
    record(db, action="recording.delete", object_type="recording", object_id=recording_id, actor=user,
           ip_address=client_ip(request), details={"encounter_id": enc.id})
    db.commit()


@router.get("/recordings/{recording_id}/audio")
def get_audio(recording_id: str, request: Request,
              user: User = Depends(get_current_user), db: Session = Depends(get_db),
              store: LocalObjectStore = Depends(get_store)):
    rec = db.get(Recording, recording_id)
    if rec is None or rec.purged_at is not None:
        raise HTTPException(404, "recording not found")
    load_encounter(db, user, rec.encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    # Audio is served through the API with auth and an audit row, not a public URL (SPEC §4.1).
    record(db, action="recording.play", object_type="recording", object_id=rec.id, actor=user,
           ip_address=client_ip(request), details={"encounter_id": rec.encounter_id})
    db.commit()
    media = "audio/wav" if rec.object_key.endswith(".wav") else "application/octet-stream"
    return Response(content=store.get(rec.object_key), media_type=media,
                    headers={"Cache-Control": "private, no-store"})
