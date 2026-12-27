# Project Audit

감사 일자: 2026-12-27
감사 범위: 기능 구현·런타임 안정성 (정확성, 동시성, 무결성, 복구, 보안 경계, 문서 정합성)
감사 방식: `README.md`·`AGENTS.md`·`claude.md`·`gemini.md`·`implementation_gap_review_2026-04-27.md`·`docs/BACKUP_RUNBOOK.md` 선독 → CodeGraph MCP로 진입점·핵심 모듈·호출 관계·상태 변경 추적 → 실제 코드·테스트 교차 검증 → pytest·`npm run check:js`·pyright 실행, 선별 재현 스크립트 실행
감사 수행 시 준수: 제품 코드 수정 없음, 운영 데이터 변경 없음, 패키지 설치 없음, 실행하지 않은 테스트 기재 없음 (2026-12-27 조치는 별도 변경 세트로 적용)

## Remediation Status (2026-12-27)

본 감사에서 지적된 6건과 문서·GAP 후속을 아래와 같이 조치했다.

| 항목 | 상태 | 검증 |
|---|---|---|
| ISSUE-001 복원 검증 `room_keys` 누락 | `scripts/verify_restore.py` 필수 테이블에 `room_keys` 추가, `README.md` 11종→12종 정정 | `tests/test_restore_local.py`에 실패 케이스 추가 |
| ISSUE-002 탈퇴 경로 회전 불가시 | `delete_user`에서 실패 방 수집 후 `key_rotation_failed` 감사 로그 기록 | `tests/test_user_deletion.py`에 감사 로그 케이스 추가 |
| ISSUE-003 보존 정책 시각차 | 파일은 메시지 수명 추종·고아 행만 UTC 판정으로 변경 | `tests/test_maintenance.py`에 잔존 케이스 추가 |
| ISSUE-004 미읽음 이중 계산 | `include_meta=0` 분기를 1 분기 규칙으로 통합, 미사용 import 제거 | `tests/test_messages_api_params.py`에 일치 케이스 추가 |
| ISSUE-005 투표 교체 경합 | `vote_poll`에 `BEGIN IMMEDIATE` 직렬화 + 조회 함수 미커밋 UPDATE 확정 | `tests/test_polls.py`에 병렬 투표 케이스 추가 |
| ISSUE-006 프로필 교체 순서 | DB 성공 후 구 파일 삭제, 실패 시 신 파일 정리 | `tests/test_profile_image_order.py` 신규 |
| OIDC 비밀번호 변경 안내 | SSO 연동 계정 실패 시 IdP 관리 문구 추가 | 기존 auth 테스트 유지 |
| 라이브 백업 경고 | `backup_local.py` 실행 중 서버 경고 + 런북 메모 | `tests/test_backup_local.py` 신규 |

> 참고: 루트에 2026-10-04자 `PROJECT_AUDIT.md`가 존재했고, 그 문서의 High/Low 이슈 6건과 확인된 Gap은 본 감사에서 해소 여부를 전수 재확인했다. 결과는 §4 앞의 "이전 지적 해소 상태"에 정리했으며, 본 문서는 그 후속 상태에 대한 새로운 원샷 감사로 기존 문서를 대체한다.

## 이전 지적 해소 상태 (2026-10-04 문서 대비)

| 이전 항목 | 현재 상태 |
|---|---|
| ISSUE-001 그린렛 커넥션 공유 | 해소. `app/models/base.py:32-52`가 `gevent.local` 기반 `_ConnectionLocal`로 교체됨 |
| ISSUE-002 탈퇴 첨부 참조 정리 | 해소. `app/models/users.py:483-493`에서 메시지 `file_path`·`file_name`을 함께 NULL 처리 |
| ISSUE-003 복원 WAL·서버 감지·스냅샷 | 해소. `scripts/restore_local.py`에 체크포인트·실행 중 서버 차단·형제 디렉토리 스냅샷이 들어 있음 |
| ISSUE-004 로테이션 실패 가시화 | 부분 해소. leave/kick은 경고 응답+감사 로그(`app/http/rooms.py:59-73, 224-234, 263-281`)를 갖추나, 탈퇴 경로는 best-effort로 남음 → 본 감사 [ISSUE-002]로 계승 |
| ISSUE-005 스캔 temp·purge | 해소. 예외 경로 정리(`app/upload_scan.py:242-251`), `quarantine/` 포함 purge(`app/upload_tokens.py:27-46`), 재시도·취소 API(`app/http/uploads.py:164-193`) 확인 |
| ISSUE-006 검색 LIKE 이스케이프 | 해소. 일반 검색 fallback에 `_like_escape`+`ESCAPE` 적용(`app/models/messages.py:441-471`) |
| OIDC 탈퇴 불가 | 해소. `oidc_confirm` 대체 경로(`app/http/auth.py:136-143`, `delete_user`의 SSO 면제) 확인 |
| limiter redis 폴백 경고 | 해소. `app/bootstrap/runtime.py:153-163`에 경고+폴백 명시 |
| 서버 배너 E2E 표기 | 해소. `server.py:81`이 "서버 관리형 방 키"로 정정됨 |

## 1. Executive Summary

프로젝트는 Flask + Socket.IO(gevent) 기반 사내 메신저다. 멤버십 기반 방 키 로테이션(`messages.key_version >= room_members.joined_key_version`), 서버 권위 소켓 이벤트, 업로드 토큰 1회성 소비, 삭제 첨부 검색 제외 등 핵심 계약이 구현되어 있고 회귀 테스트로 뒷받침된다. 이전 감사의 구조적 문제(그린렛 커넥션 공유, 복원 WAL 처리, 탈퇴 첨부)가 실제로 해소된 것을 코드와 테스트로 확인했다.

전체 위험도는 **단일 프로세스 기준 Medium**이다. 평상시 순차 사용에서는 데이터 유실 경로가 확인되지 않았다. 다만 복원 검증 스크립트가 방 키 테이블 부재를 통과시키는 문제(§4 [ISSUE-001])는 복구 신뢰를 직접 위협하므로 복원 절차를 돌리기 전에 먼저 고쳐야 한다.

가장 중요한 문제 3개:

1. `verify_restore.py`가 `room_keys` 테이블 부재를 검사하지 않아 깨진 백업도 `[OK]`로 통과시킨다 (Medium/Confirmed, 실행 재현).
2. 탈퇴 경로의 키 회전이 best-effort로 남아 실패해도 조용히 구 키가 유지된다 (Medium/Likely, 이전 ISSUE-004의 잔여분).
3. 보존 정책(`RETENTION_DAYS>0`) 사용 시 UTC 기준 업로드 시각과 KST 기준 메시지 시각의 차이로 파일이 메시지보다 먼저 지워져 깨진 첨부가 생긴다 (Low/Likely, 기본값 0이라 평소에는 dormant).

데이터 손상 가능성은 **조건부로만 존재**한다. 위 1번(복원 검증 우회 후 복원), 3번(보존 정책 사용 시)이 해당 조건이며, 통상 운영(기본 설정·순차 사용)에서는 유실 경로를 확인하지 못했다.

## 2. Project Understanding

목적: 사내 실시간 채팅(방·파일·핀·리액션·투표·검색·멘션), PySide6 서버 관리 GUI, PyInstaller 단일 실행 배포, SQLite + 로컬 `uploads/` 기반 단일 서버 우선 설계. 방 키는 서버가 관리하고 멤버 범위로 keyring을 전달하는 모델(서버-블라인드 E2E가 아님).

주요 진입점: `server.py` (GUI 기본, `--cli` 서버, `--worker` 런처) → `app/__init__.py::create_app()` → `app/factory.py::build_app()`.

핵심 모듈:

- `app/bootstrap/` — `runtime.py`(Flask·세션·StateStore·Redis 경고), `socketio_config.py`, `workers.py`(정리 워커), `hooks.py`(세션 강제·teardown·보안 헤더)
- `app/http/` — `auth.py`(가입·로그인·탈퇴), `rooms.py`(방·초대·강퇴·나가기), `messages.py`(조회·수정·삭제·검색·리액션), `uploads.py`(업로드·다운로드·파일 삭제), `collaboration.py`(핀·투표), `profile.py`, `public.py`(OIDC)
- `app/socket_events/` — `messages.py`(전송·수정·삭제·리액션), `rooms.py`·`features.py`(relay+rate limit), `presence.py`, `connection.py`, `shared.py`(세션 토큰·rate limit)
- `app/models/` — `rooms.py`(키 로테이션·`invite_members_with_key_rotation`), `messages.py`(가시성·검색), `users.py`(인증·탈퇴), `files.py`, `polls.py`, `base.py`(연결·초기화·보존 정책)
- `app/upload_tokens.py` + `app/state_store.py`(TTL 300초 1회성 토큰), `app/crypto_manager.py`(마스터키 기반 방 키 암호화), `app/oidc.py`

저장 방식: SQLite(WAL) 단일 파일 + `uploads/`(최상위 첨부, `profiles/`, `quarantine/`), Flask-Session 파일 캐시, StateStore(기본 in-memory, Redis 선택).

외부 의존성: Flask-SocketIO/gevent, pycryptodome, bcrypt(72바이트 상한 가드), PyJWT(선택 OIDC), ClamAV(선택, TCP), Redis(선택, 다중 워커용).

핵심 실행 흐름:

- `POST /api/upload → issue_upload_token(StateStore, TTL 300s) → socket send_message에서 consume(1회성) → create_message(+room_files) → new_message broadcast`
- `초대/나가기/강퇴/탈퇴 → rotate_room_key → emit room_security_updated(사용자별 keyring) → 프론트 키 갱신`
- `조회/검색/파일/핀/리액션/답장/읽음/다운로드/수정·삭제 = messages.key_version >= joined_key_version + 삭제첨부 제외 공유 조건`
- `server.py --cli → create_app → init_db → 정리 워커 → socketio.run`

## 3. Audit Coverage & Limitations

실제로 확인한 모듈: `app/http`(auth/rooms/messages/uploads/collaboration/profile/public/common), `app/models`(rooms/messages/users/files/polls/base), `app/socket_events`(messages/features/rooms/presence/connection/shared/state), `app/upload_tokens.py`, `app/state_store.py`, `app/crypto_manager.py`, `app/oidc.py`, `app/bootstrap`(runtime/workers/hooks), `app/control_api.py`, `app/server_launcher.py`, `app/utils.py`, `scripts/backup_local.py`·`restore_local.py`·`verify_restore.py`, `config.py`·`server.py`·`messenger.spec`, 프론트 소켓·업로드·메시지 런타임(발췌).

CodeGraph로 분석한 호출 관계: 진입점→팩토리→bootstrap/routes/sockets, `invite_members_with_key_rotation`·`rotate_room_key`·`can_user_see_message`·`consume_upload_token`·`delete_user`·`get_db`의 호출자와 영향 범위, `_is_localhost`·`update_last_read` 호출자, `uploaded_at`·`CURRENT_TIMESTAMP` 스키마. `static/js` 일부 확인은 CodeGraph 대신 저장소 내 검색으로 보완했다.

실행한 테스트(모두 당일 실행, 결과 인용):

- `pytest tests/test_project_audit_remediation.py tests/test_upload_tokens.py tests/test_user_deletion.py tests/test_restore_local.py -q` → **25 passed**
- `pytest tests -p no:cacheprovider --ignore=tests/test_browser_e2e.py -q` → **158 passed** (111.5초)
- `npm run check:js` (eslint + tsc) → **pass** (exit 0)
- `pyright app gui` → **0 errors, 0 warnings, 0 informations**
- 재현 스크립트 2건(`$env:TEMP/audit-20261227/`, 제품 코드 아님): `verify_restore`가 `room_keys` 없는 DB를 `[OK]`·exit 0으로 통과함을 확인, 단일선택 투표 150회 병렬 투표 시도에서 중복 투표 0건(재현 실패 → Likely 유지)

확인하지 못한 환경·외부 서비스: Redis 다중 워커 실제 구성, ClamAV 실연동 스캔, 실제 IdP 연동, PySide6 GUI 실기동(헤드리스), PyInstaller 빌드 산출물 실행, gevent 동시 부하 재현, Windows 부팅 자동실행·방화벽 경로, `test_browser_e2e.py`(실서버+브라우저 필요, 전체 실행에서 제외).

분석상 한계: 작업 트리에 UI 정비 중인 uncommitted 변경이 다수 포함되어 있어 감사 기준은 커밋이 아닌 작업 트리 현재 상태다. 동시성 2건([ISSUE-005] 투표 경합, [ISSUE-002] 탈퇴 회전 실패)은 코드 경로까지만 확정하고 런타임 재현에 제약이 있어 Likely로 표기했다. `archive/legacy-models/models_monolith.py` 등 레거시·디버그 스크립트는 런타임 미사용으로 취급하고 risk로 과장하지 않았다.

## 4. Findings

### [ISSUE-001] 복원 검증이 `room_keys` 부재를 통과시켜 깨진 백업에 `[OK]`를 준다

- 위치: `scripts/verify_restore.py:12-23` (`REQUIRED_TABLES`) / `app/models/base.py:407` (`room_keys` 정의)
- 심각도 및 우선순위: Medium / 높음 (복구 신뢰 직결이라 수정 순서상 최우선)
- 신뢰도: Confirmed
- 문제 및 발생 조건: 검증 스크립트의 필수 테이블 집합에 `room_keys`가 빠져 있다. `docs/BACKUP_RUNBOOK.md`가 요구하는 12종에는 `room_keys`가 포함되지만 스크립트는 11종만 검사한다. 구 스키마·부분 백업으로 `room_keys` 없이 복원해도 검증을 통과한다.
- 실제 영향: 방 키 해석 실패로 복원 후 기존 암호화 대화 내역을 읽지 못하는데 검증은 정상을 보고한다. 복구 실패를 사후에 발견하게 된다.
- 코드·테스트 근거: `verify_restore.py`의 `REQUIRED_TABLES`에 `room_keys`·`pinned_messages`·`message_reactions` 없음. 재현 스크립트 실행 결과: 11개 테이블만 있는 DB에 대해 `exit: 0` + `[OK] restore verification passed`.
- 반증 검토 및 보호 장치: 신규 백업(`backup_sqlite` 온라인 백업 API)은 정상 스키마를 통째로 복사하므로 평소에는 발현하지 않는다. `PRAGMA integrity_check`는 통과한다. 즉 문제는 백업 생성이 아니라 검증의 거짓 음성에 있다.
- 호출 관계 및 영향 범위: `restore_local.py → verify_restore.py` 수동 복원 절차 전체. `get_room_security_bundle`·`get_room_keyring` 등 방 키 조회 경로가 복원 후 실패한다.
- 권장 수정 방향: `REQUIRED_TABLES`를 런북 12종과 일치시키고(`room_keys` 포함), `rooms.key_version` 참조 무결성(키 버전별 행 존재)까지 검사한다.
- 회귀 테스트: `room_keys` 없는 임시 DB에 대한 검증 실행 → exit 1 + 누락 테이블 명시를 assert.

### [ISSUE-002] 탈퇴 경로의 키 회전이 best-effort로 남아 실패가 불가시하다

- 위치: `app/models/users.py:500-506` (`delete_user` 내 회전) / `app/http/auth.py:155-162` (무조건 `emit_room_security_updated`)
- 심각도 및 우선순위: Medium / 중간
- 신뢰도: Likely
- 문제 및 발생 조건: leave/kick 경로는 이전 감사의 수정으로 실패 시 경고 응답+감사 로그를 남기지만, 탈퇴 경로는 `rotate_room_key` 반환값을 검사하지 않고 HTTP 층에서 무조건 보안 갱신을 emit한다. 회전 실패 시 구 키로 방이 계속 운영되는데 누구도 알지 못한다.
- 실제 영향: 탈퇴자의 접근 자체는 차단되므로(멤버십 삭제+세션 무효화) 실질 노출은 제한적이다. 남은 것은 키 위생 실패의 불가시성으로, 이전 ISSUE-004와 같은 등급의 잔여분이다.
- 코드·테스트 근거: `users.py:506`의 반환값 미검사 호출, `auth.py:160-161`의 무조건 emit. leave/kick의 `_rotate_and_emit_room_security`+`key_rotation_failed` 감사 로그(`rooms.py:59-73, 224-234, 263-281`)와 대비된다.
- 반증 검토 및 보호 장치: 탈퇴자 재접근은 `sync_user_room_membership`·`emit_room_access_revoked`·세션 토큰 무효화로 차단됨을 확인했다. 따라서 정보 유출이 아니라 위생 실패의 침묵이 문제다.
- 호출 관계 및 영향 범위: `DELETE /api/me → delete_user → 잔존 멤버의 keyring`. 탈퇴자가 속했던 모든 방에 영향.
- 권장 수정 방향: leave/kick과 동일하게 회전 실패를 `key_rotation_failed` 감사 로그에 기록하고 응답에 보안 경고를 포함한다. 이미 있는 헬퍼를 재사용하면 변경이 작다.
- 회귀 테스트: 회전 강제 실패 주입 후 탈퇴 → 감사 로그 기록 + 경고 포함 응답을 assert.

### [ISSUE-003] 보존 정책 사용 시 파일이 메시지보다 먼저 지워져 깨진 첨부가 생긴다

- 위치: `app/models/base.py:681-721` (`cleanup_retention_data`) / `app/models/messages.py:66-67` (KST 생성 시각)
- 심각도 및 우선순위: Low / 중간
- 신뢰도: Likely
- 문제 및 발생 조건: `RETENTION_DAYS > 0`일 때만 동작한다. 파일 만료 기준인 `room_files.uploaded_at`은 SQLite `DEFAULT CURRENT_TIMESTAMP`(UTC)로 저장되고, 메시지 `created_at`은 앱이 KST 문자열로 기록한다. 절단 시각은 서버 로컬 `datetime.now()`다. 서버가 KST에서 돌면 파일은 메시지보다 약 9시간 먼저 만료 판정을 받는다.
- 실제 영향: 같은 시각에 올라온 파일의 바이트·행이 먼저 삭제되고 메시지의 `file_path` 참조가 남아 깨진 첨부가 된다(이전 ISSUE-002와 같은 증상). 메시지가 만료 연령에 도달하면 함께 지워져 스스로 치유된다.
- 코드·테스트 근거: `base.py:692`(UTC 컬럼과 비교), `messages.py:66-67`(KST 기록), `config.py:142`(기본값 0). 기본값이 0이라 통상 운영에서는 dormant다.
- 반증 검토 및 보호 장치: 다운로드는 `room_files` 조회에서 404로 우아하게 실패하고(`uploads.py:236-244`), `purge_expired_upload_tokens`도 참조 행 기준으로 동작해 2차 손상은 없다.
- 호출 관계 및 영향 범위: 유지보수 워커 → `cleanup_retention_data` → 잔존 멤버의 파일 메시지 렌더.
- 권장 수정 방향: 만료 비교를 한쪽 기준으로 통일한다(예: `uploaded_at` 대신 메시지 `created_at` 조인 기준, 또는 UTC now() 사용). 파일 삭제 시 해당 메시지의 `file_path`도 함께 NULL 처리하면 이중으로 안전하다.
- 회귀 테스트: 타임존 경계 부근의 파일+메시지 픽스처 → 보존 정리 후 메시지 `file_path IS NULL` 또는 파일·메시지 동시 삭제를 assert.

### [ISSUE-004] 읽음 개수가 초기 조회와 추가 조회에서 다르게 계산된다

- 위치: `app/http/messages.py:54-82` (두 분기) / 호출: `static/js/features/messages/runtime.js:189`, `static/js/services/socket/runtime.js:84`
- 심각도 및 우선순위: Low / 낮음
- 신뢰도: Likely
- 문제 및 발생 조건: `include_meta=1`(초기 진입)은 발신자 제외+`joined_key_version` 필터로 계산하고, `include_meta=0`(이전 내역 페이징·소켓 새로고침)은 전체 `last_read`를 `bisect`로 계산한다. 후자는 방을 볼 권한이 없는(늦게 가입한) 멤버의 `last_read=0`까지 미읽음에 더한다. 프론트가 두 경로를 모두 쓰므로 같은 메시지의 미읽음 수가 화면·시점에 따라 달라진다.
- 실제 영향: 읽음 배지 숫자 불일치. 권한 밖 노출은 없고 메시지 내용·가시성에는 영향이 없다.
- 코드·테스트 근거: `messages.py:58-65`의 멤버 필터 루프 vs `67-82`의 무필터 `bisect`. 두 프론트 호출처에서 `include_meta=0`을 명시 사용함을 확인했다.
- 반증 검토 및 보호 장치: 발신자 제외는 양쪽 다 처리한다. 차이는 가입 후 열람 불가 멤버의 취급에만 있다.
- 호출 관계 및 영향 범위: `GET /api/rooms/<id>/messages` → 채팅방 미읽음 표시.
- 권장 수정 방향: `include_meta=0` 분기에도 `joined_key_version` 필터를 적용하거나, 미읽음 계산을 한 헬퍼로 합친다.
- 회귀 테스트: 늦게 가입한 멤버가 있는 방에서 동일 메시지의 두 분기 응답 → `unread_count` 일치를 assert.

### [ISSUE-005] 단일선택 투표에서 동시 투표가 중복 득표가 될 수 있다

- 위치: `app/models/polls.py:121-168` (`vote_poll`)
- 심각도 및 우선순위: Low / 낮음
- 신뢰도: Likely
- 문제 및 발생 조건: 단일선택 투표는 `DELETE FROM poll_votes(사용자)` 후 `INSERT`로 교체한다. 두 요청이 같은 사용자로 서로 다른 옵션에 거의 동시에 들어오면 삭제-삽입 사이로 인터리빙되어 2행이 남는다. 복합 UNIQUE가 `(poll_id, option_id, user_id)`라 서로 다른 옵션은 막지 못한다.
- 실제 영향: 단일선택 투표의 1인 2표. 재투표하면 `DELETE` 후 1행으로 정리되므로 자가 치유된다.
- 코드·테스트 근거: `polls.py:152-164`의 비원자 교체. 재현 시도(임시 스크립트, 스레드 2개·150회 반복)에서는 중복 0건이라 Confirmed이 아닌 Likely로 둔다. 기존 `tests/test_message_interleaving.py`는 초대·전송·강퇴 경합만 다루고 투표 경합은 없다.
- 반증 검토 및 보호 장치: 복수선택 경합은 UNIQUE 위반으로 막히고, gevent 단일 스레드에서는 C 호출 사이에 양보점이 없어 실제 발현 확률이 낮다.
- 호출 관계 및 영향 범위: 투표 API·소켓 `poll_updated` 집계(`total_voters`·옵션별 득표).
- 권장 수정 방향: 교체 구간을 트랜잭션으로 묶거나(`BEGIN IMMEDIATE`+단일 commit), 단일선택에 `(poll_id, user_id)` UNIQUE를 추가해 DB가 보장하게 한다.
- 회귀 테스트: 배리어로 동기화한 병렬 투표 N회 → 매회 1행 + 총합 일치를 assert.

### [ISSUE-006] 프로필 이미지 교체가 DB 실패 시 기존 아바타를 깨뜨린다

- 위치: `app/http/profile.py:105-123` / `app/models/users.py:154-189` (`update_user_profile`)
- 심각도 및 우선순위: Low / 낮음
- 신뢰도: Likely
- 문제 및 발생 조건: 교체 순서가 구 파일 삭제 → 신 파일 저장 → DB 업데이트다. DB 업데이트가 예외로 실패하면(`update_user_profile`은 예외 시 False) 구 파일은 이미 없고 DB는 구 경로를 가리켜 아바타가 깨진다.
- 실제 영향: 아바타 404. 재업로드로 복구 가능하다. `DELETE /api/profile/image`도 같은 순서(파일 삭제 후 DB 갱신)라 동일 조건에서 DB와 디스크가 어긋난다.
- 코드·테스트 근거: `profile.py:106-112`(선삭제), `:118-123`(후갱신 실패 시 500), `users.py:187-189`(예외→False). DB 실패 자체는 드물어 실행 재현은 하지 않았다.
- 반증 검토 및 보호 장치: 신 파일 저장은 DB 갱신 전에 끝나므로 신 파일이 고아가 될 뿐 유출은 없다.
- 호출 관계 및 영향 범위: 프로필 이미지 조회·채팅방 발신자 이미지.
- 권장 수정 방향: DB 갱신 성공 후 구 파일 삭제로 순서를 바꾼다. 실패 시 신 파일을 정리한다.
- 회귀 테스트: `update_user_profile` 강제 실패 주입 후 교체 → 구 파일 존재 + DB 경로 불변을 assert.

## 5. Potential Functional Gaps

확인된 공백(코드·테스트로 확인):

- 병렬 투표 경합 회귀 테스트가 없다. `tests/test_message_interleaving.py`는 초대·전송·강퇴 경합만 다루고 [ISSUE-005]의 케이스는 없다.
- `verify_restore.py`는 런북 12종 중 11종만 검사한다. [ISSUE-001]의 직접 원인이다.
- 다중 워커 실시간 상태: `STATE_STORE_REDIS_URL` 없이 워커 2개 이상이면 접속 상태·토큰·rate limit이 워커별로 갈라진다. 경고 로그(`runtime.py:187-198`)는 있으나 강제하지 않는다. `REQUIRE_REDIS_STATE=1`은 StateStore에만 fail-fast를 건다.

가능성 높은 공백(코드 근거 강함, 실행 미확인):

- OIDC 전용 계정은 비밀번호 변경이 여전히 불가하다. `change_password`는 현재 비밀번호를 요구하고 SSO 면제 분기가 없어(`users.py:220-257`), 탈퇴와 달리 대체 경로가 없다. 다만 OIDC 계정의 로컬 비밀번호는 사실상 미사용이라 실효 가치는 낮다.
- 라이브 백업과 쓰기 경합: `backup_local.py`는 실행 중 서버 검사를 하지 않고 `uploads/`를 `copytree`로 복사한다. DB 백업은 온라인 백업 API라 정합적이지만, 복사 도중 커밋된 첨부의 바이트가 백업에 빠지면 복원 후 해당 파일이 영구 404가 된다. 양방향(바이트만 있고 행 없음)은 purge·404로 우아하게 처리된다.

검증 필요 가설(확인된 버그와 분리):

- 암호화 메시지 서버 검색 제외는 의도된 제약으로 보인다. 서버가 키를 보유한 구조상 기술적으로 가능하나 현재 설계상 UX 제약으로 기록한다. 초대 전 내역이 검색에서 빠지는 것은 가시성 규칙의 당연한 결과다.
- 메시지 동시 편집은 버전·충돌 감지 없이 last-write-wins다. 빈도·피해가 낮아 구조 개선 단계로 둔다.
- 암호화 메시지를 수정하면 `key_version`이 현재 방 버전으로 올라가(`messages.py:353-356`) 원본을 볼 수 없던 신규 멤버에게 수정본이 보이게 된다. 작성자 본인의 재게시로 볼 수도 있어 의도 확정 전에는 결함으로 단정하지 않는다.

## 6. Documentation Mismatches

- `scripts/verify_restore.py`의 필수 테이블 11종과 `docs/BACKUP_RUNBOOK.md`의 12종(`room_keys` 포함) 불일치 (Confirmed). [ISSUE-001]의 직접 원인이며 런북 쪽이 맞다. 심각도는 ISSUE-001을 따른다.
- `README.md` "복원 무결성 검증" 항목의 "필수 테이블 11종" 표기와 그 아래 12개 목록의 개수 불일치 (Confirmed, 정보성).
- 버전 표기 분산: `config.py`·`server.py` 배너 `v4.36` vs `package.json`·`messenger.spec` 산출물명 `4.36.4` (Confirmed, 정보성). 동작 영향 없음.
- 없음이 확인된 항목: `messenger.spec`의 hiddenimports·포장 데이터는 현행 런타임 분할(`app.*` + `docs/BACKUP_RUNBOOK.md`)과 일치한다. 서버 배너의 E2E 표기는 정정되어 있다. 백업 런북의 절차·스모크 체크는 현행 코드와 일치한다.

## 7. Recommended Fix Plan

### 즉시 (다음 복원·릴리스 전)

1. [ISSUE-001] `verify_restore.py` 필수 테이블을 런북과 일치(`room_keys` 포함). 의존 없음, 난이도 낮음. 기존 `tests/test_restore_local.py`에 케이스 1개 추가.
2. [ISSUE-002] 탈퇴 경로에 leave/kick과 동일한 회전 실패 가시화(감사 로그+경고). 의존 없음, 난이도 낮음.

### 안정성 개선

3. [ISSUE-003] 보존 정책 시각 기준 통일 + 파일 삭제 시 메시지 참조 정리. `RETENTION_DAYS>0` 배포와 함께, 난이도 중간.
4. [ISSUE-006] 프로필 이미지 교체 순서 변경(DB 성공 후 구 파일 삭제). 의존 없음, 난이도 낮음.
5. [ISSUE-004] 미읽음 계산 헬퍼 통합. 의존 없음, 난이도 낮음.
6. [ISSUE-005] 단일선택 투표 교체 원자화(트랜잭션 또는 UNIQUE 추가). 의존 없음, 난이도 중간.
7. OIDC 계정 비밀번호 변경 경로 정책 결정(지원 vs 명시적 미지원 안내). 난이도 낮음.

### 구조 개선

8. `archive/legacy-models/` 정리(현행 `app/models/*` 단일화 유지, 문서에 dead-code 선언). 난이도 낮음.
9. 백업 절차에 실행 중 서버 안내(복원과 동일 수준의 사전 경고) + uploads 복사 원자성 메모. 난이도 낮음.
10. Playwright 등 경량 E2E smoke(방 전환·키 로테이션·핀-파일 삭제 동기화). JS 핵심 계약이 eslint/tsc에만 의존 중. 난이도 중간.

## 8. Test Recommendations

- 단위: `vote_poll` 단일선택 교체 원자성, `update_user_profile` 실패 시 파일 보존, `_like_escape` FTS·fallback 동등성, `can_user_see_message` 파라미터화(초대 전후·삭제 첨부).
- 통합: `room_keys` 없는 DB에 대한 복원 검증 실패, 회전 강제 실패 주입 탈퇴 → 감사 로그, 보존 정책 드라이런(타임존 경계 픽스처), 프로필 교체 실패 주입.
- E2E: 초대→신규 멤버 초대 전 비가시→신규 메시지 가시 전구간, 업로드→토큰 재사용 거부→메시지 실패 시 orphan 정리, 핀-파일 삭제 시 `message_deleted`+`pin_updated` 동시 수신.
- 동시성: 병렬 단일선택 투표(배리어 동기화), gevent 그린렛 병렬 초대·전송(기존 커버리지 유지), maintenance purge와 업로드 경합.
- 플랫폼별: Windows(GUI, gevent 미적용) vs Linux(CLI, gevent) 동일 시나리오 비교, 한글 파일명·보안 솔트 경로의 OS별 동작.
- `test_browser_e2e.py`는 실서버+브라우저가 필요해 기본 실행 제외가 타당하다. 제외 사유를 게이트 문서에 명시 유지.

## 9. Final Assessment

| 영역 | 평가 | 근거 |
|---|---|---|
| 기능 정확성 | 양호 | 핵심 계약·토큰·서버 권위 이벤트가 구현+회귀 테스트됨. 읽음 개수·투표 경합 등 조건부 결함만 잔존 |
| 런타임 안정성 | 양호 | 그린렛 커넥션·초대 원자성이 해소됨. 탈퇴 회전 best-effort만 잔존 |
| 데이터 무결성 | 보완 필요 | 복원 검증 우회([ISSUE-001])와 보존 정책 시각차([ISSUE-003])가 조건부 위험 |
| 오류 복구 | 양호 | 복원 WAL·서버 감지·스냅샷이 갖춰짐. 검증 스크립트만 구멍 |
| 호환성 | 양호 | Windows GUI/CLI 분기·UTF-8·경로 헬퍼 존재. GUI 실기동·빌드 산출물은 미검증 |
| 테스트 신뢰도 | 양호 | 158 passed + targeted 25 passed + eslint/tsc + pyright 무오류. 투표 경합·복원 테이블 커버리지만 부족 |

실제로 먼저 수정할 문제 3개:

1. **[ISSUE-001] 복원 검증 `room_keys` 누락** — 실행으로 확인한 거짓 음성이다. 복구는 실패가 곧 데이터 손실이므로 순서상 최우선이다.
2. **[ISSUE-002] 탈퇴 경로 회전 불가시** — leave/kick에 이미 있는 패턴을 재사용하면 작게 고칠 수 있다.
3. **[ISSUE-003] 보존 정책 시각차** — 기본값 off라 급하지 않지만, 정책을 켜는 순간 깨진 첨부가 생기므로 켜기 전 필수다.

## Round-2 Audit & Remediation (2026-12-27)

1차 조치 후 같은 방식으로 2차 감사를 수행하고, 남은 범위 중 안전하게 마무리할 수 있는 항목을 처리했다. 제품 코드는 위 표(1차)와 아래 표(2차)의 범위로만 수정했다.

### 2차 신규 발견 및 조치

| 항목 | 내용 | 조치 |
|---|---|---|
| ISSUE-101 세션 고정 | Flask-Session 0.8 기본 `SESSION_USE_SIGNER=False`라 로그인 전 sid 심기가 가능했다 (Confirmed) | 로그인·OIDC 콜백에서 `rotate_session_id()`로 sid 교체, 구 항목 best-effort 정리 |
| ISSUE-102 API 오류 HTML 응답 | `errorhandler`가 없어 `/api` 404·413 등이 HTML로 나갔다 (Confirmed) | `app/bootstrap/hooks.py`에 `/api`·`/uploads` JSON 핸들러(400/401/403/404/405/413/429/500) 추가, 비-API 경로는 기존 동작 유지 |
| ISSUE-103 OIDC 평문 HTTP 무경고 | JWKS·메타데이터·userinfo를 `http://`로 가져와도 경고가 없었다 (Confirmed) | `_fetch_json`에 평문 HTTP 경고 로그 추가 |
| 데드코드 | `archive/legacy-models/`·`migrate_db.py`가 어디에서도 참조되지 않음을 확인 | `git rm`으로 제거 (테스트·스펙·문서 참조 없음) |
| 반증·유지 항목 | 세션 서명 없이도 sid 추측은 불가하고 로그인 후 세션 토큰 검사가 있어 피해는 고정에 한정됨. 메시지 수정 시 `key_version` 상승은 작성자 재게시로 보아 설계로 유지. Playwright E2E는 브라우저 의존으로 계속 제외 | 추가 수정 없음 |

### 2차 검증

- `pytest tests --ignore=tests/test_browser_e2e.py -q` → **170 passed**, targeted 3종 → **19 passed**, `npm run check:js` pass, `pyright app gui` 0 errors, `ruff check app/ scripts/ tests/` pass (당일 실행)

### 남은 범위

- `tests/debug_*.py`·`check_db.py` 등 루트·테스트 디버그 스크립트는 동작 확인용으로 남긴다.
- 다중 워커 Redis 실연동·ClamAV 실연동·실제 IdP·GUI 실기동·PyInstaller 산출물 실행은 계속 미검증으로 남는다.
- 2026-12-27 UI/UX 2차: 위 본문의 `static/js/experimental/` 언급은 과거 기록이며 해당 디렉토리는 삭제했다. 상세는 `docs/UI_UX_AUDIT_AND_PLAN.md` 6장.
