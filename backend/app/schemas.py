"""Request bodies and response serializers. Responses never include storage keys,
password hashes, or raw refresh tokens."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

from . import constants as C
from .models import Encounter, ModelVersion, Recording, Referral, Result, Review, User


# ---- request bodies -------------------------------------------------------

class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    full_name: str = Field(min_length=2, max_length=200)
    site_code: str = Field(min_length=2, max_length=32)


class UserCreateIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    full_name: str = Field(default="", max_length=200)
    role: Literal["health_worker", "clinician", "admin", "researcher"]


class UserUpdateIn(BaseModel):
    role: Literal["health_worker", "clinician", "admin", "researcher"] | None = None
    active: bool | None = None


class EncounterCreateIn(BaseModel):
    patient_pseudo_id: str = Field(min_length=4, max_length=64)
    age_years: int = Field(ge=0, le=120)
    sex: Literal["female", "male", "other", "unknown"]
    encounter_date: date | None = None


class EncounterUpdateIn(BaseModel):
    patient_pseudo_id: str | None = Field(default=None, min_length=4, max_length=64)
    age_years: int | None = Field(default=None, ge=0, le=120)
    sex: Literal["female", "male", "other", "unknown"] | None = None
    encounter_date: date | None = None


class SymptomsIn(BaseModel):
    answers: dict[str, Any]


class ReferralIn(BaseModel):
    status: Literal["referred", "declined", "completed"]
    test_type: Literal["sputum_smear", "genexpert", "chest_xray", "other"] | None = None
    test_type_other: str | None = Field(default=None, max_length=200)


class ReviewIn(BaseModel):
    decision: Literal["CONFIRM", "OVERRIDE"]
    new_recommendation: Literal["NO_REFERRAL", "REFER_CONFIRMATORY", "REVIEW_REQUIRED"] | None = None
    note: str | None = Field(default=None, max_length=2000)


# ---- serializers ----------------------------------------------------------

def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "site_id": u.site_id,
        "active": u.active,
    }


def encounter_out(e: Encounter) -> dict:
    return {
        "id": e.id,
        "site_id": e.site_id,
        "patient_pseudo_id": e.patient_pseudo_id,
        "age_years": e.age_years,
        "sex": e.sex,
        "encounter_date": e.encounter_date.isoformat(),
        "status": e.status,
        "last_error": e.last_error,
        "latest_result_id": e.latest_result_id,
        "created_at": e.created_at.isoformat(),
    }


def deidentified_encounter_out(e: Encounter, result: Result | None, referral: Referral | None) -> dict:
    """Researcher view: no IDs, no age or sex (SPEC §3)."""
    return {
        "encounter_date": e.encounter_date.isoformat(),
        "site_id": e.site_id,
        "status": e.status,
        "risk_category": result.risk_category if result else None,
        "confidence_band": result.confidence_band if result else None,
        "referral_status": referral.status if referral else None,
    }


def recording_out(r: Recording) -> dict:
    return {
        "id": r.id,
        "seq": r.seq,
        "source": r.source,
        "size_bytes": r.size_bytes,
        "quality_status": r.quality_status,
        "quality": r.quality,
        "purged": r.purged_at is not None,
    }


def result_out(r: Result, mv: ModelVersion) -> dict:
    return {
        "id": r.id,
        "risk_probability": r.risk_probability,
        "risk_score": r.risk_score,
        "risk_category": r.risk_category,
        "confidence_band": r.confidence_band,
        "confidence_reasons": r.confidence_reasons,
        "factors": r.factors,
        "recommendation": r.recommendation,
        "model": {
            "version": mv.version,
            "is_placeholder": mv.is_placeholder,
            "artifact_hash": mv.artifact_hash,
        },
        "disclaimer": C.DISCLAIMER,
        "created_at": r.created_at.isoformat(),
    }


def referral_out(ref: Referral) -> dict:
    return {
        "id": ref.id,
        "status": ref.status,
        "test_type": ref.test_type,
        "test_type_other": ref.test_type_other,
        "referred_at": ref.referred_at.isoformat() if ref.referred_at else None,
        "completed_at": ref.completed_at.isoformat() if ref.completed_at else None,
    }


def review_out(rv: Review) -> dict:
    return {
        "id": rv.id,
        "decision": rv.decision,
        "original_recommendation": rv.original_recommendation,
        "new_recommendation": rv.new_recommendation,
        "note": rv.note,
        "created_at": rv.created_at.isoformat(),
    }


def model_out(mv: ModelVersion) -> dict:
    return {
        "id": mv.id,
        "version": mv.version,
        "artifact_hash": mv.artifact_hash,
        "is_placeholder": mv.is_placeholder,
        "status": mv.status,
        "metrics": mv.metrics,
        "created_at": mv.created_at.isoformat(),
    }
