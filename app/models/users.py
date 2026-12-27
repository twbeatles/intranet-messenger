# -*- coding: utf-8 -*-
"""
사용자 관리 모듈
"""

import logging
import re
import secrets
import sqlite3
import threading
import time

from app.models.base import get_db
from app.services.runtime_paths import get_upload_folder
from app.utils import hash_password, verify_password

logger = logging.getLogger(__name__)

# 사용자 정보 메모리 캐시
_user_cache = {}
_user_cache_lock = threading.Lock()
USER_CACHE_TTL = 60
USER_CACHE_MAX_SIZE = 500


def create_user(username: str, password: str, nickname: str | None = None) -> int | None:
    """사용자 생성"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            'INSERT INTO users (username, password_hash, nickname) VALUES (?, ?, ?)',
            (username, hash_password(password), nickname or username)
        )
        conn.commit()
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        logger.warning(f"Username already exists: {username}")
        return None
    except Exception as e:
        logger.error(f"Create user error: {e}")
        return None


def authenticate_user(username: str, password: str) -> dict | None:
    """사용자 인증"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            'SELECT id, username, nickname, profile_image, status_message, password_hash, session_token FROM users WHERE username = ?',
            (username,)
        )
        user = cursor.fetchone()
        
        if user and verify_password(password, user['password_hash']):
            # SHA-256 해시 -> bcrypt 마이그레이션
            if not user['password_hash'].startswith('$2'):
                try:
                    new_hash = hash_password(password)
                    if new_hash.startswith('$2'):
                        cursor.execute('UPDATE users SET password_hash = ? WHERE id = ?', (new_hash, user['id']))
                        conn.commit()
                        logger.info(f"User {username} password migrated to bcrypt")
                except Exception as e:
                    logger.error(f"Password migration failed for {username}: {e}")
            
            user_dict = dict(user)
            del user_dict['password_hash']
            if not user_dict.get('session_token'):
                new_token = secrets.token_hex(32)
                try:
                    cursor.execute(
                        "UPDATE users SET session_token = ? WHERE id = ?",
                        (new_token, user['id'])
                    )
                    conn.commit()
                    user_dict['session_token'] = new_token
                except Exception as token_err:
                    logger.warning(f"Failed to initialize session token for {username}: {token_err}")
            return user_dict
            
        return None
    except Exception as e:
        logger.error(f"Authentication error: {e}")
        return None


def get_user_by_id(user_id: int) -> dict | None:
    """ID로 사용자 조회"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT id, username, nickname, profile_image, status, status_message FROM users WHERE id = ?', (user_id,))
        user = cursor.fetchone()
        return dict(user) if user else None
    except Exception as e:
        logger.error(f"Get user by id error: {e}")
        return None


def get_user_by_id_cached(user_id: int) -> dict | None:
    """캐시된 사용자 조회"""
    with _user_cache_lock:
        cached = _user_cache.get(user_id)
        if cached and (time.time() - cached['_cached_at']) < USER_CACHE_TTL:
            return cached['data']
    
    user = get_user_by_id(user_id)
    if user:
        with _user_cache_lock:
            _user_cache[user_id] = {'data': user, '_cached_at': time.time()}
            if len(_user_cache) > USER_CACHE_MAX_SIZE:
                oldest = min(_user_cache.items(), key=lambda x: x[1]['_cached_at'])
                del _user_cache[oldest[0]]
    
    return user


def invalidate_user_cache(user_id: int | None = None):
    """사용자 캐시 무효화"""
    with _user_cache_lock:
        if user_id is None:
            _user_cache.clear()
        elif user_id in _user_cache:
            del _user_cache[user_id]


def get_all_users():
    """모든 사용자 조회"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT id, username, nickname, profile_image, status, status_message FROM users')
        users = cursor.fetchall()
        return [dict(u) for u in users]
    except Exception as e:
        logger.error(f"Get all users error: {e}")
        return []


def update_user_status(user_id, status):
    """사용자 상태 업데이트"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('UPDATE users SET status = ? WHERE id = ?', (status, user_id))
        conn.commit()
        invalidate_user_cache(user_id)
    except Exception as e:
        logger.error(f"Update user status error: {e}")


def update_user_profile(user_id, nickname=None, profile_image=None, status_message=None):
    """사용자 프로필 업데이트"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        updates = []
        values = []
        
        if nickname is not None:
            updates.append('nickname = ?')
            values.append(nickname)
        if profile_image is not None:
            updates.append('profile_image = ?')
            values.append(profile_image)
        if status_message is not None:
            try:
                cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
                schema = cursor.fetchone()[0]
                if 'status_message' not in schema:
                    cursor.execute('ALTER TABLE users ADD COLUMN status_message TEXT')
                    conn.commit()
            except Exception as schema_err:
                logger.debug(f"Schema check/update for status_message: {schema_err}")
            updates.append('status_message = ?')
            values.append(status_message)
        
        if updates:
            values.append(user_id)
            cursor.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", values)
            conn.commit()
            invalidate_user_cache(user_id)
            return True
        return False
    except Exception as e:
        logger.error(f"Update user profile error: {e}")
        return False


def get_online_users():
    """온라인 사용자 목록"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, username, nickname, profile_image, status_message FROM users WHERE status = 'online'")
        users = cursor.fetchall()
        return [dict(u) for u in users]
    except Exception as e:
        logger.error(f"Get online users error: {e}")
        return []


def log_access(user_id, action, ip_address, user_agent):
    """접속 로그 기록"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        user_agent = user_agent[:500] if user_agent else ''
        cursor.execute(
            'INSERT INTO access_logs (user_id, action, ip_address, user_agent) VALUES (?, ?, ?, ?)',
            (user_id, action, ip_address, user_agent)
        )
        conn.commit()
    except Exception as e:
        logger.error(f"Log access error: {e}")


def change_password(user_id, current_password, new_password):
    """비밀번호 변경 - 세션 토큰도 갱신하여 다른 세션 무효화"""
    import secrets
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        if not user:
            return False, "사용자를 찾을 수 없습니다.", None
            
        if not verify_password(current_password, user['password_hash']):
            return False, "현재 비밀번호가 일치하지 않습니다.", None
            
        new_hash = hash_password(new_password)
        # [v4.21] 새 세션 토큰 생성 (다른 세션 무효화용)
        new_session_token = secrets.token_hex(32)
        
        # session_token 컬럼 확인 및 추가
        try:
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
            schema = cursor.fetchone()[0]
            if 'session_token' not in schema:
                cursor.execute('ALTER TABLE users ADD COLUMN session_token TEXT')
                conn.commit()
        except Exception as schema_err:
            logger.debug(f"Schema check for session_token: {schema_err}")
        
        cursor.execute(
            "UPDATE users SET password_hash = ?, session_token = ? WHERE id = ?", 
            (new_hash, new_session_token, user_id)
        )
        conn.commit()
        invalidate_user_cache(user_id)
        return True, None, new_session_token
    except Exception as e:
        logger.error(f"Change password error: {e}")
        return False, f"오류 발생: {e}", None


def get_user_session_token(user_id):
    """사용자의 현재 세션 토큰 조회"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT session_token FROM users WHERE id = ?", (user_id,))
        result = cursor.fetchone()
        return result['session_token'] if result and result['session_token'] else None
    except Exception as e:
        logger.debug(f"Get session token error (column may not exist): {e}")
        return None


def _to_safe_username(raw: str) -> str:
    raw = (raw or "").strip().lower()
    normalized = re.sub(r"[^a-z0-9_]+", "_", raw)
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if len(normalized) < 3:
        normalized = f"user_{secrets.token_hex(2)}"
    return normalized[:40]


def _next_available_username(cursor, base_username: str) -> str:
    base = _to_safe_username(base_username)
    candidate = base
    suffix = 1
    while True:
        cursor.execute("SELECT 1 FROM users WHERE username = ?", (candidate,))
        if not cursor.fetchone():
            return candidate
        suffix += 1
        candidate = f"{base}_{suffix}"


def get_or_create_oidc_user(
    provider: str,
    subject: str,
    email: str | None = None,
    preferred_username: str | None = None,
    nickname: str | None = None,
):
    """Lookup or create local user from OIDC subject mapping."""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT u.id, u.username, u.nickname, u.profile_image, u.status, u.status_message, u.session_token
            FROM sso_identities s
            JOIN users u ON s.user_id = u.id
            WHERE s.provider = ? AND s.subject = ?
            """,
            (provider, subject),
        )
        existing = cursor.fetchone()
        if existing:
            user = dict(existing)
            if not user.get("session_token"):
                session_token = secrets.token_hex(32)
                cursor.execute("UPDATE users SET session_token = ? WHERE id = ?", (session_token, user["id"]))
                conn.commit()
                user["session_token"] = session_token
            return user

        username_hint = preferred_username or (email.split("@")[0] if email and "@" in email else None)
        if not username_hint:
            username_hint = f"{provider}_{subject[:10]}"
        username = _next_available_username(cursor, username_hint)
        local_nickname = (nickname or preferred_username or username).strip()[:50]
        session_token = secrets.token_hex(32)

        cursor.execute(
            """
            INSERT INTO users (username, password_hash, nickname, status, session_token)
            VALUES (?, ?, ?, 'offline', ?)
            """,
            (username, hash_password(secrets.token_urlsafe(24)), local_nickname, session_token),
        )
        user_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO sso_identities (provider, subject, user_id, email)
            VALUES (?, ?, ?, ?)
            """,
            (provider, subject, user_id, email),
        )
        conn.commit()
        return {
            "id": user_id,
            "username": username,
            "nickname": local_nickname,
            "profile_image": None,
            "status": "offline",
            "status_message": None,
            "session_token": session_token,
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"OIDC provisioning error: {e}")
        return None


def get_user_sso_providers(user_id: int) -> list:
    """해당 사용자의 연동 SSO 제공자 목록 (OIDC 확인 절차용)."""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT provider FROM sso_identities WHERE user_id = ?",
            (user_id,),
        )
        return [row["provider"] for row in cursor.fetchall()]
    except Exception as exc:
        logger.error(f"Get user SSO providers error: {exc}")
        return []


def delete_user(user_id, password=None):
    """회원 탈퇴.

    password가 None이면 OIDC 등 SSO 연동 계정에 한해 비밀번호 확인을 면제한다.
    (연동 계정은 알 수 없는 무작위 해시가 저장되어 있어 비밀번호 확인이 불가함)
    """
    import os

    from app.models.base import safe_file_delete
    from app.models.rooms import rotate_room_key
    upload_folder = get_upload_folder()
    
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT password_hash, profile_image FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        if not user:
            return False, "사용자를 찾을 수 없습니다."
            
        if password is None:
            if not get_user_sso_providers(user_id):
                return False, "비밀번호를 입력해 주세요."
        elif not verify_password(password, user['password_hash']):
            return False, "비밀번호가 일치하지 않습니다."
        
        # 프로필 이미지 삭제
        if user['profile_image']:
            try:
                profile_path = os.path.join(upload_folder, user['profile_image'])
                safe_file_delete(profile_path)
            except Exception as e:
                logger.warning(f"Profile image deletion failed: {e}")
        
        # created_by 재할당: 대체 멤버(관리자 우선) 지정, 없으면 방 정리
        cursor.execute("SELECT room_id FROM room_members WHERE user_id = ?", (user_id,))
        affected_membership_rooms = [row['room_id'] for row in cursor.fetchall()]

        cursor.execute("SELECT id FROM rooms WHERE created_by = ?", (user_id,))
        owned_rooms = [row['id'] for row in cursor.fetchall()]
        for room_id in owned_rooms:
            cursor.execute("""
                SELECT rm.user_id
                FROM room_members rm
                WHERE rm.room_id = ? AND rm.user_id != ?
                ORDER BY CASE WHEN COALESCE(rm.role, 'member') = 'admin' THEN 0 ELSE 1 END, rm.user_id ASC
                LIMIT 1
            """, (room_id, user_id))
            replacement_owner = cursor.fetchone()
            if replacement_owner:
                new_owner_id = replacement_owner['user_id']
                cursor.execute("UPDATE rooms SET created_by = ? WHERE id = ?", (new_owner_id, room_id))
                cursor.execute(
                    "UPDATE room_members SET role = 'admin' WHERE room_id = ? AND user_id = ?",
                    (room_id, new_owner_id),
                )
            else:
                # 소유자 외 멤버가 없으면 방을 안전하게 정리
                cursor.execute("SELECT file_path FROM room_files WHERE room_id = ?", (room_id,))
                room_files = cursor.fetchall()
                for rf in room_files:
                    try:
                        safe_file_delete(os.path.join(upload_folder, rf['file_path']))
                    except Exception as e:
                        logger.warning(f"Room file delete failed during room cleanup: {e}")
                cursor.execute("DELETE FROM message_reactions WHERE message_id IN (SELECT id FROM messages WHERE room_id = ?)", (room_id,))
                cursor.execute("DELETE FROM pinned_messages WHERE room_id = ?", (room_id,))
                cursor.execute("DELETE FROM poll_votes WHERE poll_id IN (SELECT id FROM polls WHERE room_id = ?)", (room_id,))
                cursor.execute("DELETE FROM polls WHERE room_id = ?", (room_id,))
                cursor.execute("DELETE FROM room_files WHERE room_id = ?", (room_id,))
                cursor.execute("DELETE FROM messages WHERE room_id = ?", (room_id,))
                cursor.execute("DELETE FROM room_members WHERE room_id = ?", (room_id,))
                try:
                    cursor.execute("DELETE FROM admin_audit_logs WHERE room_id = ?", (room_id,))
                except Exception:
                    pass
                cursor.execute("DELETE FROM rooms WHERE id = ?", (room_id,))

        # polls.created_by는 NOT NULL이므로 재할당하거나 삭제
        cursor.execute("SELECT id, room_id FROM polls WHERE created_by = ?", (user_id,))
        owned_polls = cursor.fetchall()
        for poll in owned_polls:
            cursor.execute("""
                SELECT rm.user_id
                FROM room_members rm
                WHERE rm.room_id = ? AND rm.user_id != ?
                ORDER BY CASE WHEN COALESCE(rm.role, 'member') = 'admin' THEN 0 ELSE 1 END, rm.user_id ASC
                LIMIT 1
            """, (poll['room_id'], user_id))
            replacement = cursor.fetchone()
            if replacement:
                cursor.execute("UPDATE polls SET created_by = ? WHERE id = ?", (replacement['user_id'], poll['id']))
            else:
                cursor.execute("DELETE FROM polls WHERE id = ?", (poll['id'],))
        
        # 업로드 파일 삭제
        cursor.execute("SELECT file_path FROM room_files WHERE uploaded_by = ?", (user_id,))
        files_to_delete = cursor.fetchall()
        for f in files_to_delete:
            try:
                full_path = os.path.join(upload_folder, f['file_path'])
                safe_file_delete(full_path)
            except Exception as e:
                logger.warning(f"File deletion failed during user delete: {e}")
        cursor.execute("DELETE FROM room_files WHERE uploaded_by = ?", (user_id,))
        
        # 메시지 익명화 (첨부 메시지의 파일 참조도 함께 정리)
        # ISSUE-002: room_files 행과 바이트는 위에서 삭제되므로
        # 메시지 쪽의 file_path/file_name을 남기면 깨진 첨부 참조가 된다.
        cursor.execute("""
            UPDATE messages
            SET content = '[탈퇴한 사용자의 메시지]',
                encrypted = 0,
                file_path = NULL,
                file_name = NULL
            WHERE sender_id = ?
        """, (user_id,))
        
        cursor.execute("UPDATE access_logs SET user_id = NULL WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM poll_votes WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM message_reactions WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM pinned_messages WHERE pinned_by = ?", (user_id,))
        cursor.execute("DELETE FROM room_members WHERE user_id = ?", (user_id,))
        rotation_failed_rooms: list[int] = []
        for room_id in affected_membership_rooms:
            cursor.execute("SELECT 1 FROM rooms WHERE id = ?", (room_id,))
            if not cursor.fetchone():
                continue
            cursor.execute("SELECT COUNT(*) FROM room_members WHERE room_id = ?", (room_id,))
            if cursor.fetchone()[0] > 0:
                if not rotate_room_key(room_id, conn=conn):
                    rotation_failed_rooms.append(room_id)
        if rotation_failed_rooms:
            # 감사 로그는 사용자 행 삭제 전에 같은 트랜잭션에 함께 기록한다.
            # 탈퇴자는 actor/target FK에 걸리므로 잔존 멤버를 actor로 쓰고
            # 탈퇴자 ID는 메타데이터로 남긴다.
            try:
                import json

                for failed_room_id in rotation_failed_rooms:
                    cursor.execute(
                        """
                        SELECT user_id FROM room_members
                        WHERE room_id = ?
                        ORDER BY CASE WHEN COALESCE(role, 'member') = 'admin' THEN 0 ELSE 1 END,
                                 user_id ASC
                        LIMIT 1
                        """,
                        (failed_room_id,),
                    )
                    reporter = cursor.fetchone()
                    if reporter is None:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO admin_audit_logs
                            (room_id, actor_user_id, target_user_id, action, metadata_json)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            failed_room_id,
                            reporter["user_id"],
                            None,
                            "key_rotation_failed",
                            json.dumps(
                                {"source": "delete", "deleted_user_id": user_id},
                                ensure_ascii=False,
                            ),
                        ),
                    )
            except Exception as audit_exc:
                logger.warning(f"Rotation failure audit logging failed: {audit_exc}")
            logger.warning(
                "Failed to rotate room key after user deletion: user_id=%s, rooms=%s",
                user_id,
                rotation_failed_rooms,
            )
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))

        conn.commit()
        invalidate_user_cache(user_id)
        logger.info(f"User {user_id} deleted with all related data cleaned up")
        return True, None
    except Exception as e:
        conn.rollback()
        logger.error(f"회원 탈퇴 오류: {e}")
        return False, "탈퇴 처리 중 오류가 발생했습니다."
