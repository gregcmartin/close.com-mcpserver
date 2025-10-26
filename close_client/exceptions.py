"""Custom exceptions for the Close API client."""

from __future__ import annotations

from typing import Optional


class CloseAPIError(RuntimeError):
    """Base error raised when the Close API returns an error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        error_type: Optional[str] = None,
        response_json: Optional[dict] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type
        self.response_json = response_json or {}

    def __str__(self) -> str:  # pragma: no cover - trivial
        base = super().__str__()
        if self.status_code:
            base = f"[{self.status_code}] {base}"
        if self.error_type:
            base = f"{base} ({self.error_type})"
        return base


class CloseRateLimitError(CloseAPIError):
    """Raised when the API signals a rate limiting condition."""

    def __init__(self, retry_after: Optional[float] = None, **kwargs) -> None:
        message = kwargs.pop("message", "Rate limit exceeded")
        super().__init__(message, **kwargs)
        self.retry_after = retry_after
