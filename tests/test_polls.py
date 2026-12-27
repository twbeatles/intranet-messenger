# -*- coding: utf-8 -*-
"""
투표 기능 테스트
"""



def test_create_poll(client):
    """투표 생성 테스트"""
    # 사용자 등록 및 로그인
    client.post('/api/register', json={
        'username': 'poll_user',
        'password': 'password123',
        'nickname': 'Poll Tester'
    })
    client.post('/api/login', json={
        'username': 'poll_user',
        'password': 'password123'
    })
    
    # 다른 사용자 등록
    client.post('/api/register', json={
        'username': 'poll_user2',
        'password': 'password123',
        'nickname': 'Poll Tester 2'
    })
    
    # 대화방 생성
    response = client.post('/api/rooms', json={
        'name': 'Test Room',
        'members': [1, 2]
    })
    assert response.status_code == 200
    room_id = response.json['room_id']
    
    # 투표 생성
    response = client.post(f'/api/rooms/{room_id}/polls', json={
        'question': '점심 메뉴 뭐 먹을까요?',
        'options': ['김치찌개', '된장찌개', '삼겹살'],
        'multiple_choice': False,
        'anonymous': False
    })
    assert response.status_code == 200
    assert response.json['success'] is True
    assert 'poll' in response.json
    assert response.json['poll'] is not None
    assert isinstance(response.json['poll'].get('id'), int)


def test_vote_poll(client):
    """투표 참여 테스트"""
    # Setup: 사용자 등록 및 로그인
    client.post('/api/register', json={
        'username': 'voter',
        'password': 'password123',
        'nickname': 'Voter'
    })
    client.post('/api/register', json={
        'username': 'voter2',
        'password': 'password123',
        'nickname': 'Voter2'
    })
    client.post('/api/login', json={
        'username': 'voter',
        'password': 'password123'
    })
    
    # 대화방 생성
    response = client.post('/api/rooms', json={
        'name': 'Vote Test Room',
        'members': [1, 2]
    })
    room_id = response.json['room_id']
    
    # 투표 생성
    response = client.post(f'/api/rooms/{room_id}/polls', json={
        'question': '테스트 질문',
        'options': ['옵션1', '옵션2'],
        'multiple_choice': False
    })
    poll = response.json['poll']
    poll_id = poll['id']
    option_id = poll['options'][0]['id']
    
    # 투표 참여
    response = client.post(f'/api/polls/{poll_id}/vote', json={
        'option_id': option_id
    })
    assert response.status_code == 200
    assert response.json['success'] is True


def test_close_poll(client):
    """투표 마감 테스트"""
    # Setup
    client.post('/api/register', json={
        'username': 'poll_creator',
        'password': 'password123',
        'nickname': 'Creator'
    })
    client.post('/api/register', json={
        'username': 'poll_member',
        'password': 'password123',
        'nickname': 'Member'
    })
    client.post('/api/login', json={
        'username': 'poll_creator',
        'password': 'password123'
    })
    
    # 대화방 및 투표 생성
    response = client.post('/api/rooms', json={
        'name': 'Close Test Room',
        'members': [1, 2]
    })
    room_id = response.json['room_id']
    
    response = client.post(f'/api/rooms/{room_id}/polls', json={
        'question': '마감 테스트',
        'options': ['A', 'B']
    })
    poll_id = response.json['poll']['id']
    
    # 투표 마감
    response = client.post(f'/api/polls/{poll_id}/close')
    assert response.status_code == 200
    assert response.json['success'] is True


def test_concurrent_single_choice_votes_keep_single_row(client, app):
    """ISSUE-005: 병렬 단일선택 투표는 직렬화되어 1행을 유지한다."""
    import threading

    from app.models.polls import vote_poll

    client.post('/api/register', json={
        'username': 'race_voter',
        'password': 'password123',
        'nickname': 'Race Voter'
    })
    client.post('/api/register', json={
        'username': 'race_voter2',
        'password': 'password123',
        'nickname': 'Race Voter2'
    })
    client.post('/api/login', json={
        'username': 'race_voter',
        'password': 'password123'
    })
    me = client.get('/api/me').json['user']

    room_id = client.post('/api/rooms', json={
        'name': 'Race Room',
        'members': [1, 2]
    }).json['room_id']

    poll = client.post(f'/api/rooms/{room_id}/polls', json={
        'question': 'race?',
        'options': ['A', 'B'],
        'multiple_choice': False
    }).json['poll']
    poll_id = poll['id']
    opt_a, opt_b = poll['options'][0]['id'], poll['options'][1]['id']

    barrier = threading.Barrier(2)
    results = []

    def vote(option_id):
        barrier.wait()
        with app.app_context():
            results.append(vote_poll(poll_id, option_id, me['id']))

    threads = [threading.Thread(target=vote, args=(opt,)) for opt in (opt_a, opt_b)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert len(results) == 2
    assert all(ok for ok, _ in results)

    with app.app_context():
        from app.models import get_db
        count = get_db().execute(
            "SELECT COUNT(*) FROM poll_votes WHERE poll_id = ? AND user_id = ?",
            (poll_id, me['id']),
        ).fetchone()[0]
    assert count == 1
