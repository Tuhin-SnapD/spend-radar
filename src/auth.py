"""Role-based access control (RBAC) for Northwood Spend Radar API.

Two roles:
- viewer: read-only access to dashboard and analytics endpoints
- editor: full access including CSV uploads, anomaly reviews, quarantine resolution, and alerts

Auth is opt-in for seamless local development:
- Enabled when SPEND_RADAR_AUTH_ENABLED=true OR when either token env var is set.
- Disabled by default locally (returns role='editor' so local workflows need zero setup).
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, HTTPException, Request, status

Role = Literal["viewer", "editor"]
COOKIE_NAME = "spend_radar_token"


@dataclass(frozen=True)
class AuthConfig:
    enabled: bool
    viewer_token: str | None
    editor_token: str | None


def load_auth_config(
    viewer_token: str | None = None,
    editor_token: str | None = None,
    auth_enabled: bool | None = None,
) -> AuthConfig:
    v_tok = viewer_token if viewer_token is not None else os.getenv("SPEND_RADAR_VIEWER_TOKEN", "").strip() or None
    e_tok = editor_token if editor_token is not None else os.getenv("SPEND_RADAR_EDITOR_TOKEN", "").strip() or None
    if auth_enabled is None:
        env_flag = os.getenv("SPEND_RADAR_AUTH_ENABLED", "").strip().lower()
        if env_flag in ("1", "true", "yes"):
            enabled = True
        elif env_flag in ("0", "false", "no"):
            enabled = False
        else:
            enabled = bool(v_tok or e_tok)
    else:
        enabled = auth_enabled
    return AuthConfig(enabled=enabled, viewer_token=v_tok, editor_token=e_tok)


def resolve_role(token: str | None, cfg: AuthConfig) -> Role | None:
    if not token:
        return None
    if cfg.editor_token and secrets.compare_digest(token, cfg.editor_token):
        return "editor"
    if cfg.viewer_token and secrets.compare_digest(token, cfg.viewer_token):
        return "viewer"
    return None


def extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return api_key
    cookie_tok = request.cookies.get(COOKIE_NAME, "").strip()
    return cookie_tok or None


def make_auth_dependencies(cfg: AuthConfig):
    """Create FastAPI dependencies bound to a specific AuthConfig instance."""

    def require_viewer(request: Request) -> Role:
        if not cfg.enabled:
            return "editor"
        token = extract_token(request)
        role = resolve_role(token, cfg)
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required. Provide a valid Bearer token, X-API-Key, or sign in.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return role

    def require_editor(role: Role = Depends(require_viewer)) -> Role:
        if role != "editor":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Editor role required for this action.",
            )
        return role

    return require_viewer, require_editor
