"""Interfaces the services depend on. Concrete adapters (HTTP client, filesystem, S3)
implement these, so services never import them directly (dependency inversion)."""

from typing import Protocol


class InferenceService(Protocol):
    def model_info(self) -> dict: ...

    def quality(self, data: bytes, filename: str) -> dict: ...

    def predict(self, payload: dict) -> dict: ...


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...
