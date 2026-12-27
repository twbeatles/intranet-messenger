# -*- coding: utf-8 -*-
"""
데이터베이스 연결 및 초기화 모듈
"""

import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator

# config 임포트 (PyInstaller 호환)
try:
    from config import DATABASE_PATH, RETENTION_DAYS, UPLOAD_FOLDER
except ImportError:
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from config import DATABASE_PATH, RETENTION_DAYS, UPLOAD_FOLDER

logger = logging.getLogger(__name__)

# ============================================================================
# 데이터베이스 연결 관리 (스레드 로컬 풀링 버전)
# ============================================================================
_db_lock = threading.Lock()
_db_initialized = False


try:
    from gevent.local import local as _GreenletLocalBase

    class _ConnectionLocal(_GreenletLocalBase):  # type: ignore[no-redef]
        """그린렛별 DB 커넥션 저장소 (gevent 운영 모드용)."""

        def __init__(self):
            super().__init__()
            self.connection: sqlite3.Connection | None = None

except ImportError:

    class _ConnectionLocal(threading.local):  # type: ignore[no-redef]
        """스레드별 DB 커넥션 저장소 (gevent 미설치 환경용)."""

        def __init__(self):
            super().__init__()
            self.connection: sqlite3.Connection | None = None


_db_local = _ConnectionLocal()


def _create_connection() -> sqlite3.Connection:
    """새 데이터베이스 연결 생성 (재시도 로직 포함)"""
    max_retries = 3
    retry_delay = 0.1
    
    for attempt in range(max_retries):
        try:
            conn = sqlite3.connect(DATABASE_PATH, timeout=30, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            
            # 성능 최적화 설정
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA synchronous=NORMAL')
            conn.execute('PRAGMA cache_size=-64000')
            conn.execute('PRAGMA temp_store=MEMORY')
            conn.execute('PRAGMA mmap_size=268435456')
            conn.execute('PRAGMA foreign_keys=ON')
            # [v4.2] busy_timeout 추가 - DB 잠금 시 대기 시간 (ms)
            conn.execute('PRAGMA busy_timeout=30000')
            
            return conn
        except sqlite3.OperationalError as e:
            if attempt == max_retries - 1:
                logger.error(f"DB Connection failed after {max_retries} retries: {e}")
                raise
            time.sleep(retry_delay)
            retry_delay *= 2
    raise RuntimeError("unreachable")


def get_db() -> sqlite3.Connection:
    """데이터베이스 연결 - 그린렛/스레드별 연결 재사용 (성능 최적화).

    gevent 운영 모드에서는 한 OS 스레드에서 다수 그린렛이 동작하므로
    그린렛별 커넥션을 사용해 트랜잭션 인터리빙을 방지한다.
    """
    if _db_local.connection is None:
        _db_local.connection = _create_connection()
    else:
        try:
            _db_local.connection.execute('SELECT 1')
        except (sqlite3.ProgrammingError, sqlite3.OperationalError):
            try:
                if _db_local.connection is not None:
                    _db_local.connection.close()
            except Exception:
                pass
            _db_local.connection = _create_connection()
            
    return _db_local.connection


def close_thread_db():
    """현재 그린렛/스레드의 데이터베이스 연결 종료"""
    if _db_local.connection:
        try:
            _db_local.connection.close()
        except Exception:
            pass
        _db_local.connection = None


@contextmanager
def get_db_context() -> Iterator[sqlite3.Connection]:
    """데이터베이스 연결 컨텍스트 매니저"""
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception as rollback_err:
                logger.warning(f"Rollback failed: {rollback_err}")
        logger.error(f"Database error: {e}")
        raise


def safe_file_delete(file_path: str, max_retries: int = 3) -> bool:
    """파일 삭제 재시도 로직"""
    for attempt in range(max_retries):
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                return True
            return True
        except PermissionError:
            if attempt < max_retries - 1:
                time.sleep(0.5)
            else:
                logger.warning(f"File deletion failed after {max_retries} retries: {file_path}")
        except Exception as e:
            logger.warning(f"File deletion attempt {attempt+1} failed: {e}")
            if attempt < max_retries - 1:
                time.sleep(0.3)
    return False


def _migrate_messages_sender_fk() -> bool:
    """messages.sender_id FK 제거 (탈퇴자 메시지 보존 허용).

    탈퇴 시 메시지를 익명화하고 users 행을 삭제하므로 sender_id FK가 있으면
    탈퇴 자체가 FOREIGN KEY 오류로 실패한다. 익명화 메시지는 참조 무결성
    대상이 아니므로 FK를 제거한다. 독립 커넥션으로 수행하며 멱등이다.
    """
    conn = sqlite3.connect(DATABASE_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    try:
        cursor.execute("PRAGMA foreign_key_list(messages)")
        has_sender_fk = any(
            row["from"] == "sender_id" and row["table"] == "users"
            for row in cursor.fetchall()
        )
        if not has_sender_fk:
            return False

        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN")
        try:
            cursor.execute("DROP TRIGGER IF EXISTS messages_fts_ai")
            cursor.execute("DROP TRIGGER IF EXISTS messages_fts_ad")
            cursor.execute("DROP TRIGGER IF EXISTS messages_fts_au")
            cursor.execute("""
                CREATE TABLE messages_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id INTEGER NOT NULL,
                    sender_id INTEGER NOT NULL,
                    content TEXT,
                    encrypted INTEGER DEFAULT 1,
                    message_type TEXT DEFAULT 'text',
                    file_path TEXT,
                    file_name TEXT,
                    reply_to INTEGER,
                    key_version INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (room_id) REFERENCES rooms(id),
                    FOREIGN KEY (reply_to) REFERENCES messages(id)
                )
            """)
            cursor.execute("""
                INSERT INTO messages_new (
                    id, room_id, sender_id, content, encrypted, message_type,
                    file_path, file_name, reply_to, key_version, created_at
                )
                SELECT
                    id, room_id, sender_id, content, encrypted, message_type,
                    file_path, file_name, reply_to, key_version, created_at
                FROM messages
            """)
            cursor.execute("DROP TABLE messages")
            cursor.execute("ALTER TABLE messages_new RENAME TO messages")
            cursor.execute("COMMIT")
        except Exception:
            try:
                cursor.execute("ROLLBACK")
            except Exception:
                pass
            raise

        cursor.execute("PRAGMA foreign_key_list(messages)")
        remaining = [row["from"] for row in cursor.fetchall()]
        if "sender_id" in remaining:
            raise RuntimeError("sender FK migration did not remove sender_id FK")
        logger.info("Migrated messages.sender_id FK (deleted-user messages preserved)")
        return True
    finally:
        try:
            conn.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def init_db():
    """데이터베이스 초기화"""
    global _db_initialized
    
    # [v4.2] 이미 초기화되었으면 스킵 (중복 호출 방지)
    if _db_initialized:
        logger.debug("Database already initialized, skipping")
        return
    
    # 새로운 연결 생성하여 테이블 생성 (스레드 로컬 대신 직접 연결)
    conn = None
    try:
        conn = sqlite3.connect(DATABASE_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA foreign_keys=ON')
        cursor = conn.cursor()
        
        logger.info(f"Initializing database at: {DATABASE_PATH}")
    
        # 사용자 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                nickname TEXT,
                profile_image TEXT,
                status TEXT DEFAULT 'offline',
                public_key TEXT,
                status_message TEXT,
                session_token TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # 대화방 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                type TEXT CHECK(type IN ('direct', 'group')),
                created_by INTEGER,
                encryption_key TEXT,
                key_version INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        
        # 대화방 참여자 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS room_members (
                room_id INTEGER,
                user_id INTEGER,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_read_message_id INTEGER DEFAULT 0,
                pinned INTEGER DEFAULT 0,
                muted INTEGER DEFAULT 0,
                joined_key_version INTEGER DEFAULT 1,
                PRIMARY KEY (room_id, user_id),
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # 메시지 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                content TEXT,
                encrypted INTEGER DEFAULT 1,
                message_type TEXT DEFAULT 'text',
                file_path TEXT,
                file_name TEXT,
                reply_to INTEGER,
                key_version INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (reply_to) REFERENCES messages(id)
            )
        ''')
        
        # 접속 로그 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT,
                ip_address TEXT,
                user_agent TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # 공지사항 고정 메시지 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pinned_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                message_id INTEGER,
                content TEXT,
                pinned_by INTEGER NOT NULL,
                pinned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (message_id) REFERENCES messages(id),
                FOREIGN KEY (pinned_by) REFERENCES users(id)
            )
        ''')
        
        # 투표 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS polls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                created_by INTEGER NOT NULL,
                question TEXT NOT NULL,
                multiple_choice INTEGER DEFAULT 0,
                anonymous INTEGER DEFAULT 0,
                closed INTEGER DEFAULT 0,
                ends_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        
        # 투표 옵션 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS poll_options (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                poll_id INTEGER NOT NULL,
                option_text TEXT NOT NULL,
                FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
            )
        ''')
        
        # 투표 참여 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS poll_votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                poll_id INTEGER NOT NULL,
                option_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                voted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(poll_id, option_id, user_id),
                FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE,
                FOREIGN KEY (option_id) REFERENCES poll_options(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # 파일 저장소 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS room_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                message_id INTEGER,
                file_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_size INTEGER,
                file_type TEXT,
                uploaded_by INTEGER NOT NULL,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (message_id) REFERENCES messages(id),
                FOREIGN KEY (uploaded_by) REFERENCES users(id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS room_keys (
                room_id INTEGER NOT NULL,
                version INTEGER NOT NULL,
                encryption_key TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (room_id, version),
                FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE
            )
        ''')
        
        # 메시지 리액션 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS message_reactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                emoji TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(message_id, user_id, emoji),
                FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')

        # OIDC identity table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sso_identities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL,
                subject TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                email TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(provider, subject),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        ''')

        # Upload scan queue/status table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS upload_scan_jobs (
                job_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                room_id INTEGER NOT NULL,
                temp_path TEXT NOT NULL,
                final_path TEXT,
                file_name TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size INTEGER,
                status TEXT NOT NULL DEFAULT 'pending',
                result TEXT,
                token TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (room_id) REFERENCES rooms(id)
            )
        ''')

        # Structured admin audit log table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                actor_user_id INTEGER NOT NULL,
                target_user_id INTEGER,
                action TEXT NOT NULL,
                metadata_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (room_id) REFERENCES rooms(id),
                FOREIGN KEY (actor_user_id) REFERENCES users(id),
                FOREIGN KEY (target_user_id) REFERENCES users(id)
            )
        ''')
        
        # Auto-migration
        required_columns = {
            'rooms': {
                'key_version': 'INTEGER DEFAULT 1'
            },
            'users': {
                'status_message': 'TEXT',
                'session_token': 'TEXT'
            },
            'room_members': {
                'role': 'TEXT DEFAULT "member"',
                'pinned': 'INTEGER DEFAULT 0',
                'muted': 'INTEGER DEFAULT 0',
                'last_read_message_id': 'INTEGER DEFAULT 0',
                'joined_key_version': 'INTEGER DEFAULT 1'
            },
            'messages': {
                'reply_to': 'INTEGER',
                'key_version': 'INTEGER DEFAULT 1'
            }
        }

        try:
            for table, cols in required_columns.items():
                cursor.execute(f"PRAGMA table_info({table})")
                existing_cols = [row[1] for row in cursor.fetchall()]
                
                for col_name, col_def in cols.items():
                    if col_name not in existing_cols:
                        logger.info(f"Migrating: Adding column '{col_name}' to table '{table}'")
                        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
        except Exception as e:
            logger.error(f"Migration failed: {e}")

        try:
            cursor.execute("UPDATE rooms SET key_version = 1 WHERE key_version IS NULL OR key_version < 1")
            cursor.execute("UPDATE room_members SET joined_key_version = 1 WHERE joined_key_version IS NULL OR joined_key_version < 1")
            cursor.execute("UPDATE messages SET key_version = 1 WHERE key_version IS NULL OR key_version < 1")
            cursor.execute('''
                INSERT OR IGNORE INTO room_keys (room_id, version, encryption_key)
                SELECT id, COALESCE(key_version, 1), encryption_key
                FROM rooms
                WHERE encryption_key IS NOT NULL
            ''')
        except Exception as e:
            logger.error(f"Key version backfill failed: {e}")

        try:
            _migrate_messages_sender_fk()
        except Exception as e:
            logger.error(f"messages sender FK migration failed: {e}")
        
        # 인덱스 생성
        try:
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages(room_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_messages_created_at ON messages(created_at)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_messages_file_name ON messages(file_name)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_room_members_user_id ON room_members(user_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_room_members_room_id ON room_members(room_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_message_reactions_message_id ON message_reactions(message_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_messages_room_id_desc ON messages(room_id, id DESC)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_room_members_room_user ON room_members(room_id, user_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_messages_room_version_id ON messages(room_id, key_version, id DESC)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_poll_votes_poll_user ON poll_votes(poll_id, user_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_room_files_file_path ON room_files(file_path)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_room_keys_room_version ON room_keys(room_id, version)')
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_status ON users(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_session_token ON users(session_token)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sso_provider_subject ON sso_identities(provider, subject)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_upload_scan_jobs_status ON upload_scan_jobs(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_upload_scan_jobs_user ON upload_scan_jobs(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_room_created ON admin_audit_logs(room_id, created_at DESC)")

            # Full-text search (FTS5) for plaintext (encrypted=0) text/system messages.
            # If this SQLite build doesn't support FTS5, skip silently.
            try:
                cursor.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                    USING fts5(
                        content,
                        room_id UNINDEXED,
                        sender_id UNINDEXED,
                        created_at UNINDEXED,
                        tokenize='unicode61'
                    )
                """)

                cursor.execute("""
                    CREATE TRIGGER IF NOT EXISTS messages_fts_ai
                    AFTER INSERT ON messages BEGIN
                        INSERT INTO messages_fts(rowid, content, room_id, sender_id, created_at)
                        SELECT new.id, new.content, new.room_id, new.sender_id, new.created_at
                        WHERE new.encrypted = 0
                          AND new.message_type IN ('text', 'system')
                          AND new.content IS NOT NULL;
                    END;
                """)
                cursor.execute("""
                    CREATE TRIGGER IF NOT EXISTS messages_fts_ad
                    AFTER DELETE ON messages BEGIN
                        DELETE FROM messages_fts WHERE rowid = old.id;
                    END;
                """)
                cursor.execute("""
                    CREATE TRIGGER IF NOT EXISTS messages_fts_au
                    AFTER UPDATE ON messages BEGIN
                        DELETE FROM messages_fts WHERE rowid = old.id;
                        INSERT INTO messages_fts(rowid, content, room_id, sender_id, created_at)
                        SELECT new.id, new.content, new.room_id, new.sender_id, new.created_at
                        WHERE new.encrypted = 0
                          AND new.message_type IN ('text', 'system')
                          AND new.content IS NOT NULL;
                    END;
                """)

                # Backfill once for existing DBs where the FTS table is newly created.
                cursor.execute("SELECT COUNT(*) FROM messages_fts")
                fts_count = cursor.fetchone()[0]
                if not fts_count:
                    cursor.execute("""
                        INSERT INTO messages_fts(rowid, content, room_id, sender_id, created_at)
                        SELECT id, content, room_id, sender_id, created_at
                        FROM messages
                        WHERE encrypted = 0
                          AND message_type IN ('text', 'system')
                          AND content IS NOT NULL
                    """)
            except Exception as e:
                logger.debug(f"FTS5 init skipped: {e}")
            logger.debug("Database indexes created/verified")
        except Exception as e:
            logger.debug(f"Index creation: {e}")
        
        conn.commit()
        _db_initialized = True
        logger.info("데이터베이스 초기화 완료")
        
    except Exception as e:
        logger.error(f"Database initialization error: {e}")
        raise
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
    
    # 서버 시작 시 유지보수 작업 실행 (별도 연결 사용)
    try:
        close_expired_polls()
        cleanup_old_access_logs()
        cleanup_empty_rooms()
        if RETENTION_DAYS > 0:
            cleanup_retention_data(RETENTION_DAYS)
    except Exception as e:
        logger.warning(f"Maintenance tasks error: {e}")


def close_expired_polls():
    """만료된 투표 자동 마감"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('''
            UPDATE polls SET closed = 1 
            WHERE ends_at IS NOT NULL AND ends_at < ? AND closed = 0
        ''', (now,))
        count = cursor.rowcount
        conn.commit()
        if count > 0:
            logger.info(f"Closed {count} expired polls")
        return count
    except Exception as e:
        logger.error(f"Close expired polls error: {e}")
        return 0
    finally:
        close_thread_db()


def cleanup_old_access_logs(days_to_keep=90):
    """오래된 접속 로그 정리"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cutoff_date = (datetime.now() - timedelta(days=days_to_keep)).strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('DELETE FROM access_logs WHERE created_at < ?', (cutoff_date,))
        count = cursor.rowcount
        conn.commit()
        if count > 0:
            logger.info(f"Cleaned up {count} old access logs")
        return count
    except Exception as e:
        logger.error(f"Cleanup access logs error: {e}")
        return 0
    finally:
        close_thread_db()


def cleanup_retention_data(days_to_keep: int):
    """Apply retention policy to message/file data."""
    if days_to_keep <= 0:
        return {"messages": 0, "files": 0}

    conn = get_db()
    cursor = conn.cursor()
    try:
        # ISSUE-003: messages.created_at은 앱 KST 문자열, room_files.uploaded_at은
        # DB UTC 기본값이라 서로 다른 시계를 쓴다. 파일은 메시지의 수명을 따르고,
        # 메시지가 없는 고아 행만 UTC 기준으로 만료 판정한다.
        message_cutoff = (datetime.now() - timedelta(days=days_to_keep)).strftime('%Y-%m-%d %H:%M:%S')
        upload_cutoff = (datetime.now(timezone.utc) - timedelta(days=days_to_keep)).strftime('%Y-%m-%d %H:%M:%S')

        # 1) Delete old uploaded files first (physical + DB row).
        cursor.execute(
            '''
            SELECT rf.id, rf.file_path
            FROM room_files rf
            JOIN messages m ON m.id = rf.message_id
            WHERE m.created_at < ?
            ''',
            (message_cutoff,),
        )
        old_files = list(cursor.fetchall())
        cursor.execute(
            '''
            SELECT rf.id, rf.file_path
            FROM room_files rf
            LEFT JOIN messages m ON m.id = rf.message_id
            WHERE m.id IS NULL AND rf.uploaded_at < ?
            ''',
            (upload_cutoff,),
        )
        old_files.extend(cursor.fetchall())
        deleted_files = 0
        for row in old_files:
            full_path = os.path.join(UPLOAD_FOLDER, row['file_path'])
            safe_file_delete(full_path)
            cursor.execute('DELETE FROM room_files WHERE id = ?', (row['id'],))
            deleted_files += 1

        # 2) Delete old messages. Remove pins first to avoid FK failures.
        cursor.execute('SELECT id FROM messages WHERE created_at < ?', (message_cutoff,))
        old_msg_ids = [r['id'] for r in cursor.fetchall()]
        deleted_messages = 0
        if old_msg_ids:
            placeholders = ",".join(["?"] * len(old_msg_ids))
            cursor.execute(f'DELETE FROM pinned_messages WHERE message_id IN ({placeholders})', old_msg_ids)
            cursor.execute(f'DELETE FROM messages WHERE id IN ({placeholders})', old_msg_ids)
            deleted_messages = cursor.rowcount

        conn.commit()
        if deleted_messages or deleted_files:
            logger.info(
                f"Retention cleanup completed (days={days_to_keep}, messages={deleted_messages}, files={deleted_files})"
            )
        return {"messages": deleted_messages, "files": deleted_files}
    except Exception as e:
        logger.error(f"Retention cleanup error: {e}")
        return {"messages": 0, "files": 0}
    finally:
        close_thread_db()


def cleanup_empty_rooms():
    """멤버가 없는 빈 대화방 정리"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT r.id FROM rooms r
            LEFT JOIN room_members rm ON r.id = rm.room_id
            GROUP BY r.id
            HAVING COUNT(rm.user_id) = 0
        ''')
        empty_rooms = [row['id'] for row in cursor.fetchall()]
        
        if not empty_rooms:
            return 0
        
        for room_id in empty_rooms:
            cursor.execute('SELECT file_path FROM room_files WHERE room_id = ?', (room_id,))
            files = cursor.fetchall()
            for f in files:
                full_path = os.path.join(UPLOAD_FOLDER, f['file_path'])
                safe_file_delete(full_path)
            
            cursor.execute('DELETE FROM messages WHERE room_id = ?', (room_id,))
            cursor.execute('DELETE FROM pinned_messages WHERE room_id = ?', (room_id,))
            cursor.execute('DELETE FROM polls WHERE room_id = ?', (room_id,))
            cursor.execute('DELETE FROM room_files WHERE room_id = ?', (room_id,))
            cursor.execute('DELETE FROM rooms WHERE id = ?', (room_id,))
        
        conn.commit()
        logger.info(f"Cleaned up {len(empty_rooms)} empty rooms: {empty_rooms}")
        return len(empty_rooms)
    except Exception as e:
        logger.error(f"Cleanup empty rooms error: {e}")
        return 0
    finally:
        close_thread_db()
