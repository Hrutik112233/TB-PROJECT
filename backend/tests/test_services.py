"""Unit tests for service-layer rules that do not need HTTP or a database.

These exercise the business logic directly, which the extraction from routers made possible.
"""

from types import SimpleNamespace

import pytest

from app import constants as C
from app.config import Settings
from app.errors import AppError, Conflict, Forbidden, NotFound, TooLarge, Unprocessable
from app.services import reporting
from app.services.access import in_scope
from app.services.processing import schedule_retry
from app.services.workflow import REFERRAL_TRANSITIONS


def _user(role, site="A", uid="u1"):
    return SimpleNamespace(id=uid, role=role, site_id=site)


def _enc(site="A", created_by="u1"):
    return SimpleNamespace(site_id=site, created_by=created_by)


@pytest.mark.parametrize("role, site, created_by, expected", [
    (C.HEALTH_WORKER, "A", "u1", True),       # own encounter at own site
    (C.HEALTH_WORKER, "A", "other", False),   # another worker's encounter
    (C.CLINICIAN, "A", "other", True),        # clinicians see the whole site
    (C.CLINICIAN, "B", "u1", False),          # but not other sites
    (C.ADMIN, "A", "other", True),
    (C.RESEARCHER, "A", "u1", False),         # researchers never see encounter objects
])
def test_scope_rules(role, site, created_by, expected):
    assert in_scope(_user(role, site=site), _enc(site="A", created_by=created_by)) is expected


def test_domain_errors_carry_http_status_without_a_web_framework():
    assert NotFound().status_code == 404
    assert Forbidden().status_code == 403
    assert Conflict().status_code == 409
    assert Unprocessable().status_code == 422
    assert TooLarge().status_code == 413
    assert issubclass(NotFound, AppError)


def test_referral_state_machine_is_terminal_at_completed():
    assert C.REFERRAL_COMPLETED not in REFERRAL_TRANSITIONS
    assert REFERRAL_TRANSITIONS[C.REFERRAL_DECLINED] == {C.REFERRAL_REFERRED}


def test_aggregate_of_no_encounters_is_all_zero_and_touches_no_database():
    metrics = reporting.aggregate(db=None, encounters=[])
    assert metrics["encounters_created"] == 0
    assert metrics["referral_rate"] is None
    assert metrics["median_seconds_to_result"] is None


def test_retry_schedule_moves_to_queued_then_failed():
    settings = Settings(ml_retry_max=3, ml_retry_base_s=2.0, ml_retry_cap_s=60.0)
    enc = SimpleNamespace(attempts=0, status=C.SUBMITTED, last_error=None, next_attempt_at=None, id="e1")

    schedule_retry(enc, settings, "down")
    assert enc.status == C.QUEUED and enc.attempts == 1 and enc.next_attempt_at is not None

    schedule_retry(enc, settings, "down")
    assert enc.status == C.QUEUED and enc.attempts == 2

    schedule_retry(enc, settings, "down")  # third attempt reaches ml_retry_max
    assert enc.status == C.FAILED and enc.next_attempt_at is None
    assert enc.last_error == "down"


def test_retry_error_text_is_truncated():
    settings = Settings(ml_retry_max=5)
    enc = SimpleNamespace(attempts=0, status=C.SUBMITTED, last_error=None, next_attempt_at=None, id="e1")
    schedule_retry(enc, settings, "x" * 5000)
    assert len(enc.last_error) == 1000
