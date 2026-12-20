"""Model version bookkeeping: sync what the ML service serves, and activation (SPEC §8.4)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record
from ..errors import Conflict, NotFound, ServiceUnavailable
from ..models import ModelVersion, User
from ..ports import InferenceService
from ..services.ml_client import MLUnavailable


def sync_model_version(db: Session, info: dict) -> ModelVersion:
    """Record the model the ML service reported, keyed by artifact hash."""
    mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_hash == info["artifact_hash"]))
    if mv is None:
        mv = ModelVersion(
            version=info["version"],
            artifact_hash=info["artifact_hash"],
            is_placeholder=info["is_placeholder"],
            config_snapshot={"thresholds": info["thresholds"], "fusion_weights": info["fusion_weights"]},
            metrics=info.get("metrics", {}),
            status="candidate",
        )
        db.add(mv)
    if db.scalar(select(ModelVersion.id).where(ModelVersion.status == "active")) is None:
        mv.status = "active"
    db.flush()
    return mv


def activate(db: Session, ml: InferenceService, actor: User, model_id: str, ip: str | None) -> ModelVersion:
    target = db.get(ModelVersion, model_id)
    if target is None:
        raise NotFound("model version not found")
    try:
        loaded = ml.model_info()
    except MLUnavailable as exc:
        raise ServiceUnavailable("ML service unavailable") from exc
    if loaded["artifact_hash"] != target.artifact_hash:
        # Activation records intent; the ML service must actually serve this artifact.
        raise Conflict("ML service has a different model loaded; deploy this artifact first")

    for mv in db.scalars(select(ModelVersion)).all():
        if mv.id == target.id:
            mv.status = "active"
        elif mv.status == "active":
            mv.status = "retired"
    record(db, action="model.activate", object_type="model_version", object_id=target.id, actor=actor,
           ip_address=ip, model_version_id=target.id, details={"version": target.version})
    db.commit()
    return target
