from __future__ import annotations


class ClinSureError(Exception):
    code = "INTERNAL_ERROR"
    status_code = 500
    safe_message = "An internal error occurred."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.safe_message)
        self.safe_message = message or self.safe_message


class NotFoundError(ClinSureError):
    code, status_code, safe_message = "NOT_FOUND", 404, "Resource not found."


class ApprovalBlockedError(ClinSureError):
    code, status_code, safe_message = "APPROVAL_BLOCKED", 409, "Approval is blocked."


class LLMError(ClinSureError):
    code, retryable = "LLM_ERROR", False


class LLMTimeoutError(LLMError):
    code, retryable = "LLM_TIMEOUT", True


class LLMRateLimitError(LLMError):
    """HTTP 429 from the provider. Carries only safe quota metadata (never the API key or raw prompt text)."""
    code, retryable = "LLM_RATE_LIMITED", True

    def __init__(self, message=None, *, retry_after_s=None, quota_kind="unknown", quota_id=None, model=None):
        super().__init__(message)
        self.retry_after_s = retry_after_s   # Google's RetryInfo.retryDelay, seconds (None if not given)
        self.quota_kind = quota_kind         # "per_minute" | "per_day" | "unknown"
        self.quota_id = quota_id             # e.g. GenerateContentFreeTierRequestsPerMinutePerProjectPerModel
        self.model = model


class RetrievalError(ClinSureError):
    code, safe_message = "RETRIEVAL_FAILURE", "Retrieval backend failed."


class ConfigError(Exception):
    """Invalid or unsafe configuration detected at startup."""


class RateLimitedError(ClinSureError):
    code, status_code, safe_message = "RATE_LIMITED", 429, "Too many requests. Please wait and try again."


class LLMAuthError(LLMError):
    """Invalid/missing/forbidden API key. Not retryable; message never contains the key."""
    code = "LLM_AUTH_ERROR"


class LLMRefusalError(LLMError):
    """The provider blocked or declined the request (safety filter / refusal). Not retryable."""
    code = "LLM_REFUSAL"
