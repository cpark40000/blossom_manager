# 블라썸 풋살 동호회 관리 웹 — 시스템/프로그램/DB 연계 청사진

> 문서 목적: 모바일 중심 풋살 동호회 관리 웹을 실제 구현하기 전에 필요한 프로그램, 데이터베이스, 서비스 간 연결 방식과 기술 선택 기준을 명확히 정의한다.
>
> 기준: 2026-08-29 / 소규모~중규모 동호회 운영을 우선하며, 불필요한 분산 시스템은 초기에 도입하지 않는다.

---

## 1. 제품 목표

블라썸 관리 페이지의 핵심은 단순 일정 앱이 아니라 **“캘린더를 중심으로 출석·당번·통계가 자동 연결되는 동호회 운영 시스템”**이다.

핵심 흐름은 다음과 같다.

1. 관리자가 캘린더에 훈련/강습/친선경기/대회 일정을 만든다.
2. 일정 상세에서 장소, 시간, 강습 여부, 메모 등을 관리한다.
3. 당일 단체사진을 업로드한다.
4. 얼굴 인식 결과로 참석 후보가 자동 생성된다.
5. 관리자가 후보 명단을 클릭하여 수정·확정한다.
6. 확정 출석 기록이 월간 출석률, 출석왕, 당번 통계에 자동 반영된다.
7. 조끼/물 당번 기록 역시 이벤트 단위로 저장되고 개인별 누적 횟수가 자동 계산된다.

중요한 설계 원칙은 **“자동 판정 → 관리자 확인 → 확정 데이터 저장”**이다. 얼굴 인식 결과를 바로 공식 출석 기록으로 저장하지 않는다.

---

# 2. 권장 전체 아키텍처

## 2.1 초기 버전 권장 구조

```mermaid
flowchart TD
    U[모바일 브라우저 / PWA] --> FE[Next.js Web App]
    FE --> API[FastAPI Backend]
    API --> DB[(PostgreSQL)]
    API --> OBJ[Object Storage]
    API --> FACE[Face Recognition Service]
    FACE --> OBJ
    FACE --> DB
    API --> JOB[Background Job]
    JOB --> FACE

    FE --> AUTH[Authentication]
    AUTH --> API
```

### 핵심 구성

| 영역 | 권장 기술 | 역할 |
|---|---|---|
| 모바일 웹 | Next.js + TypeScript | 사용자 UI, 모바일 반응형/PWA |
| UI | Tailwind CSS + shadcn/ui 등 | 일정/카드/폼 UI |
| 캘린더 | FullCalendar 또는 React Big Calendar 계열 | 월/주/일 일정 UI |
| API | FastAPI | 업무 규칙, DB 접근, 권한, 통계 API |
| DB | PostgreSQL | 회원, 이벤트, 출석, 당번, 정책, 통계 원천 데이터 |
| ORM | SQLModel 또는 SQLAlchemy | Python ↔ PostgreSQL 연결 |
| 사진 저장 | S3 호환 Object Storage | 단체사진, 프로필 사진 등 |
| 얼굴 인식 | Python CV 서비스 | 얼굴 검출/임베딩/매칭 |
| 비동기 작업 | 초기: FastAPI BackgroundTasks 또는 DB Job Table | 사진 분석 작업 |
| 확장 시 작업 큐 | Redis + RQ/Celery 또는 RabbitMQ | 분석량 증가 시 도입 |
| 인증 | Supabase Auth / Auth.js / 자체 JWT 중 선택 | 로그인/세션/권한 |
| 배포 | Vercel(Frontend) + API 서버 + Managed PostgreSQL | 운영 환경 |

---

# 3. 가장 현실적인 초기 기술 조합

## 권장안 A — 개발 편의성과 유지보수 균형

### Frontend

- Next.js
- TypeScript
- Tailwind CSS
- PWA 설정

### Backend

- Python 3.12+
- FastAPI
- SQLModel 또는 SQLAlchemy
- Alembic

### Database / Auth / Storage

- PostgreSQL
- Supabase 사용 가능
  - PostgreSQL
  - Auth
  - Storage

### AI

- 별도 FastAPI worker/service
- OpenCV
- 얼굴 검출 모델
- 얼굴 임베딩 모델
- cosine similarity 기반 후보 검색

이 구성이 좋은 이유는 **CRUD/회원/캘린더/통계는 일반 웹 시스템으로 처리하고, Python이 필요한 얼굴 인식만 별도 서비스로 격리할 수 있기 때문**이다.

---

# 4. 왜 모바일 앱보다 PWA로 시작하는가

현재 요구 기능은 네이티브 앱 기능에 크게 의존하지 않는다.

PWA로 구현하면:

- iPhone/Android 모두 URL 하나로 사용 가능
- 홈 화면 추가 가능
- 앱스토어 등록 불필요
- 빠른 업데이트 가능
- 관리자와 회원이 동일 코드 사용 가능
- 개발/유지 비용 감소

향후 Push Notification이 핵심 기능이 되거나 네이티브 카메라/백그라운드 기능이 많이 필요할 때 React Native/Flutter 앱으로 확장할 수 있다.

---

# 5. 사용자 및 권한 설계

시스템 권한과 동호회 직책을 분리한다. 시스템 권한은 접근 제어용이며, 감독·코치·주장·부주장·총무처럼 임기가 있거나 변경될 수 있는 직책은 별도 이력으로 관리한다.

## ADMIN

- 모든 데이터 및 시스템 설정 관리
- 회원·계정 생성, 비활성화, 권한 변경, 운영진 직책 임명
- 모든 이벤트 수정·삭제, 공식 출석 확정, 얼굴 등록 승인, 출석왕 정책 변경

## OPERATOR

- 운영진 역할. 감독·코치·주장·부주장·총무에게 부여한다.
- 회원 추가·수정, 일정 생성 및 모든 일정 수정·삭제, 사진 등록
- 공식 출석 수정·확정, 조끼/물 사전 당번 지정·변경, 운영 통계 조회

## MEMBER

- 일정 생성, 본인이 만든 일정 수정·삭제, 일정 조회
- 사진 등록, 본인 출석 기록·통계 확인
- 일정 상세에서 조끼·물 실제 수행자를 기록·수정. 사전 당번 배정은 변경할 수 없다.
- 참석 예정 여부 입력(추가 기능)
- 개인정보/얼굴 인식 동의 관리

직책은 `DIRECTOR`, `COACH`, `CAPTAIN`, `VICE_CAPTAIN`, `TREASURER`로 관리한다. 주장·부주장·총무의 연간 교체는 기존 직책 행에 종료일을 기록하고 새 직책 행을 추가한다. 감독·코치를 출석률·출석왕에서 제외할지는 별도 설정으로 관리한다.

회원 가입은 공개하지 않는다. `ADMIN`이 회원과 계정을 생성한 뒤 임시 비밀번호 또는 일회용 초대 링크를 전달하고, 최초 로그인 시 비밀번호 변경을 요구한다. 탈퇴·휴면은 계정을 즉시 삭제하지 않고 비활성화해 출석·당번 이력을 보존한다.

---

# 6. 데이터베이스 핵심 구조

## 6.1 members

회원 기본 정보.

```text
members
- id UUID PK
- name
- nickname
- system_role: ADMIN | OPERATOR | MEMBER
- status
- joined_at
- birth_year nullable
- profile_image_url nullable
- exclude_from_attendance_rate boolean
- created_at
- updated_at
```

`exclude_from_attendance_rate=true`를 감독/코치 등에 적용하면 월간 출석률 계산에서 제외할 수 있다.

## 6.1.1 member_positions

동호회 직책 및 임기 이력. 시스템 권한과 분리한다.

```text
member_positions
- id UUID PK
- member_id FK
- position: DIRECTOR | COACH | CAPTAIN | VICE_CAPTAIN | TREASURER
- started_at
- ended_at nullable
- assigned_by FK
- created_at
```

## 6.1.2 accounts

관리자가 발급하는 로그인 계정.

```text
accounts
- id UUID PK
- member_id FK UNIQUE
- login_id UNIQUE
- password_hash
- must_change_password boolean
- status: ACTIVE | INACTIVE
- invited_at nullable
- last_login_at nullable
- created_at
- updated_at
```

---

## 6.2 events

캘린더의 핵심 테이블.

```text
events
- id UUID PK
- title
- event_type
- start_at
- end_at
- venue_id nullable
- venue_text nullable
- description nullable
- is_official_attendance boolean default false
- lesson_enabled boolean
- lesson_weight numeric default 0.5
- status
- created_by
- created_at
- updated_at
```

### event_type 예시

```text
TRAINING
LESSON
FRIENDLY_MATCH
TOURNAMENT
MEETING
ETC
```

강습 +0.5 규칙처럼 이벤트 하나가 여러 속성을 동시에 가질 수 있으므로 `event_type` 하나만으로 모든 규칙을 표현하지 말고 `is_official_attendance`, `lesson_enabled`, `attendance_weight` 같은 별도 속성을 사용할 수 있게 설계한다. 일정 등록·수정 화면에서 “출석왕·출석 통계에 포함하는 공식 일정”을 명시적으로 선택한다. 친선경기·번개·대회는 기본적으로 선택하지 않는다.

---

## 6.3 venues

구장 정보.

```text
venues
- id
- name
- address
- latitude nullable
- longitude nullable
- phone nullable
- parking_info nullable
- memo nullable
```

이벤트에서 매번 구장 정보를 직접 입력하지 않고 재사용할 수 있다.

---

## 6.4 attendance_records

**공식 출석 기록의 단일 진실 소스(Single Source of Truth)**.

```text
attendance_records
- id
- event_id FK
- member_id FK
- status
- source
- confidence nullable
- attendance_score
- confirmed_by nullable
- confirmed_at nullable
- created_at
- updated_at

UNIQUE(event_id, member_id)
```

### status

```text
PRESENT
ABSENT
LATE
EXCUSED
UNKNOWN
```

### source

```text
FACE_AUTO
MANUAL
RSVP
IMPORT
```

얼굴 인식 결과가 수정되어도 `source=FACE_AUTO`를 유지하고 관리자가 확정했다는 이력을 별도로 보존한다.

---

## 6.5 event_photos

```text
event_photos
- id
- event_id
- storage_key
- uploaded_by
- recognition_status
- created_at
```

### recognition_status

```text
PENDING
PROCESSING
REVIEW_REQUIRED
CONFIRMED
FAILED
```

---

## 6.6 face_profiles

얼굴 인식용 등록 정보.

```text
face_profiles
- id
- member_id
- embedding_version
- encrypted_embedding
- consent_version
- consented_at
- active
- created_at
```

가능하면 원본 얼굴 crop을 영구 저장하지 않고 **식별용 embedding/template 중심**으로 처리한다.

---

## 6.7 face_recognition_candidates

자동 인식 결과와 공식 출석 기록을 분리한다.

```text
face_recognition_candidates
- id
- event_photo_id
- detected_face_index
- member_id nullable
- similarity nullable
- bbox_json
- review_status
- created_at
```

### review_status

```text
AUTO_MATCHED
UNMATCHED
APPROVED
REJECTED
CORRECTED
```

이 테이블 덕분에 AI 판정 자체를 추적하고, 관리자 수정도 감사할 수 있다.

---

## 6.8 duty_types

```text
duty_types
- id
- code
- name
- active
```

초기값:

```text
VEST / 조끼
WATER / 물
```

---

## 6.9 event_duty_assignments

```text
event_duty_assignments
- id
- event_id
- duty_type_id
- member_id
- assigned_by
- created_at

UNIQUE(event_id, duty_type_id, member_id)
```

한 이벤트의 조끼·물 역할에 여러 명을 배정할 수 있다. 사전 당번 배정은 `ADMIN`과 `OPERATOR`만 변경할 수 있다.

## 6.10 event_duty_fulfillments

실제로 조끼·물을 준비한 회원 기록. 사전 당번과 독립적으로, 모든 회원이 일정 상세에서 추가·수정할 수 있다.

```text
event_duty_fulfillments
- id
- event_id
- duty_type_id
- member_id
- recorded_by
- recorded_at
- updated_at

UNIQUE(event_id, duty_type_id, member_id)
```

UI에서는 사전 당번 칩을 누르면 해당 회원을 실제 수행자로 빠르게 추가하며, `기타 멤버 추가`에서 당번이 아닌 회원도 검색해 추가한다. 개인별 누적값은 컬럼으로 저장하지 않고 다음 원천 기록을 집계한다.

- 배정 횟수: `event_duty_assignments`
- 실제 수행 횟수: `event_duty_fulfillments`
- 대타 수행 횟수: 실제 수행자이면서 같은 이벤트·역할의 사전 배정자가 아닌 기록

---

# 7. 출석왕 정책 구조

출석왕 규칙을 코드에 박아 넣으면 변경이 어렵다.

다음과 같이 정책 테이블로 관리하는 것을 권장한다.

## attendance_award_policies

```text
- id
- name
- period_type
- base_present_score
- lesson_bonus_score
- consecutive_win_cooldown_months
- excluded_positions: DIRECTOR | COACH
- include_mid_month_joiners boolean
- tie_break_rule: PREVIOUS_MONTH_SCORE_THEN_OPERATOR_DECISION
- allow_co_winners boolean
- active
- effective_from
- effective_to nullable
```

예:

```text
일반 출석: +1.0
공식 강습 일정 참석: 추가 +0.5
선정 기간: 전월 21일~해당 월 20일 (예: 9월 출석왕은 8월 21일~9월 20일)
친선경기·번개·대회·취소 일정: 점수 제외
가입월의 중도 가입자: 후보 포함
최근 3개월 출석왕: 수상 후보 제외
감독/코치: 수상 대상 제외
동점: 전달 출석 점수 비교 → 전달까지 동점이면 운영진 결정
운영진 합의 시: 공동 수상 가능
```

**점수 계산 결과는 원천 데이터로부터 언제든 재계산할 수 있어야 한다.**

## attendance_awards

한 달에 공동 수상자가 여러 명일 수 있으므로 `award_month`를 단일 수상자로 제한하지 않는다.

```text
- id
- award_month
- member_id
- calculated_score
- previous_month_score nullable
- award_type: SINGLE | CO_WINNER
- decision_reason nullable
- decided_by nullable
- policy_snapshot_json
- created_at

UNIQUE(award_month, member_id)
```

전달 점수까지 동점이라 운영진이 결정한 경우, `decision_reason`과 결정자를 저장한다. 공동 수상도 각 회원의 결과 행을 별도로 저장한다.

---

# 8. 얼굴 인식 출석 처리 흐름

```mermaid
sequenceDiagram
    participant M as 관리자
    participant W as Web
    participant API as Backend
    participant S as Storage
    participant AI as Face Service
    participant DB as PostgreSQL

    M->>W: 단체사진 업로드
    W->>API: 사진 등록
    API->>S: 원본 저장
    API->>DB: 분석 작업 생성
    API->>AI: 사진 분석 요청
    AI->>S: 사진 읽기
    AI->>AI: 얼굴 검출 / embedding 생성
    AI->>DB: 후보 member + similarity 저장
    W->>API: 분석 결과 조회
    API->>W: 참석 후보 표시
    M->>W: 누락/오인식 수정
    W->>API: 출석 확정
    API->>DB: attendance_records 저장
```

## 얼굴 인식 핵심 규칙

### 자동 확정 금지

권장 UX:

```text
✓ 김OO 97%
✓ 박OO 91%
? 이OO 74% → 확인 필요
? Unknown
```

관리자가 체크박스/칩 방식으로 최종 출석자를 확정한다.

### 중복 얼굴 방지

사진 여러 장을 올릴 수 있기 때문에 동일 이벤트에서 동일 회원은 최종적으로 한 번만 출석 처리해야 한다.

DB의 `UNIQUE(event_id, member_id)`가 이를 보장한다.

---

# 9. 생체정보/얼굴 인식 관련 필수 설계 주의점

대한민국 개인정보보호위원회는 2024년 12월 현재 생체정보 보호 안내서를 제공하며, 생체인식정보의 안전한 처리를 위한 점검 사항을 안내하고 있다. 얼굴을 개인 식별 목적으로 기술적으로 처리하는 경우 단순 사진 보관보다 높은 보호 수준을 전제로 설계하는 것이 안전하다.

따라서 다음 항목은 MVP 단계부터 포함하는 것을 권장한다.

1. 얼굴 인식 기능 별도 동의
2. 동의하지 않은 회원은 수동 출석 가능
3. 처리 목적 명시
4. 저장 항목 명시
5. 보유 기간 명시
6. 탈퇴/동의 철회 시 얼굴 template 삭제
7. 관리자만 원본 사진/인식 결과 접근
8. embedding 암호화 또는 최소한 DB 접근 통제
9. 전송 구간 HTTPS
10. 관리자 조작 로그 저장
11. 얼굴 인식 실패/오인식 수정 절차 제공
12. 외부 AI API 사용 시 국외 이전 및 위탁 여부 검토

**중요:** 법률 자문 문서가 아니므로 실제 서비스 공개 전에는 개인정보 처리방침 및 동의 절차를 별도로 검토해야 한다.

---

# 10. 사진 저장 정책 권장안

사진과 얼굴 template은 분리해서 생각한다.

## A. 행사 사진을 앨범으로 보존하는 경우

- 원본 사진: Object Storage
- 접근 권한: 동호회 회원 전용
- EXIF 제거 검토
- 삭제 정책 제공

## B. 출석 확인만 목적인 경우

분석 완료 후 일정 기간 뒤 원본 삭제가 더 안전하다.

예:

```text
업로드 → 인식 → 출석 확정 → 7일 후 자동 삭제
```

이 정책은 운영자가 선택할 수 있게 설정값으로 만드는 것이 좋다.

---

# 11. API 구조 예시

```text
/api/auth/*
/api/members/*
/api/events/*
/api/venues/*
/api/events/{event_id}/attendance
/api/events/{event_id}/photos
/api/events/{event_id}/recognition
/api/events/{event_id}/duties
/api/statistics/attendance
/api/statistics/duties
/api/awards/attendance-king
/api/settings/attendance-policy
```

---

# 12. 주요 화면

## 회원용 모바일 하단 메뉴

```text
[홈] [캘린더] [출석] [통계] [내 정보]
```

## 관리자 추가 메뉴

```text
회원 관리
사진 출석 확인
당번 관리
정책 설정
```

---

# 13. 홈 화면 권장 구성

```text
블라썸

이번 일정
8/30 20:00 훈련
OO 풋살장
참석 예정 14명

[참석 여부 입력]

이번 달
출석 5회 / 6회
출석률 83%

당번
조끼 2회
물 1회
```

관리자는 같은 화면에서:

```text
사진 출석 확인 대기 1건
미지정 당번 2건
```

을 볼 수 있게 한다.

---

# 14. 캘린더 UX

날짜를 누르면 Bottom Sheet 또는 상세 페이지를 연다.

```text
8월 29일 토요일

[훈련] 20:00~22:00
OO 풋살장
강습 있음

참석 15명
조끼: 김OO
물: 박OO

[사진 추가]
[출석 확인]
[일정 수정]
```

색상으로 이벤트 유형을 구분할 수 있지만 색상만으로 의미를 전달하지 말고 아이콘/텍스트도 병행한다.

---

# 15. 출석률 계산 정의

먼저 용어를 명확히 고정해야 한다.

## 권장식

```text
출석률 = 출석왕 선정 기간(전월 21일~해당 월 20일)의 공식 일정 참석 일수 / 전체 공식 일정 일수
```

단, 다음을 설정값으로 구분한다.

- 취소 일정 제외
- 대회 포함/제외
- 친선경기 포함/제외
- 강습 포함
- 코치/감독 집계 제외
- 시스템 가입일과 무관하게 모든 활동 회원에게 같은 공식 일정 날짜 수 적용
- 같은 날짜의 복수 공식 일정은 하루로 계산
- 휴면 기간 제외

출석률과 출석왕 점수는 서로 다른 개념으로 관리하는 것이 좋다.

예:

```text
출석률: 5 / 6 = 83.3%
출석왕 점수: 일반 출석 5 + 강습 보너스 1.0 = 6.0
```

---

# 16. 당번 배정 로직

초기에는 자동 배정까지 하지 않고 기록/통계만 구현하는 것을 권장한다.

MVP에서는 사전 배정과 실제 수행 기록을 함께 제공한다.

```text
조끼
당번: [김OO] [박OO]          # OPERATOR가 여러 명 배정
실제 준비: 김OO
[+ 기타 멤버 추가]

물
당번: [이OO]
실제 준비: 최OO              # 당번이 아닌 대타도 기록 가능
[+ 기타 멤버 추가]
```

당번 칩을 누르면 실제 준비 목록에 추가·제거할 수 있다. 기타 멤버 선택은 당번이 아닌 회원의 자율 수행을 기록한다.

통계:

```text
회원       조끼 배정 / 수행 / 대타       물 배정 / 수행 / 대타
김OO       3 / 2 / 0                    1 / 1 / 0
박OO       1 / 1 / 0                    3 / 2 / 0
이OO       0 / 1 / 1                    2 / 2 / 0
```

후속 버전에서는 `출석 예정 + 최근 당번 횟수 최소` 조건으로 추천 후보를 제시할 수 있다.

---

# 17. 초기에는 넣지 않는 것이 좋은 기술

다음은 현재 규모에서는 과할 가능성이 높다.

- Kubernetes
- Kafka
- 여러 개의 DB
- 별도 Data Warehouse
- Elasticsearch
- Event Sourcing
- 복잡한 Microservice Architecture

초기에는 다음이면 충분하다.

```text
Next.js
  ↓
FastAPI
  ├ PostgreSQL
  ├ Object Storage
  └ Face Recognition Worker
```

---

# 18. 확장 시점

## Redis/RQ 또는 Celery 도입 시점

다음 상황이 생길 때 도입한다.

- 사진 분석이 수 초 이상 걸림
- 여러 사용자가 동시에 업로드
- 재시도/실패 관리 필요
- 분석 worker를 여러 개 운영

## RabbitMQ 도입 시점

- AI 작업 종류가 여러 개가 됨
- worker routing 필요
- 신뢰성 있는 message acknowledgement가 중요
- 여러 backend service 간 event 전달이 증가

현재 청사진 단계에서는 **DB 기반 Job Queue → 필요 시 Redis/RabbitMQ** 순서를 추천한다.

---

# 19. 배포 구성 예시

## 가장 간단한 운영형

```text
Frontend: Vercel
Backend: Render / Railway / Fly.io / VPS
DB: Supabase PostgreSQL 또는 Managed PostgreSQL
Storage: Supabase Storage / S3 호환 Storage
AI Worker: GPU 불필요한 소규모 CPU 서버 또는 별도 Python 서버
```

동호회 출석 사진 수준이라면 매초 처리할 필요가 없으므로 초기에는 GPU 상시 서버가 없어도 된다.

---

# 20. 백업

최소 운영 요구사항:

- PostgreSQL 자동 백업
- Object Storage versioning 또는 복구 정책
- 관리자 수동 CSV export
- 회원/출석/당번 데이터 export

사진보다 중요한 것은 **출석 확정 데이터**이므로 DB 백업 우선순위를 높인다.

---

# 21. 감사 로그

출석왕/당번 같은 운영 결과는 수정 시 분쟁이 생길 수 있다.

따라서 최소한 다음 변경은 기록한다.

```text
누가
언제
어떤 회원의
어떤 이벤트 출석을
무엇에서 무엇으로 변경했는지
```

테이블 예:

```text
audit_logs
- id
- actor_id
- action
- entity_type
- entity_id
- before_json
- after_json
- created_at
```

---

# 22. 최종 권장안 요약

### 1차 개발

```text
Next.js PWA
FastAPI
PostgreSQL
Object Storage
JWT/Auth
```

### 2차

```text
Face Recognition Service
사진 기반 출석 후보 생성
관리자 Review UI
```

### 3차

```text
출석 통계
출석왕 Rule Engine
조끼/물 당번 통계
```

### 4차

```text
알림
참석 RSVP
당번 자동 추천
개인 캘린더 연동
```

이 순서를 따르면 일반 관리 기능을 먼저 안정화하고 얼굴 인식 기능을 나중에 붙일 수 있어 전체 프로젝트 리스크가 낮다.

---

# 23. 참고한 유사 서비스의 공통 설계 패턴

2026년 현재 Spond, TeamSnap, Heja, SportEasy 등의 동호회/스포츠팀 관리 서비스는 대체로 다음 기능을 중심으로 구성되어 있다.

- 팀 일정 및 반복 일정
- 경기/훈련 구분
- 참석/불참 RSVP
- 실제 출석 확인
- 자동/수동 알림
- 회원 명단
- 팀 커뮤니케이션
- 역할/Task 배정
- 통계
- 사진/미디어 공유
- 일부 서비스의 회비/결제

블라썸 시스템은 여기에 **사진 기반 출석 확인 + 출석왕 정책 + 조끼/물 당번 횟수 관리**를 특화 기능으로 두는 방향이 차별화 포인트가 된다.

## 참고 자료

- Spond Club — Club/Event/Attendance 기능 문서
- TeamSnap — Team Management Features
- Heja — Schedule, RSVP, Attendance Stats 기능 문서
- SportEasy — Calendar, Attendance, Task Management 기능 문서
- 개인정보보호위원회 — 「생체정보 보호 안내서」(2024.12.)
