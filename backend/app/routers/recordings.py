from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import constants as C
from ..config import Settings
from ..deps import client_ip, get_current_user, get_db, get_recording_service, get_settings
from ..errors import NotFound
from ..models import Encounter, Recording, User
from ..schemas import recording_out
from ..services.access import load_encounter
from ..services.recordings import RecordingService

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
    svc: RecordingService = Depends(get_recording_service),
):
    enc: Encounter = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    # Read one byte past the limit so an oversized file is detected without being buffered whole.
    data = await file.read(settings.audio_max_mb * 1024 * 1024 + 1)
    rec = svc.upload(user, enc, filename=file.filename or "", data=data, source=source, ip=client_ip(request))
    return recording_out(rec)


@router.delete("/recordings/{recording_id}", status_code=204)
def delete_recording(recording_id: str, request: Request, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db), svc: RecordingService = Depends(get_recording_service)):
    rec = db.get(Recording, recording_id)
    if rec is None:
        raise NotFound("recording not found")
    svc.delete(user, rec, client_ip(request))


@router.get("/recordings/{recording_id}/audio")
def get_audio(recording_id: str, request: Request, user: User = Depends(get_current_user),
              db: Session = Depends(get_db), svc: RecordingService = Depends(get_recording_service)):
    rec = db.get(Recording, recording_id)
    if rec is None or rec.purged_at is not None:
        raise NotFound("recording not found")
    data = svc.playable_audio(user, rec, client_ip(request))
    media = "audio/wav" if rec.object_key.endswith(".wav") else "application/octet-stream"
    return Response(content=data, media_type=media, headers={"Cache-Control": "private, no-store"})
