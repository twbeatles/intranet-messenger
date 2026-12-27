# -*- coding: utf-8 -*-


def _register(client, username, password="Password123!", nickname=None):
    return client.post(
        "/api/register",
        json={"username": username, "password": password, "nickname": nickname or username},
    )


def _login(client, username, password="Password123!"):
    return client.post("/api/login", json={"username": username, "password": password})


def test_get_messages_limit_and_include_meta(client):
    _register(client, "usr1", nickname="U1")
    _register(client, "usr2", nickname="U2")

    r = _login(client, "usr1")
    assert r.status_code == 200

    users = client.get("/api/users").json
    u2 = next(u for u in users if u["username"] == "usr2")

    resp = client.post("/api/rooms", json={"members": [u2["id"]]})
    assert resp.status_code == 200
    room_id = resp.json["room_id"]

    from app.models.messages import create_message

    with client.application.app_context():
        # Create enough messages to test pagination/limit behavior.
        for i in range(40):
            create_message(
                room_id=room_id,
                sender_id=u2["id"],
                content=f"m{i}",
                message_type="text",
                encrypted=False,
            )

    r2 = client.get(f"/api/rooms/{room_id}/messages?limit=30&include_meta=0")
    assert r2.status_code == 200
    data = r2.json
    assert "messages" in data
    assert len(data["messages"]) <= 30
    assert "members" not in data
    assert "encryption_key" not in data

    r3 = client.get(f"/api/rooms/{room_id}/messages?limit=10")
    assert r3.status_code == 200
    data2 = r3.json
    assert "messages" in data2
    assert len(data2["messages"]) <= 10
    assert "members" in data2
    assert "encryption_key" in data2


def test_unread_count_consistent_across_include_meta(client):
    """ISSUE-004: include_meta 0/1 분기의 unread_count가 일치한다."""
    _register(client, "unread_owner", nickname="UO")
    _register(client, "unread_late", nickname="UL")

    assert _login(client, "unread_owner").status_code == 200
    users = client.get("/api/users").json
    late = next(u for u in users if u["username"] == "unread_late")

    resp = client.post("/api/rooms", json={"name": "unread-room", "members": []})
    assert resp.status_code == 200
    room_id = resp.json["room_id"]

    from app.models.messages import create_message
    from app.models.rooms import invite_members_with_key_rotation

    with client.application.app_context():
        msg = create_message(
            room_id=room_id,
            sender_id=client.get("/api/me").json["user"]["id"],
            content="before-invite",
            message_type="text",
            encrypted=False,
        )
        assert msg and msg["id"]
        # 늦게 가입한 멤버는 초대 전 메시지를 볼 수 없어 미읽음에도 잡히지 않는다.
        rotation, added, error_code = invite_members_with_key_rotation(room_id, [late["id"]])
        assert error_code == "" and added == [late["id"]]

    with_meta = client.get(f"/api/rooms/{room_id}/messages").json["messages"]
    without_meta = client.get(f"/api/rooms/{room_id}/messages?include_meta=0").json["messages"]
    assert len(with_meta) == len(without_meta) == 1
    assert with_meta[0]["unread_count"] == without_meta[0]["unread_count"] == 0
