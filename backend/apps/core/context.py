"""Per-request values shared with logging (request ID, user, tenant)."""
from contextvars import ContextVar
from typing import Any

request_context: ContextVar[dict[str, Any] | None] = ContextVar('pakcomply_request_context', default=None)
