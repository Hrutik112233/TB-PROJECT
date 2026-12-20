"""Domain errors. Services raise these; the HTTP layer maps them to problem responses.

Keeping HTTP status codes out of services means business rules can be tested and
reused without a web framework (dependency inversion, SRP).
"""


class AppError(Exception):
    status_code = 500
    title = "request failed"

    def __init__(self, detail: str | dict | None = None):
        self.detail = detail if detail is not None else self.title
        super().__init__(str(self.detail))


class NotFound(AppError):
    status_code = 404
    title = "not found"


class Forbidden(AppError):
    status_code = 403
    title = "role not permitted for this action"


class Conflict(AppError):
    status_code = 409
    title = "conflict"


class Unprocessable(AppError):
    status_code = 422
    title = "validation failed"


class Locked(AppError):
    status_code = 423
    title = "account temporarily locked"


class TooLarge(AppError):
    status_code = 413
    title = "payload too large"


class ServiceUnavailable(AppError):
    status_code = 503
    title = "service unavailable"


class BadRequest(AppError):
    status_code = 400
    title = "bad request"
