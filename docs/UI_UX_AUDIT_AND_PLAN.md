# UI/UX 점검 및 개선 계획

- 작성일: 2026-12-27
- 대상: 웹 UI (`templates/`, `static/css/`, `static/js/`). PySide6 서버 GUI는 문구 1건만 포함.
- 방법: `impeccable` audit 기준(접근성·성능·테마·반응형·구현 일관성), Modern Web Guidance
  (`dialog`, `accessibility`, `forms`, `motion`, `ime-safe-enter-submit`, `dark-mode`,
  `form-fields-automatically-fit-contents`), 격리 서버의 Playwright 캡처(데스크톱 1280, 모바일 390)

## 1. 점검 점수 (개선 전)

| 영역 | 점수 (0~4) | 핵심 문제 |
|---|---|---|
| 접근성 | 1 | `div` 버튼, 레이블 없는 입력, 포커스 관리 없는 모달 |
| 성능 | 3 | 대체로 양호. CSS `@import` 7단 체인 |
| 테마 | 2 | 흰 글자 + 밝은 강조색 대비 미달, 라이트 모드 검색창 판독 불가 |
| 반응형 | 1 | 모바일 첫 화면에서 사이드바를 열 수 없음 |
| 구현 일관성 | 2 | 이모지 아이콘, 죽은 기능, 사실과 다른 암호화 문구 |
| **합계** | **9/20** | Poor |

## 2. 발견 사항

### P0 (작업 불가)
| ID | 문제 | 위치 |
|---|---|---|
| P0-1 | 모바일에서 대화방을 선택하기 전에는 `☰`가 숨겨져 목록·새 대화에 접근 불가 | `templates/partials/app_shell.html`, `static/css/layout.css` |

### P1 (주요)
| ID | 문제 | 위치 |
|---|---|---|
| P1-1 | UI/서버 GUI가 "E2E(종단간) 암호화, 서버에서 볼 수 없음"으로 표기. 실제는 서버 관리형 방 키 | 템플릿, `gui/window/main_window.py` |
| P1-2 | 모달이 `div` + 클래스 토글: 포커스 가두기·복귀·배경 비활성화 없음 | `templates/partials/modals.html` |
| P1-3 | 탈퇴 비밀번호를 `prompt()`로 받아 평문 노출, 메시지 수정 `prompt()`는 줄바꿈 소실 | `features/profile`, `features/messages` |
| P1-4 | 대화방·메뉴·색상·리액션 등이 키보드로 조작 불가 | 여러 runtime, 템플릿 |
| P1-5 | 한글 IME 조합 중 Enter 처리 없음 (`keypress` 의존) | `bootstrap/runtime.js`, 멘션, 채팅 검색 |
| P1-6 | 강조색 위 흰 글자 대비 2~3:1 (WCAG 1.4.3 미달) | `static/css/tokens.css` |
| P1-7 | 로그인/가입 폼: `label for`·`autocomplete` 없음, 아이디 칸 Enter 미동작 | `auth_panel.html` |
| P1-8 | 복호화 실패 문구가 `\x..` 이스케이프 때문에 깨진 글자로 표시 | `features/messages/runtime.js` |

### P2 (불편)
| ID | 문제 |
|---|---|
| P2-1 | 방 생성 후에도 "대화방이 없습니다" 문구가 남음 |
| P2-2 | 라이트 모드 검색창이 어두운 회색 배경 + 흐린 글자 |
| P2-3 | 대화방 이름에 `🏠`, 헤더에 `🔒`가 임의로 붙음 |
| P2-4 | 입력창 안쪽에 이중 테두리, 모바일에서 placeholder 잘림 |
| P2-5 | 이모지를 아이콘으로 사용 (OS마다 다르게 보임, `👤➕` 줄바꿈) |
| P2-6 | 이름 변경·고정·알림 실패가 콘솔에만 기록됨 |
| P2-7 | 스프링(overshoot) 이징, `100vh` 사용, `color-scheme` 미선언, 테마 깜빡임 |
| P2-8 | hover 전용 메시지 액션, 작은 터치 대상 |

### P3 (후속 과제 — 2차 작업에서 처리, 6장 참고)
| ID | 문제 | 제안 |
|---|---|---|
| P3-1 | `initRoomContextMenu`, `initRoomDragDrop`이 정의만 있고 호출되지 않음 | 켤지 삭제할지 결정 |
| P3-2 | `features.css` 약 5,000줄에 덮어쓰기 규칙 누적 | 컴포넌트별 분리 |
| P3-3 | CSS `@import` 체인 | 빌드 없이 `<link>` 나열 또는 병합 |
| P3-4 | `static/js/experimental/`은 로드되지 않는 코드 | 삭제 검토 |
| P3-5 | `PRODUCT.md`/`DESIGN.md` 부재 | `/impeccable init` |

## 3. 개선 계획

| 단계 | 내용 | 대응 ID |
|---|---|---|
| 1. 구조 | `<dialog>` 전환, `dialogs.js`(열기/닫기/확인/입력), 시맨틱 랜드마크, 폼 정비 | P1-2, P1-3, P1-4, P1-7 |
| 2. 동작 | IME 안전 Enter, 키보드 활성화, 오류 토스트, 빈 상태 정리 | P1-5, P1-8, P2-1, P2-6 |
| 3. 시각 | 대비 토큰, SVG 아이콘, 입력창·검색창, `color-scheme` | P1-6, P2-2~P2-5, P2-7 |
| 4. 반응형 | 모바일 목록↔대화 전환, `dvh`, 터치 대상 | P0-1, P2-8 |
| 5. 마무리 | 사실에 맞는 암호화 문구, 서비스 워커 캐시 갱신, 문서 동기화 | P1-1 |

### 유지해야 하는 계약
- 방 키/권한/소켓 이벤트 계약(`CLAUDE.md`의 Current Baseline)은 변경하지 않는다.
- 기존 DOM `id`와 `window.*` 전역 함수 이름은 유지한다.
- 빌드 도구를 추가하지 않는다. 바닐라 JS/CSS를 유지한다.

### 브라우저 지원
Chrome/Edge/Whale/Firefox/Safari 최신 계열. `<dialog>`는 그대로 사용하고, `field-sizing`,
`accent-color` 등은 점진적 향상으로만 사용한다.

## 4. 검증
1. `npm run check:js`
2. `pytest tests -q`
3. `pytest tests/test_feature_risk_review_implementation.py tests/test_upload_tokens.py tests/test_project_audit_remediation.py -q`
4. `pyright app gui`
5. 격리 서버에서 데스크톱/모바일 화면, 대화상자 포커스, 키보드 조작 확인

## 5. 진행 결과 (2026-12-27)

P0~P2 항목을 모두 반영했다. 개선 후 점수는 재감사를 돌리지 않아 매기지 않는다.

점검표에 없었으나 구현 중 확인해 고친 결함:

| 문제 | 조치 |
|---|---|
| `features.css`가 모바일 사이드바를 `left:-100%`로 고정해 `☰`가 동작하지 않음 | `ui.css`에서 위치 복원 |
| 리액션 배지 `onclick` 안의 따옴표가 속성을 끊어 클릭 불가 | 이스케이프 처리 |
| 여러 줄 메시지가 한 줄로 합쳐져 표시 | `white-space: pre-wrap` |
| 대화 내 검색 바에 스타일이 전혀 없음 | 스타일 추가 |
| 관리자 목록의 이름이 세로로 깨짐 | 버튼 폭 수정 |
| 대화방 메뉴가 헤더 버튼을 덮고 선택 후에도 남음 | 위치 고정, 선택 시 닫기 |

검증 결과:

- `npm run check:js` 통과
- `pytest tests -q`: 158 passed, 2 skipped
- 회귀 3개 파일: 19 passed
- `pyright app gui`: 0 errors
- 격리 서버 브라우저 확인: 대화상자 열기/닫기/포커스 복귀, 키보드 조작, IME 조합 Enter, 가입·로그인, 모바일 전환
- 미검증: `RUN_LIVE_E2E=1` 라이브 E2E 2건은 로컬 루프백 차단(BLOCKED)으로 skip, 스크린 리더, 실제 모바일 기기, Safari/Firefox, 서버 GUI 문구 화면

`impeccable detect` 잔여 경고(답장 인용선 등 한쪽 테두리, 타이핑 점 등 bounce 애니메이션)는 P3로 남긴다.

## 6. 2차 작업: 남은 항목 처리 (2026-12-27)

| ID | 처리 |
|---|---|
| P3-1 | 대화방 컨텍스트 메뉴와 드래그 정렬을 연결했다. 고정 방은 위에 두고 같은 그룹 안에서만 옮긴다. 키보드(방향키·Home·End·Esc·`Shift+F10`), 대화방 설정 메뉴의 위/아래 이동, "최근 대화순으로 정렬"을 함께 넣었다. 순서는 계정별 `localStorage`에 저장한다. |
| P3-2 | 죽은 규칙 94개, 덮어써진 선언 232개, 규칙 72개, 쓰지 않거나 중복된 keyframes 24개를 지우고 `features.css`를 `static/css/features/` 6개 파일로 나눴다. 정리 전후 30개 화면 상태의 계산된 스타일이 같음을 확인했다. |
| P3-3 | `@import`를 `<link>` 목록으로 바꿨다. `style.css`, `themes.css` 삭제, 서비스 워커 캐시 `messenger-v6`. |
| P3-4 | `static/js/experimental/` 삭제, ESLint·jsconfig 설정 정리. |
| P3-5 | `PRODUCT.md`, `DESIGN.md` 작성. 확인되지 않은 내용은 `[추정]` 표시. |
| 경고 | 튕김 애니메이션, 한쪽 색 띠, 색 번짐 그림자를 고쳤다. 렌더링 페이지 `impeccable detect` anti-pattern 0건. 격자 배경은 사용자가 고르는 채팅 배경이라 유지한다. |

작업 중 추가로 확인해 고친 결함:

| 문제 | 조치 |
|---|---|
| 헤더의 "나가기" 버튼이 클릭 이벤트를 대화방으로 넘겨 `/api/rooms/undefined/leave`를 호출 (1차 점검에서 놓침) | 인자 없이 호출 |
| 모바일 목록 여닫기 규칙이 3곳에서 충돌하고, 열리지 않는 오버레이 코드가 남아 있음 | `responsive.css`로 통합, `.active` 하나만 사용, 죽은 JS 삭제 |
| 라이브 E2E가 늘 skip: 서버 로그 파이프를 비우지 않아 서버가 멈춤 | 로그를 파일로 기록 |
| 브라우저 E2E의 문자열 `wait_for_function`이 CSP(`unsafe-eval` 금지)에 막힘 | locator 대기로 교체 |
| 서버 GUI 포트 입력칸의 증감 버튼이 그려지지 않음 | 버튼 제거 (입력·방향키·휠) |
| `responsive.css` 끝의 닫히지 않은 주석 | 삭제 |

검증:

- `axe-core` 4.14: 인증, 대화, 대화상자, 메뉴 화면(다크/라이트)에서 위반 0건
- Chromium, Firefox, WebKit: 메뉴, 드래그 정렬, 대화상자, 메시지 수정, 모바일 전환
- `RUN_LIVE_E2E=1` 라이브 E2E 2건 통과
- 서버 GUI: 850x750, 800x700 렌더링에서 암호화 문구가 잘리지 않음
- 미검증: 스크린 리더, 실제 모바일 기기(길게 누르기 포함), 실제 Safari·macOS·Linux

## 7. 3차 작업 (2026-12-28)

| 문제 | 조치 |
|---|---|
| 메시지 답장·수정·삭제 버튼이 hover 전 `display:none`이라 키보드로 도달 불가 (1차 기록의 P2-8은 이때까지 미해결이었다) | 투명하게만 숨김 |
| 메시지 메뉴가 `Esc`만 처리 | 열면 첫 항목에 포커스, 방향키·Home·End·Tab, 닫으면 원래 위치로 복귀 |
| 대화방 설정 메뉴가 `Esc`로 닫히지 않음 | `Esc`로 닫고 버튼에 포커스 |
| 메뉴·버튼·대화상자 제목의 이모지 아이콘 (P2-5 잔여) | SVG 심볼(`uiIcon`)로 교체. 리액션과 이모지 선택기는 내용이므로 유지 |
| 서버 GUI 흰 글자 대비 미달, 비활성 "서버 중지"가 빨갛게 표시 | `gui/styles/qss.py` 색 보정 |

검증: `axe-core` 위반 0건, 키보드 메뉴 조작 확인. 미검증 항목은 6장과 같다.
