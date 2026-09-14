# 블라썸 풋살 동호회 관리 웹 — 단계별 구현 작업지시서

> 목적: AI 코딩 도구 또는 개발자가 이 문서를 기준으로 프로젝트를 순차적으로 구현할 수 있도록 작업 범위, 입력/출력, 완료 조건을 명확히 정의한다.
>
> 원칙: **기능을 한꺼번에 구현하지 않는다. 각 단계가 테스트 가능한 상태로 완료된 뒤 다음 단계로 이동한다.**

---

# 0. 프로젝트 성공 기준

최종적으로 모바일 브라우저에서 다음 흐름이 완성되어야 한다.

```text
로그인
 → 캘린더 확인
 → 일정 생성
 → 일정 상세
 → 단체사진 업로드
 → 얼굴 인식 후보 생성
 → 관리자 확인/수정
 → 출석 확정
 → 출석 통계 자동 갱신
 → 출석왕 계산
 → 조끼/물 담당 기록 및 횟수 집계
```

---

# Phase 1. 요구사항과 업무 규칙 확정

## Task 1.1 — 용어 정의

### 작업

다음 용어를 시스템 전역에서 동일하게 사용한다.

```text
Member          회원
Event           일정
Attendance      공식 출석
Recognition     사진 분석 결과
Duty            당번
AttendanceScore 출석왕 점수
Award           출석왕 결과
```

### 검증

- API 이름
- DB 테이블
- Frontend type
- 문서

에서 동일한 용어를 사용하는지 확인한다.

---

## Task 1.2 — 이벤트 유형 정의

최소 이벤트 유형:

```text
TRAINING
LESSON
FRIENDLY_MATCH
TOURNAMENT
ETC
```

단, 강습 보너스가 이벤트 유형과 독립적으로 적용될 가능성을 고려해 다음 속성을 별도로 둔다.

```text
lesson_enabled
is_official_attendance
attendance_weight
```

`is_official_attendance`는 출석왕 점수에 포함할 공식 일정 여부다. 일정 등록·수정 UI에서 “출석왕·출석 통계에 포함하는 공식 일정” 체크로 제공한다. 친선경기·번개·대회는 기본적으로 해제하며, 이벤트 유형만으로 점수 포함 여부를 판단하지 않는다.

### 검증

훈련 일정에도 `lesson_enabled=true` 설정이 가능한지 테스트한다.

---

## Task 1.3 — 출석왕 규칙 확정

초기 기본값:

```text
일반 출석 = 1.0점
공식 강습 일정 참여 = 추가 0.5점
선정 기간 = 전월 21일~해당 월 20일 (예: 9월 출석왕은 8월 21일~9월 20일)
친선경기·번개·대회·취소 일정 = 점수 제외
활성 회원 중 감독/코치 = 출석왕 대상 제외
가입월 중도 가입자 = 출석왕 후보 포함
최근 3개월 출석왕 = 후보 제외
동점 = 전달 출석 점수 비교, 전달까지 동점이면 운영진 결정
운영진 합의 = 복수 공동 수상 가능
```

지각 점수처럼 아직 확정되지 않은 세부 정책은 이후 별도로 확정한다.

### 검증

각 규칙에 대해 예시 3~5개를 표로 만들고 사람이 계산한 결과와 시스템 계산 결과가 동일해야 한다.

---

# Phase 2. Repository 및 개발환경 생성

## Task 2.1 — Repository 구조

권장 Monorepo:

```text
blossom/
├─ apps/
│  ├─ web/                 # Next.js
│  └─ api/                 # FastAPI
├─ services/
│  └─ face-recognition/    # Python AI service
├─ docs/
├─ docker-compose.dev.yml  # 로컬 DB 등, 사용 가능 환경일 경우
├─ .env.example
└─ README.md
```

Docker를 사용하지 않을 환경이면 각 프로젝트에 독립 `uv` 환경과 실행 스크립트를 둔다.

### 검증

다음 세 서비스가 각각 단독 실행되어야 한다.

```text
Web
API
Face Recognition Service
```

---

## Task 2.2 — 환경 변수 정의

`.env.example`

```text
DATABASE_URL=
AUTH_SECRET=
STORAGE_ENDPOINT=
STORAGE_BUCKET=
STORAGE_ACCESS_KEY=
STORAGE_SECRET_KEY=
FACE_SERVICE_URL=
```

실제 secret은 repository에 commit하지 않는다.

### 검증

`.gitignore`에서 `.env*` 정책 확인.

---

# Phase 3. PostgreSQL 스키마 구현

## Task 3.1 — 회원 테이블

구현:

```text
members
```

필수 속성:

- 이름
- 닉네임
- 시스템 권한: `ADMIN`, `OPERATOR`, `MEMBER`
- 활성 여부
- 가입일
- 출석률 제외 여부

추가 테이블:

```text
accounts
member_positions
```

- 공개 회원 가입은 제공하지 않는다. `ADMIN`이 회원과 계정을 만들고 임시 비밀번호 또는 일회용 초대 링크를 전달한다.
- 계정은 최초 로그인 시 비밀번호 변경을 요구하고, 탈퇴·휴면은 비활성화해 이력을 보존한다.
- 직책은 `DIRECTOR`, `COACH`, `CAPTAIN`, `VICE_CAPTAIN`, `TREASURER`와 임기 시작·종료일로 관리한다. 직책은 시스템 권한과 분리한다.

### API

```text
GET    /members
POST   /members
GET    /members/{id}
PATCH  /members/{id}
```

### 검증

- 회원 생성
- 회원 수정
- 비활성 처리
- 중복 ID 방지

---

## Task 3.2 — 구장 테이블

구장 이름/주소를 재사용할 수 있게 한다.

### API

```text
GET  /venues
POST /venues
PATCH /venues/{id}
```

### 검증

동일 구장을 여러 일정에서 선택해 사용할 수 있어야 한다.

---

## Task 3.3 — 이벤트 테이블

구현:

```text
events
```

필수:

- 제목
- 시작/종료시간
- 유형
- 구장
- 강습 여부
- 메모
- 상태

### 상태

```text
SCHEDULED
CANCELLED
COMPLETED
```

### 검증

- 월간 이벤트 조회
- 날짜 구간 조회
- 수정
- 취소

---

# Phase 4. 인증/권한

## Task 4.1 — 로그인

MVP는 관리자 발급 계정 방식으로 구현한다.

1. `ADMIN`이 로그인 ID와 임시 비밀번호 또는 일회용 초대 링크를 발급한다.
2. 회원은 최초 로그인에서 비밀번호를 변경한다.
3. 공개 회원 가입 API/UI는 제공하지 않는다.

비밀번호 재설정 수단으로 이메일 또는 휴대폰 번호를 선택적으로 보관할 수 있다.

### 검증

비로그인 사용자가 보호 API에 접근하면 401을 반환한다.

---

## Task 4.2 — Role 권한

```text
ADMIN
OPERATOR
MEMBER
```

- `ADMIN`: 계정·권한·운영진 직책과 모든 설정을 관리한다.
- `OPERATOR`: 감독·코치·주장·부주장·총무에게 부여한다. 회원 관리, 모든 일정 관리, 공식 출석 확정, 조끼·물 당번 배정·변경을 수행한다.
- `MEMBER`: 일정 생성, 본인 일정 수정·삭제, 사진 등록, 조끼·물 실제 수행 기록을 할 수 있다. 다른 사람 일정의 기본 정보·사전 당번·공식 출석은 변경할 수 없다.

### 검증

MEMBER가 다른 사람이 만든 이벤트 삭제 또는 사전 당번 변경 API를 호출하면 403. MEMBER의 일정 생성·사진 등록·실제 수행 기록 API는 성공해야 한다.

---

# Phase 5. 모바일 UI 기본 골격

## Task 5.1 — PWA/Layout

모바일 기준 우선 구현.

```text
최소 기준 폭: 360px
주요 기준: 390~430px
```

하단 Navigation:

```text
홈
캘린더
출석
통계
내 정보
```

### 검증

- iPhone Safari
- Android Chrome
- Desktop responsive mode

에서 레이아웃 깨짐 없음.

---

# Phase 6. 블라썸 전용 캘린더

## Task 6.1 — 월간 캘린더

일자별 이벤트 표시.

표시 정보 최소화:

```text
훈련
강습
친선
대회
```

### 검증

월 이동 시 해당 구간 데이터만 API에서 조회되는지 확인한다.

---

## Task 6.2 — 날짜 상세

날짜 클릭 → 당일 이벤트 목록.

각 이벤트 카드:

```text
시간
유형
구장
강습 여부
참석 인원
```

---

## Task 6.3 — 이벤트 생성/수정

모바일 Bottom Sheet 또는 별도 페이지.

필드:

```text
제목
이벤트 유형
날짜
시작시간
종료시간
구장
강습 여부
메모
```

### 검증

생성 직후 캘린더에 반영되어야 한다.

---

# Phase 7. 수동 출석 관리 먼저 구현

> 얼굴 인식 전에 반드시 수동 출석 기능을 완성한다. 얼굴 인식은 출석 입력을 편하게 하는 보조 수단이어야 한다.

## Task 7.1 — attendance_records

```text
UNIQUE(event_id, member_id)
```

### API

```text
GET /events/{id}/attendance
PUT /events/{id}/attendance
```

권장 요청:

```json
{
  "records": [
    {"member_id": "...", "status": "PRESENT"},
    {"member_id": "...", "status": "ABSENT"}
  ]
}
```

### 검증

동일 회원이 동일 일정에 2개 출석 레코드를 갖지 못해야 한다.

---

## Task 7.2 — 모바일 출석 편집 UI

회원 리스트:

```text
[✓] 김OO
[✓] 박OO
[ ] 이OO
[✓] 최OO
```

검색 지원.

### 검증

10~50명 회원을 모바일에서 빠르게 수정할 수 있는지 실제 터치 기준으로 확인한다.

---

# Phase 8. 사진 업로드

## Task 8.1 — Object Storage 연결

사진은 DB BLOB으로 저장하지 않는다.

DB에는:

```text
storage_key
metadata
```

만 저장한다.

### 검증

업로드 후 signed URL 또는 권한 있는 URL로 다시 열 수 있어야 한다.

---

## Task 8.2 — 이벤트 사진 등록

```text
POST /events/{event_id}/photos
```

업로드 직후 상태:

```text
PENDING
```

### 검증

업로드 실패 시 DB에 정상 사진으로 남지 않아야 한다.

---

# Phase 9. 얼굴 등록/동의

## Task 9.1 — 개인정보 동의 상태

회원별로 다음 정보 저장.

```text
face_recognition_consent
consent_version
consented_at
revoked_at
```

### 규칙

동의하지 않은 회원은 얼굴 인식 대상에서 제외하되 수동 출석은 정상 사용 가능해야 한다.

---

## Task 9.2 — 얼굴 등록

회원 1명당 여러 장의 얼굴 이미지를 입력 가능하게 하되 최종적으로 embedding을 생성한다.

권장:

```text
정면
약간 좌측
약간 우측
```

### 검증

- 얼굴 없음 → 거절
- 얼굴 2명 이상 → 거절
- 품질 부족 → 재등록 요청

---

# Phase 10. Face Recognition Service

## Task 10.1 — 서비스 API

최소 API:

```text
POST /recognize-event-photo
POST /enroll-member
GET  /health
```

---

## Task 10.2 — 얼굴 검출

입력 사진에서 모든 얼굴 bbox를 탐지한다.

출력 예:

```json
{
  "faces": [
    {"face_index": 0, "bbox": [x1, y1, x2, y2]},
    {"face_index": 1, "bbox": [x1, y1, x2, y2]}
  ]
}
```

### 검증 데이터

동호회 실제 조건을 반영한다.

- 실내 풋살장
- 어두운 조명
- 땀/안경
- 옆얼굴
- 뒷줄 작은 얼굴
- 10~30명 단체사진

---

## Task 10.3 — Embedding 생성

각 얼굴을 고정 길이 vector로 변환한다.

비교는 cosine similarity 등을 사용한다.

### 주의

모델/가중치를 선택할 때 반드시 상업/비상업 사용 조건과 배포 라이선스를 확인한다. 특정 오픈소스 라이브러리 자체 라이선스와 pretrained model 가중치 라이선스가 다를 수 있다.

---

## Task 10.4 — 매칭

단순 최고 점수 하나만 반환하지 말고 Top-K 후보를 반환한다.

예:

```json
{
  "face_index": 2,
  "candidates": [
    {"member_id": "A", "similarity": 0.91},
    {"member_id": "B", "similarity": 0.72}
  ]
}
```

### 이유

관리자가 잘못된 자동 추정을 쉽게 수정할 수 있다.

---

# Phase 11. 얼굴 출석 Review UI

## Task 11.1 — 분석 결과 표시

사진 위 또는 별도 카드로 얼굴별 후보 표시.

```text
얼굴 1 → 김OO 96%
얼굴 2 → 박OO 92%
얼굴 3 → 미확인
```

---

## Task 11.2 — 관리자 수정

각 얼굴에 대해:

```text
확정
다른 회원 선택
미등록 인물
무시
```

가능해야 한다.

---

## Task 11.3 — 출석 확정

확정 버튼을 눌렀을 때만 `attendance_records`에 반영한다.

### 검증

- AI 후보만 생성한 상태에서는 공식 통계 변화 없음
- 확정 후 통계 반영
- 잘못 확정한 후 다시 수정 가능

---

# Phase 12. 조끼/물 당번

## Task 12.1 — 이벤트 당번 기록

사전 당번 배정과 실제 수행 기록을 분리한다. 한 역할에 여러 명을 지정·기록할 수 있다.

```text
조끼 당번: [회원 다중 선택]             # ADMIN/OPERATOR만 변경
조끼 실제 준비: [당번 칩 클릭] [+ 기타 멤버 추가]
물 당번: [회원 다중 선택]               # ADMIN/OPERATOR만 변경
물 실제 준비: [당번 칩 클릭] [+ 기타 멤버 추가]
```

당번 칩을 누르면 실제 수행 목록에 추가·제거한다. 모든 회원은 기타 멤버 검색으로 당번이 아닌 대타 수행자를 기록할 수 있다.

### 검증

- 같은 이벤트·역할·회원의 사전 배정과 실제 수행 기록은 각각 중복 방지.
- 당번이 아닌 회원을 실제 수행자로 추가할 수 있음.
- MEMBER는 실제 수행 기록을 추가·수정할 수 있으나 사전 당번을 변경할 수 없음.

---

## Task 12.2 — 개인별 누적 통계

```text
GET /statistics/duties?from=...&to=...
```

출력:

```text
회원 / 조끼 배정·수행·대타 횟수 / 물 배정·수행·대타 횟수
```

누적 횟수는 별도 counter 컬럼을 증가시키지 말고 `event_duty_assignments`, `event_duty_fulfillments` 집계로 계산한다.

---

# Phase 13. 출석 통계

## Task 13.1 — 출석왕 선정 기간 출석률

API:

```text
GET /statistics/attendance?year=2026&month=8
```

출력 예:

```json
{
  "member_id": "...",
  "eligible_events": 8,
  "attended_events": 7,
  "attendance_rate": 0.875
}
```

### 제외 처리

```text
취소 일정
비공식 일정
exclude_from_attendance_rate 회원
```

시스템 가입일과 무관하게 전월 21일~해당 월 20일의 공식 일정 날짜 수를 모든 활동 회원에게 공통 분모로 적용한다. 같은 날짜에 공식 일정이 여러 개면 하루로 계산한다.

### 검증

fixture 데이터를 만들어 사람이 계산한 결과와 비교한다.

---

# Phase 14. 출석왕 Rule Engine

## Task 14.1 — 점수 계산 함수

외부 상태 없이 테스트 가능한 순수 함수로 작성하는 것을 권장한다.

입력:

```text
member
period
attendance records
events
policy
previous winners
```

출력:

```text
score
previous_month_score
eligible
exclusion_reason
breakdown
```

예:

```json
{
  "score": 8.5,
  "eligible": true,
  "breakdown": {
    "attendance": 7,
    "lesson_bonus": 1.5
  }
}
```

후보는 활성 회원 중 감독·코치를 제외하고, 가입월의 중도 가입자도 포함한다. 점수에는 `is_official_attendance=true`이고 취소되지 않은 일정의 `PRESENT` 기록만 포함한다. 강습 보너스는 같은 조건에서 `lesson_enabled=true`일 때만 더한다.

---

## Task 14.2 — 최근 3개월 수상 제한 및 동점 처리

현재 선정 기간 이전 N개월 Award 기록 조회.

정책:

```text
consecutive_win_cooldown_months=3
```

### 검증

지난달 출석왕이 현재 점수 1위이더라도 규칙에 의해 제외되는 fixture 작성.

동점 처리:

```text
1. 당월 점수 내림차순
2. 동점이면 전달 출석 점수 내림차순
3. 전달까지 동점이면 운영진이 단독 또는 복수 공동 수상자로 결정
```

### 검증

- 가입월 중도 가입자가 후보에 포함되는 fixture
- 친선경기·번개·대회·취소 일정이 점수에서 제외되는 fixture
- 당월 동점에서 전달 점수가 높은 회원이 선정되는 fixture
- 전달까지 동점인 두 명 이상을 운영진이 공동 수상자로 저장하는 fixture

---

## Task 14.3 — 출석왕 결과 저장

```text
attendance_awards
- id
- award_month
- period_start
- period_end
- member_id
- calculated_score
- previous_month_score nullable
- award_type: SINGLE | CO_WINNER
- decision_reason nullable
- decided_by nullable
- policy_snapshot_json
- created_at
```

한 달에 공동 수상자가 여러 명일 수 있으므로 `UNIQUE(award_month, member_id)`만 적용한다. `policy_snapshot_json`을 저장하면 나중에 규칙이 바뀌어도 당시 선정 근거를 확인할 수 있으며, 운영진 결정은 사유와 결정자를 함께 저장한다.

---

# Phase 15. 관리자 Dashboard

관리자에게 필요한 정보만 표시한다.

```text
오늘 일정
사진 분석 대기
출석 미확정 일정
당번 미지정 일정
이번 달 출석왕 현재 순위
```

### 검증

관리자가 여러 메뉴를 이동하지 않아도 미처리 업무를 알 수 있어야 한다.

---

# Phase 16. 알림

MVP 이후 진행.

## 후보 알림

```text
내일 일정 안내
참석 여부 미응답자
당번 안내
일정 장소/시간 변경
출석왕 발표
```

PWA Web Push 또는 Kakao/문자 연동은 별도 비용/정책을 비교한 후 선택한다.

---

# Phase 17. RSVP

사진은 실제 출석, RSVP는 참석 예정이다.

둘을 분리한다.

```text
rsvp_status:
YES
NO
MAYBE
UNANSWERED
```

### 검증

RSVP=YES여도 실제 사진 출석이 없으면 공식 출석은 PRESENT가 되지 않는다.

---

# Phase 18. 감사 로그

다음 작업을 기록한다.

- 출석 수정
- 출석왕 수동 변경
- 회원 권한 변경
- 얼굴 동의 상태 변경
- 당번 변경

### 검증

변경 전/후 값과 작업자 확인 가능.

---

# Phase 19. 개인정보 보호 기능

## Task 19.1 — 얼굴 인식 동의 철회

철회 시:

1. `active=false`
2. face embedding 제거/비활성
3. 향후 인식 후보에서 제외

기존 공식 출석 기록은 얼굴 template과 분리되어야 한다.

---

## Task 19.2 — 사진 보존 기간

환경 설정:

```text
KEEP_FOREVER
DELETE_AFTER_CONFIRMATION
DELETE_AFTER_N_DAYS
```

초기 추천:

```text
DELETE_AFTER_N_DAYS
```

단, 동호회 앨범 기능을 함께 제공한다면 출석용 사진과 앨범 사진의 목적을 분리한다.

---

# Phase 20. 테스트

## Backend Unit Test

필수 대상:

```text
출석률 계산
강습 +0.5 계산
3개월 수상 제한
공식 일정·친선경기·번개·대회 점수 포함 여부
가입월 중도 가입자 후보 포함
당월·전달 동점 처리 및 공동 수상
취소 일정 제외
출석왕 선정 기간 공통 분모 및 같은 날짜 중복 제거
당번 count
```

---

## API Integration Test

```text
회원 생성
이벤트 생성
출석 저장
사진 분석 상태 변경
출석 확정
통계 조회
```

---

## E2E Test

Playwright 등으로:

```text
로그인 → 일정 생성 → 수동 출석 → 통계 확인
```

을 최소 1개 자동화한다.

---

# Phase 21. 얼굴 인식 성능 검증

정확도는 일반 benchmark보다 실제 블라썸 사진을 기준으로 평가한다.

## 평가 Dataset

동의한 회원 기준으로 여러 조건의 별도 검증 사진 구성.

```text
정면
측면
멀리 있음
마스크/안경
실내 저조도
단체사진
```

## Metric

```text
Known Face Identification Accuracy
False Match Rate
Unknown Rejection Rate
Face Detection Recall
```

특히 잘못 다른 사람으로 확정하는 False Match를 낮추는 것을 우선한다.

---

# Phase 22. 배포 전 체크

```text
[ ] HTTPS
[ ] DB backup
[ ] Storage access private
[ ] 관리자 권한 확인
[ ] 개인정보 처리방침
[ ] 얼굴 인식 별도 동의
[ ] 데이터 삭제 기능
[ ] Audit log
[ ] Error logging
[ ] 모바일 Safari 테스트
[ ] Android Chrome 테스트
```

---

# Phase 23. MVP 범위

## 반드시 포함

```text
회원 관리
로그인
모바일 캘린더
일정 생성/수정
수동 출석
조끼/물 담당
월간 출석률
출석왕 계산
```

## MVP 1.5

```text
사진 업로드
얼굴 인식 후보
관리자 확인/수정
```

## 이후

```text
RSVP
Push 알림
당번 자동 추천
회비
투표
경기 기록
개인 캘린더 Sync
```

---

# 24. AI 코딩 도구에 전달할 공통 작업 원칙

```text
1. 현재 Phase의 요구사항만 구현한다.
2. 다음 Phase 기능을 미리 구현하지 않는다.
3. DB 변경이 있으면 migration을 작성한다.
4. API 변경이 있으면 schema/type을 함께 변경한다.
5. 구현 전에 기존 관련 코드를 확인한다.
6. 기존 코드 스타일을 유지한다.
7. 불필요한 refactoring은 하지 않는다.
8. 모든 핵심 업무 규칙에는 unit test를 작성한다.
9. 완료 시 변경 파일과 테스트 결과를 보고한다.
10. 얼굴 인식 자동 결과를 공식 출석으로 직접 확정하지 않는다.
```

---

# 25. 각 Phase 완료 보고 형식

```markdown
## 구현 내용
- ...

## 변경 파일
- ...

## DB Migration
- ...

## API 변경
- ...

## 테스트
- [PASS] ...
- [PASS] ...

## 남은 이슈
- ...
```

이 양식을 유지하면 AI 코딩으로 여러 단계가 진행되어도 현재 상태를 추적하기 쉽다.

---

# 26. 전체 구현 순서 요약

```text
01 요구사항/규칙
02 Repository
03 DB
04 Auth
05 Mobile Layout
06 Calendar
07 Manual Attendance
08 Photo Upload
09 Face Enrollment/Consent
10 Face Recognition
11 Recognition Review
12 Duty
13 Attendance Statistics
14 Attendance King
15 Admin Dashboard
16 Notification
17 RSVP
18 Audit
19 Privacy
20 Test
21 AI Accuracy Test
22 Deployment
```

**가장 중요한 순서 원칙:**

> 캘린더 → 수동 출석 → 통계가 완전히 동작한 다음 얼굴 인식을 붙인다.

얼굴 인식은 핵심 데이터 구조가 아니라 **출석 입력 자동화 모듈**로 취급해야 시스템이 안정적으로 유지된다.
