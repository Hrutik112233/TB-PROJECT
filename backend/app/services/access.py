"""Who may see which encounter (SPEC §3). Single source of truth for scope rules."""

from sqlalchemy.orm import Session

from .. import constants as C
from ..errors import Forbidden, NotFound
from ..models import Encounter, User


def site_scope(user: User) -> str | None:
    """None means all sites (researcher); otherwise the user's own site id."""
    return None if user.role == C.RESEARCHER else user.site_id


def in_scope(user: User, enc: Encounter) -> bool:
    if user.role == C.HEALTH_WORKER:
        return enc.created_by == user.id and enc.site_id == user.site_id
    if user.role in (C.CLINICIAN, C.ADMIN):
        return enc.site_id == user.site_id
    return False  # researchers use the de-identified list only


def load_encounter(db: Session, user: User, encounter_id: str, *, allow_roles: tuple[str, ...] = ()) -> Encounter:
    """Return an encounter the user may act on.

    Out-of-scope and missing encounters both raise NotFound, so IDs cannot be probed.
    A visible encounter whose role is not in `allow_roles` raises Forbidden.
    """
    enc = db.get(Encounter, encounter_id)
    if enc is None or enc.deleted_at is not None or not in_scope(user, enc):
        raise NotFound("encounter not found")
    if allow_roles and user.role not in allow_roles:
        raise Forbidden()
    return enc
