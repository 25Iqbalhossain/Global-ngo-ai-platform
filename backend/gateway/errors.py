"""Gateway exceptions (mapped to HTTP responses in app.py)."""
from __future__ import annotations


class GatewayError(Exception):
    status_code = 500
    code = "gateway_error"

    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class SubsystemUnavailable(GatewayError):
    """A required engine (knowledge / analytics / web) is not running."""
    status_code = 503
    code = "subsystem_unavailable"

    def __init__(self, subsystem: str, reason: str = ""):
        super().__init__(f"The {subsystem} subsystem is unavailable" + (f": {reason}" if reason else "."))
        self.subsystem = subsystem


class AgentNotFound(GatewayError):
    status_code = 404
    code = "agent_not_found"


class AgentDisabled(GatewayError):
    status_code = 409
    code = "agent_disabled"


class PermissionDenied(GatewayError):
    status_code = 403
    code = "forbidden"


class BadRequest(GatewayError):
    status_code = 400
    code = "bad_request"


class Conflict(GatewayError):
    status_code = 409
    code = "conflict"


class ConversationNotFound(GatewayError):
    status_code = 404
    code = "conversation_not_found"
