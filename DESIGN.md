---
name: 사내 메신저
description: 사내망에서 오래 띄워 두고 쓰는 업무용 메신저
colors:
  primary: "#10B981"
  primary-fill: "#047857"
  primary-fill-hover: "#065f46"
  bg-dark: "#0F172A"
  bg-darker: "#020617"
  surface-dark: "#1E293B"
  text-dark: "#F8FAFC"
  text-muted-dark: "#94A3B8"
  bg-light-theme: "#F1F5F9"
  surface-light-theme: "#FFFFFF"
  text-light-theme: "#0F172A"
  text-muted-light-theme: "#475569"
  success: "#22C55E"
  danger-fill: "#dc2626"
  warning: "#F59E0B"
typography:
  body:
    fontFamily: "'Segoe UI', 'Noto Sans KR', -apple-system, BlinkMacSystemFont, 'Malgun Gothic', sans-serif"
    fontSize: "14px"
    lineHeight: 1.6
  caption:
    fontSize: "12px"
  title:
    fontSize: "16px"
    fontWeight: 600
rounded:
  xs: "4px"
  sm: "8px"
  md: "12px"
  bubble: "18px"
  modal: "20px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.primary-fill}"
    textColor: "#ffffff"
    rounded: "{rounded.sm}"
  button-primary-hover:
    backgroundColor: "{colors.primary-fill-hover}"
  message-bubble-sent:
    backgroundColor: "{colors.primary-fill}"
    textColor: "#ffffff"
    rounded: "18px 18px 6px 18px"
    padding: "12px 16px"
  room-item:
    rounded: "{rounded.md}"
    padding: "12px 14px"
  modal:
    rounded: "{rounded.modal}"
    padding: "28px"
---

# Design System: 사내 메신저

> 기존 CSS에서 뽑아 기록한 문서입니다. 비유와 분위기 설명은 사용자 확인 전의 `[추정]`입니다.

## Overview

**Creative North Star: "업무 책상 위의 조용한 도구"** `[추정]`

대화 내용이 주인공이고 화면 장치는 뒤로 물러납니다. 어두운 slate 바탕에 강조색 하나를 쓰며, 사용자가 그 색을 바꿀 수 있습니다.

**Key Characteristics:**

- 왼쪽 대화 목록과 오른쪽 대화 영역의 2단 구성
- 강조색은 선택·전송·주요 행동에만 사용
- 다크가 기본, 라이트 지원

## Colors

중립 slate 위에 교체 가능한 강조색 하나를 얹습니다.

### Primary

- **primary**: 아이콘, 링크, 포커스 테두리, 옅은 강조 배경. 흰 글자를 올리지 않습니다.
- **primary-fill**: 흰 글자를 올리는 면(버튼, 보낸 말풍선, 선택한 대화방, 활성 탭).

색 프리셋은 `static/css/tokens.css`의 `[data-color]`에서 `--primary`와 `--primary-fill`을 함께 정의합니다.

### Neutral

- **bg-dark / bg-darker / surface-dark**: 대화 영역, 사이드바, 떠 있는 면.
- 라이트 테마에서는 `--primary`가 `--primary-fill` 값으로 바뀌고, 보조 글자색은 `#475569`입니다.

### Named Rules

**The Fill Rule.** 흰 글자는 `--primary-fill` 또는 `#dc2626` 위에만 올립니다.

## Typography

**Body Font:** 시스템 글꼴 스택. 웹 글꼴을 내려받지 않습니다(폐쇄망).

### Hierarchy

- **Title** (600, 16px): 대화방 이름, 패널 제목
- **Body** (400, 14px, 1.6): 본문과 입력
- **Caption** (12px): 시간, 상태, 안내 문구

모바일에서 입력 요소는 16px 이상으로 둡니다(iOS 자동 확대 방지).

## Layout

- 데스크톱: 사이드바 340px + 대화 영역.
- 768px 이하: 목록과 대화를 번갈아 보여 줍니다. 사이드바는 `.active` 클래스로 여닫습니다.
- 높이는 `100dvh`를 씁니다.

## Elevation & Depth

면의 밝기 차이로 층을 나누고, 떠 있는 요소(모달, 메뉴, 토스트)에만 무채색 그림자를 씁니다.

- **Shadow Vocabulary:** `0 8px 32px rgba(0,0,0,0.4)`(떠 있는 면), `0 4px 15px -3px rgba(0,0,0,0.35)`(보낸 말풍선과 버튼).

## Shapes

작은 조각은 4px, 입력과 버튼은 8px, 목록 항목은 12px, 말풍선은 18px(꼬리 쪽 6px), 모달은 20px입니다. 아바타와 아이콘 버튼은 원형입니다.

## Components

- **Buttons:** 주요 행동은 `primary-fill`, 위험 행동은 `#dc2626`. 터치 환경에서 최소 44px.
- **Dialogs:** 네이티브 `<dialog>`와 `openModal`/`closeModal`. 확인·입력은 `uiConfirm`/`uiPrompt`.
- **Menus:** 대화방 메뉴는 `popover`, 방향키·Home·End·Esc 지원.
- **Toasts:** 옅은 전체 테두리와 아이콘으로 종류를 구분합니다.
- **Icons:** `templates/partials/icons.html`의 SVG 심볼. JS에서는 `uiIcon(name)`. 조작 요소에 이모지를 쓰지 않습니다.
- **Motion:** 등장은 `cubic-bezier(0.16, 1, 0.3, 1)`, 튕김 없음. 모션 감소 설정을 따릅니다.

## Do's and Don'ts

### Do:

- **Do** 흰 글자 면에는 `--primary-fill`을 씁니다.
- **Do** 클릭 가능한 것은 `<button>`으로 만듭니다. 안 되면 `role="button" tabindex="0" data-kbd-click`.
- **Do** 새 CSS 파일은 `templates/index.html`의 `<link>`와 `static/sw.js`에 함께 넣습니다.

### Don't:

- **Don't** `alert`/`confirm`/`prompt`를 씁니다.
- **Don't** 암호화를 E2E라고 표현합니다.
- **Don't** 둥근 상자 한쪽에만 두꺼운 색 띠를 두릅니다.
- **Don't** 튕기는 easing이나 색 번짐 그림자를 씁니다.
