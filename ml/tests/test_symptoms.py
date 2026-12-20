import pytest

from tbml import symptoms
from tbml.config import load_config

SCHEMA = load_config()["symptoms"]
FULL = {
    "cough_duration_weeks": 6,
    "fever": True,
    "fever_duration_days": 10,
    "night_sweats": False,
    "weight_loss": True,
    "chest_pain": False,
    "fatigue": True,
}


def test_encoding_has_fixed_length_and_order():
    names, vec = symptoms.encode(FULL, SCHEMA)
    assert len(names) == len(vec) == 2 * len(SCHEMA["fields"])
    assert names[0] == "cough_duration_weeks"
    assert vec[0] == pytest.approx(6 / 52)


def test_missing_values_are_unknown_not_false():
    answers = dict(FULL)
    del answers["night_sweats"]
    names, vec = symptoms.encode(answers, SCHEMA)
    i = names.index("night_sweats")
    assert vec[i] == 0.0
    assert vec[i + 1] == 1.0  # unknown indicator set


def test_conditional_field_zero_when_not_applicable():
    answers = dict(FULL, fever=False, fever_duration_days=None)
    names, vec = symptoms.encode(answers, SCHEMA)
    i = names.index("fever_duration_days")
    assert vec[i] == 0.0 and vec[i + 1] == 0.0


def test_completeness_depends_on_conditional_fields():
    assert symptoms.is_complete(FULL, SCHEMA)
    assert not symptoms.is_complete(dict(FULL, fever_duration_days=None), SCHEMA)
    assert symptoms.is_complete(dict(FULL, fever=False, fever_duration_days=None), SCHEMA)


def test_validation_rejects_bad_types_and_ranges():
    with pytest.raises(symptoms.SymptomValidationError):
        symptoms.validate_answers({"fever": "yes"}, SCHEMA)
    with pytest.raises(symptoms.SymptomValidationError):
        symptoms.validate_answers({"cough_duration_weeks": 999}, SCHEMA)
    with pytest.raises(symptoms.SymptomValidationError):
        symptoms.validate_answers({"not_a_field": 1}, SCHEMA)


def test_validation_accepts_partial_and_null_values():
    symptoms.validate_answers({"fever": None, "cough_duration_weeks": 3}, SCHEMA)
