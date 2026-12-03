from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
from ngoab.auth.auth_service import AuthService
from ngoab.auth.dependencies import get_current_user
from ngoab.utils.logger import logger
import asyncio
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_auth_service():
    return AuthService()


# Brute-force protection (added for the unified platform; the original login had none).
# Sliding window per (username, client ip). Defaults: 5 failures / 5 minutes -> HTTP 429.
_MAX_FAILS = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
_WINDOW_S = int(os.getenv("LOGIN_FAILURE_WINDOW_SECONDS", "300"))
_fails: dict[tuple[str, str], deque] = defaultdict(deque)
_fails_lock = threading.Lock()


def _throttle_key(request: Request, username: str) -> tuple[str, str]:
    ip = request.client.host if request.client else "?"
    return (username.strip().lower(), ip)


def _is_locked(key: tuple[str, str]) -> bool:
    if _MAX_FAILS <= 0:
        return False
    now = time.monotonic()
    with _fails_lock:
        q = _fails[key]
        while q and now - q[0] > _WINDOW_S:
            q.popleft()
        return len(q) >= _MAX_FAILS


def _record_failure(key: tuple[str, str]) -> None:
    with _fails_lock:
        _fails[key].append(time.monotonic())


def _clear_failures(key: tuple[str, str]) -> None:
    with _fails_lock:
        _fails.pop(key, None)


def reset_login_throttle() -> None:
    """Test helper."""
    with _fails_lock:
        _fails.clear()


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login", summary="Login to get Bearer token")
async def login(
    request: LoginRequest,
    http_request: Request,
    auth_service: AuthService = Depends(get_auth_service)
):
    key = _throttle_key(http_request, request.username)
    if _is_locked(key):
        logger.warning(f"[Auth] login throttled for user={request.username}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again later.",
        )
    username = await asyncio.to_thread(
        auth_service.authenticate_user,
        request.username,
        request.password
    )

    if not username:
        _record_failure(key)
        logger.warning(f"[Auth] failed login attempt for user={request.username}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )

    _clear_failures(key)
    token = await asyncio.to_thread(
        auth_service.create_access_token,
        username
    )

    logger.info(f"[Auth] login successful for user={username}")

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": 86400
    }


@router.post("/logout")
async def logout(
    username: str = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service)
):
    try:
        await asyncio.to_thread(
            auth_service.db.revoke_all_tokens,
            username
        )

        logger.info(f"[Auth] logout successful for user={username}")

    except Exception as exc:
        logger.error(
            f"[Auth] logout failed for user={username}: {exc}",
            exc_info=True
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Logout failed"
        )

    return {
        "status": "logged out"
    }