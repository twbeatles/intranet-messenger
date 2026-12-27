# -*- coding: utf-8 -*-
"""ISSUE-006: 프로필 이미지 교체는 DB 성공 후 구 파일을 삭제한다."""

from __future__ import annotations

import io
import os

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _register_and_login(client, username="img_user"):
    client.post("/api/register", json={
        "username": username,
        "password": "password123",
        "nickname": "Image User",
    })
    client.post("/api/login", json={
        "username": username,
        "password": "password123",
    })


def _upload(client, filename="avatar.png"):
    return client.post(
        "/api/profile/image",
        data={"file": (io.BytesIO(PNG_BYTES), filename)},
        content_type="multipart/form-data",
    )


def test_profile_replace_keeps_old_image_when_db_update_fails(client, app, monkeypatch):
    """DB 갱신 실패 시 구 파일과 DB 참조가 그대로 남는다."""
    import app.http.profile as profile_http
    from app.models import get_user_by_id
    from app.services.runtime_paths import get_upload_folder

    _register_and_login(client)
    first = _upload(client, "first.png")
    assert first.status_code == 200
    old_relpath = first.json["profile_image"]
    old_disk = os.path.join(get_upload_folder(), old_relpath)
    assert os.path.exists(old_disk)

    monkeypatch.setattr(profile_http, "update_user_profile", lambda *args, **kwargs: False)
    failed = _upload(client, "second.png")
    assert failed.status_code == 500

    assert os.path.exists(old_disk)
    me = client.get("/api/me").json["user"]
    assert me is not None
    assert me["profile_image"] == old_relpath
    stored = get_user_by_id(me["id"])
    assert stored is not None
    assert stored["profile_image"] == old_relpath


def test_profile_replace_removes_old_image_after_db_success(client):
    """DB 갱신 성공 시 구 파일이 삭제되고 신 파일이 남는다."""
    import os

    from app.services.runtime_paths import get_upload_folder

    _register_and_login(client, username="img_user2")
    first = _upload(client, "first.png")
    assert first.status_code == 200
    old_disk = os.path.join(get_upload_folder(), first.json["profile_image"])

    second = _upload(client, "second.png")
    assert second.status_code == 200
    new_disk = os.path.join(get_upload_folder(), second.json["profile_image"])

    assert os.path.exists(new_disk)
    assert not os.path.exists(old_disk)
    assert client.get("/api/me").json["user"]["profile_image"] == second.json["profile_image"]
