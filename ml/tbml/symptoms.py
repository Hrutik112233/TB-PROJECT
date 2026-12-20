"""Symptom pipeline: validate, encode and normalise the questionnaire (FR-11)."""

import numpy as np


class SymptomValidationError(ValueError):
    pass


def validate_answers(answers: dict, schema: dict) -> None:
    """Type and range checks. Missing keys are allowed (partial answers)."""
    known = {f["key"]: f for f in schema["fields"]}
    unknown_keys = set(answers) - set(known)
    if unknown_keys:
        raise SymptomValidationError(f"unknown symptom keys: {sorted(unknown_keys)}")
    for key, value in answers.items():
        if value is None:
            continue
        field = known[key]
        if field["kind"] == "bool":
            if not isinstance(value, bool):
                raise SymptomValidationError(f"{key} must be true/false")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SymptomValidationError(f"{key} must be a number")
            if not field["min"] <= value <= field["max"]:
                raise SymptomValidationError(f"{key} out of range")


def encode(answers: dict, schema: dict) -> tuple[list[str], np.ndarray]:
    """Encode answers into a fixed-order vector.

    Each field yields two features: its value (scaled to [0, 1]) and an
    'unknown' indicator. Unknown values are never silently imputed as false (SPEC §5.3).
    Conditional fields that do not apply yield zeros for both features.
    """
    names: list[str] = []
    values: list[float] = []
    for field in schema["fields"]:
        key = field["key"]
        names += [key, f"{key}__unknown"]

        condition = field.get("applies_when")
        if condition and any(answers.get(k) != v for k, v in condition.items()):
            values += [0.0, 0.0]
            continue

        raw = answers.get(key)
        if raw is None:
            values += [0.0, 1.0]
        elif field["kind"] == "bool":
            values += [1.0 if raw else 0.0, 0.0]
        else:
            values += [float(raw) / field["max"], 0.0]
    return names, np.array(values, dtype=float)


def is_complete(answers: dict, schema: dict) -> bool:
    """True when every applicable field has a value."""
    for field in schema["fields"]:
        condition = field.get("applies_when")
        if condition and any(answers.get(k) != v for k, v in condition.items()):
            continue
        if answers.get(field["key"]) is None:
            return False
    return True
