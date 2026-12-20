"""Symptom validation and completeness on the backend.

Mirrors ml/tbml/symptoms.py. The schema itself is read from the shared config file
(SPEC §5.3), so field definitions live in one place.
"""

import json
from functools import lru_cache
from pathlib import Path

from .config import Settings


class SymptomError(ValueError):
    pass


@lru_cache(maxsize=1)
def load_schema(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))["symptoms"]


def schema_for(settings: Settings) -> dict:
    return load_schema(settings.symptom_schema_path)


def _applies(field: dict, answers: dict) -> bool:
    condition = field.get("applies_when")
    return not condition or all(answers.get(k) == v for k, v in condition.items())


def validate(answers: dict, schema: dict) -> None:
    known = {f["key"]: f for f in schema["fields"]}
    extra = set(answers) - set(known)
    if extra:
        raise SymptomError(f"unknown symptom keys: {sorted(extra)}")
    for key, value in answers.items():
        if value is None:
            continue
        field = known[key]
        if field["kind"] == "bool":
            if not isinstance(value, bool):
                raise SymptomError(f"{key} must be true or false")
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SymptomError(f"{key} must be a number")
        elif not field["min"] <= value <= field["max"]:
            raise SymptomError(f"{key} must be between {field['min']} and {field['max']}")


def is_complete(answers: dict, schema: dict) -> bool:
    return all(answers.get(f["key"]) is not None for f in schema["fields"] if _applies(f, answers))
