"""Request dependencies: container access and token authentication.

Operators send ``Authorization: Bearer <token>``; devices send ``X-Device-Token``.
If no tokens are configured (local development), writes are allowed as the
operator 'local-dev' and the dashboard shows an AUTH DISABLED warning.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request

from app.config.settings import match_token
from app.container import Container


def get_container(request: Request) -> Container:
    return request.app.state.container


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else None


def auth_enabled(c: Container) -> bool:
    return bool(c.settings.operator_token_map())


def require_operator(authorization: str | None = Header(None), c: Container = Depends(get_container)) -> str:
    tokens = c.settings.operator_token_map()
    if not tokens:
        return "local-dev"
    name = match_token(_bearer(authorization), tokens)
    if name is None:
        raise HTTPException(401, "operator token required", headers={"WWW-Authenticate": "Bearer"})
    return name


def require_reader(authorization: str | None = Header(None), c: Container = Depends(get_container)) -> str:
    if not c.settings.require_auth_for_reads:
        return "anonymous"
    return require_operator(authorization, c)


def require_device(device_id: str, x_device_token: str | None, c: Container) -> None:
    tokens = c.settings.device_token_map()
    if not tokens:
        return
    allowed = match_token(x_device_token, tokens)
    if allowed is None or (allowed != "*" and allowed != device_id):
        raise HTTPException(401, "valid X-Device-Token required for this device")
