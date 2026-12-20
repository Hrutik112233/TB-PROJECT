"""HTTP client for the ML inference service (SPEC §8)."""

import httpx


class MLUnavailable(Exception):
    """Network failure, timeout or 5xx. The caller should queue and retry (NFR-3)."""


class MLRejected(Exception):
    """The service refused the request. `status` tells the caller what to do."""

    def __init__(self, status: int, detail: str):
        super().__init__(f"ML service rejected request ({status}): {detail}")
        self.status = status
        self.detail = detail


class MLClient:
    def __init__(self, base_url: str, timeout_s: float, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(base_url=base_url, timeout=timeout_s, transport=transport)

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise MLUnavailable(str(exc)) from exc
        if response.status_code >= 500:
            raise MLUnavailable(f"ML service error {response.status_code}")
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise MLRejected(response.status_code, str(detail))
        return response.json()

    def model_info(self) -> dict:
        return self._request("GET", "/v1/model")

    def quality(self, data: bytes, filename: str) -> dict:
        return self._request("POST", "/v1/quality", files={"file": (filename, data, "application/octet-stream")})

    def predict(self, payload: dict) -> dict:
        return self._request("POST", "/v1/predict", json=payload)
