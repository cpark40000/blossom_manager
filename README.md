# 블라썸 풋살 동호회 관리 웹 — 설계 문서 패키지

본 패키지는 모바일 중심의 블라썸 풋살 동호회 관리 웹을 구현하기 위한 초기 청사진이다.

## 문서 구성

### 01_system_architecture.md

프로그램/Framework/DB/Storage/얼굴 인식 서비스의 역할과 연결 방식을 정의한다.

주요 내용:

- 권장 기술 스택
- 전체 아키텍처
- PostgreSQL 스키마
- 얼굴 인식 데이터 흐름
- 출석왕 정책 구조
- 조끼/물 당번 구조
- 관리자 발급 계정과 운영진·회원 권한 구조
- 개인정보/생체정보 설계 주의점
- 배포 및 확장 전략

### 02_implementation_work_order.md

실제 개발을 순차적으로 수행하기 위한 단계별 작업지시서다.

핵심 원칙:

> 캘린더 → 수동 출석 → 통계 → 얼굴 인식

일반 관리 기능을 먼저 안정화한 뒤 AI 출석 기능을 붙이도록 설계했다.

### 03_feature_recommendations.md

Spond, TeamSnap, Heja, SportEasy 등의 스포츠 팀 관리 기능을 참고해 블라썸에 추가하면 좋은 기능을 우선순위별로 정리했다.

## 권장 첫 개발 범위

1. 회원/권한
2. 모바일 캘린더
3. 일정 CRUD
4. 수동 출석
5. 조끼/물 담당
6. 월간 출석률
7. 출석왕 Rule Engine
8. 이후 사진 기반 얼굴 인식

## 중요한 설계 원칙

얼굴 인식은 공식 출석 데이터 자체가 아니라 **공식 출석 입력을 돕는 자동화 수단**으로 취급한다.

```text
사진 → AI 후보 → 관리자 확인 → 공식 출석
```

이 구조를 유지하면 모델을 변경하거나 인식 정확도가 낮은 상황에서도 전체 시스템이 흔들리지 않는다.

## 현재 구현 및 실행

현재는 관리자 로그인, 회원 계정·직책 관리, 일정 생성·조회, 모바일 캘린더, 일정 상세, 사진 업로드, 수동 출석 저장·확정, 조끼·물 당번과 대타, 월간 출석률·당번 통계·출석왕, 관리자 대시보드까지 실제 API로 연결되어 있다. 사진은 로컬 또는 S3/Supabase S3 호환 Storage를 선택할 수 있다. 개발 환경에는 YuNet 얼굴 검출과 SFace 특징 추출을 이용한 출석 후보 기능도 구현되어 있으며, 후보를 운영진이 검토해 수동 출석 화면으로 전달한 뒤 다시 확정해야만 공식 출석이 된다. 학습·운영 방법은 `services/face-recognition/README.md`를 따른다.

캘린더는 한국 공휴일과 대체공휴일을 표시한다. 패밀리 데이는 매월 21일이 포함된 일요일~토요일 주의 금요일이며, 해당 금요일이 공휴일이면 공휴일이 아닌 전주 금요일까지 7일씩 앞당긴다.

회원은 이름만으로 명단에 먼저 등록할 수 있다. 휴대폰 번호가 없는 동안에는 출석·당번 대상에는 포함되지만 로그인할 수 없으며, 번호를 등록해 계정을 발급하면 휴대폰 번호를 로그인 아이디로 사용한다. 가입일은 최초 등록일로 자동 기록되고 초기 비밀번호는 `1234`이며, 회원은 로그인 후 원하는 경우 비밀번호를 변경할 수 있다. 닉네임은 발급 단계에서는 비워두고 회원 본인이 중복 확인 후 설정한다. 회원 활동 내역은 `이름(닉네임)` 형식으로 표시한다.

```bash
# API
cd apps/api
uv run --group dev pytest
uv run alembic upgrade head
uv run python -m app.bootstrap --name "관리자 이름" --nickname "관리자" --login-id admin --password "8자 이상 비밀번호"
uv run uvicorn app.main:app --reload --host 0.0.0.0

# Web
cd apps/web
npm install
npm run dev
```

브라우저에서 `http://localhost:3000/login`에 접속해 위에서 만든 관리자 계정으로 로그인한다. API 문서는 `http://127.0.0.1:8000/docs`에서 확인할 수 있다. API 주소를 바꿀 때는 Web 실행 환경에 `NEXT_PUBLIC_API_URL`을 설정한다.

같은 네트워크의 다른 기기에서는 `http://<서버 Mac의 IP>:3000`으로 접속한다. 개발 모드에서는 Web과 API가 모든 네트워크 인터페이스에 바인딩되고, Web은 접속한 호스트의 8000번 포트를 API 주소로 자동 사용한다. 고정 API 도메인이나 포트를 사용할 때만 `NEXT_PUBLIC_API_URL`을 설정한다. macOS 방화벽에서 Node.js와 Python의 수신 연결 허용이 필요할 수 있다.

운영 환경은 `.env.example`을 참고해 `POSTGRES_PASSWORD`, 32자 이상의 `AUTH_SECRET`, 실제 Web 주소에 맞는 `CORS_ORIGINS`를 설정한 뒤 `docker compose up -d --build`로 실행한다. 운영 모드에서는 기본 개발 비밀키로 API가 시작되지 않는다.

사진 저장은 기본적으로 로컬 `uploads`를 사용한다. 운영에서는 `STORAGE_BACKEND=s3`로 바꾸고 S3 또는 Supabase S3 호환 Storage의 `STORAGE_ENDPOINT`, `STORAGE_BUCKET`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`를 설정한다. 사진은 최대 10MB로 제한되며, 얼굴 검토용 원본 조회는 관리자와 운영진에게만 제공된다.

로컬 PostgreSQL은 `docker compose -f docker-compose.dev.yml up -d`로 실행할 수 있다. 실제 비밀값은 `.env`에만 넣고 커밋하지 않는다.
