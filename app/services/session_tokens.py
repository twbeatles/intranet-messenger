# -*- coding: utf-8 -*-
"""
Session token validation shared by HTTP and Socket.IO flows.
"""

from __future__ import annotations

import logging
import secrets

from flask import current_app, jsonify, redirect, request, session

from app.models import get_user_session_token

logger = logging.getLogger(__name__)

PUBLIC_SESSION_EXEMPT_PATHS = {
    "/api/login",
    "/api/register",
    "/api/logout",
    "/api/config",
    "/api/auth/providers",
    "/auth/oidc/login",
    "/auth/oidc/callback",
}


def rotate_session_id() -> None:
    """로그인 시점에 세션 ID를 교체해 세션 고정을 방지한다.

    Flask-Session 0.8의 서명 없는 sid 쿠키는 로그인 전 심기가 가능하므로,
    인증 직후 새 sid를 발급하고 구 저장 항목은 best-effort로 정리한다.
    """
    try:
        old_sid = getattr(session, "sid", None)
        new_sid = secrets.token_urlsafe(32)
        session.sid = new_sid  # type: ignore[attr-defined]
        if not old_sid or old_sid == new_sid:
            return
        try:
            interface = current_app.session_interface
            store_id = interface._get_store_id(old_sid)  # type: ignore[attr-defined]
            interface._delete_session(store_id)  # type: ignore[attr-defined]
        except Exception as cleanup_exc:
            logger.debug(f"Old session cleanup skipped: {cleanup_exc}")
    except Exception as exc:
        logger.warning(f"Session rotation failed: {exc}")


def is_session_token_valid() -> bool:
    user_id = session.get("user_id")
    if not user_id:
        return False

    db_token = get_user_session_token(user_id)
    sess_token = session.get("session_token")
    return bool(db_token and sess_token and db_token == sess_token)


def enforce_http_session_token():
    if "user_id" not in session:
        return None

    path = request.path or ""
    if path.startswith("/control/") or path.startswith("/static/"):
        return None
    if path in PUBLIC_SESSION_EXEMPT_PATHS:
        return None

    if is_session_token_valid():
        return None

    session.clear()
    if path.startswith("/api") or path.startswith("/uploads"):
        return jsonify({"error": "세션이 만료되었거나 다른 세션에서 무효화되었습니다."}), 401
    return redirect("/")

