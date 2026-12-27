# -*- coding: utf-8 -*-
"""2차 감사: 세션 고정 완화 + API 오류 JSON화 회귀 테스트."""

from __future__ import annotations


def _register(client, username="fix_user"):
    return client.post(
        "/api/register",
        json={"username": username, "password": "Password123!", "nickname": username},
    )


def _login(client, username="fix_user"):
    return client.post("/api/login", json={"username": username, "password": "Password123!"})


def test_login_rotates_session_id(client):
    """로그인 시 sid 쿠키가 교체된다 (세션 고정 방지)."""
    _register(client)
    with client.session_transaction() as sess:
        sess["planted"] = "attacker-value"
    old_cookie = client.get_cookie("session")
    assert old_cookie is not None
    old_value = old_cookie.value

    assert _login(client).status_code == 200

    new_cookie = client.get_cookie("session")
    assert new_cookie is not None
    assert new_cookie.value != old_value
    assert client.get("/api/me").json["logged_in"] is True


def test_unknown_api_route_returns_json_404(client):
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.is_json
    assert "error" in resp.json


def test_non_api_404_stays_html(client):
    resp = client.get("/no-such-page")
    assert resp.status_code == 404
    assert not resp.is_json
