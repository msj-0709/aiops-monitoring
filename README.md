# MicroSS 서비스 모니터링 (AIOps)

서비스별 CPU·메모리 사용률에서 통계 기준으로 이상을 탐지하고, 같은 시간대의 로그를 근거로 생성형 AI가 원인을 설명하는 웹 서비스입니다.
GAIA MicroSS 데이터를 `producer.py`가 실제 시간차를 두고 저장소에 흘려보내고, 서버가 그 저장소를 읽어 화면에 보여줍니다.

```
[시연]  producer.py ─────────────▶ 저장소 (SQLite 또는 Supabase) ◀── FastAPI 서버 ◀── React 화면
[실제]  서버의 수집기(agent) ──▶ FastAPI 서버의 수신 API ──▶ 저장소
```

## 구조

| 위치 | 역할 |
|---|---|
| `backend/app/core/` | 분석 로직. 웹과 무관한 순수 파이썬 (탐지 `detection.py`, AI 설명 `explain.py`, Word 보고서 `report_docx.py`, 알림 `notify.py`) |
| `backend/app/services/` | 화면에 필요한 값을 만드는 업무 로직 (모니터링, 경보, 리포트, 평가, 설정, 알림) |
| `backend/app/api/` | HTTP 주소와 서비스를 잇는 얇은 층. 요청 형식은 `schemas.py` |
| `agent/aiops_agent.py` | 리눅스 서버에 설치하는 수집기. CPU·메모리 사용률과 로그를 서버로 보냄 |
| `backend/app/storage.py` | 저장소. SQLite와 Supabase가 같은 메서드를 제공하므로 다른 DB로 바꿀 때 이 파일만 고칩니다 |
| `backend/app/deps.py` | 위 객체들을 조립하는 곳. 시험할 때 가짜 AI 응답을 끼워 넣는 지점 |
| `backend/tests/` | 서비스 계층 시험 (`pytest backend/tests`) |
| `frontend/src/lib/` | API 호출(`api.ts`), 응답 형식(`types.ts`), 공통 훅 |
| `frontend/src/components/` | 표·상태 표시 등 공통 부품과 SVG 그래프 |
| `frontend/src/pages/` | 화면: 대시보드, 서비스, 경보, 로그, 리포트, 설정 |
| `frontend/dist/` | 묶어 둔 화면. 서버가 그대로 내보내므로 배포할 때 Node가 필요 없습니다 |

화면은 서버의 `/api/...`만 부르고, 서버의 API 층은 서비스만 부르며, 분석 로직은 웹을 모릅니다.
그래서 화면을 바꾸거나, 저장소를 PostgreSQL·Kafka로 바꾸거나, 탐지 방식을 추가할 때 한 층만 고치면 됩니다.

## 내 컴퓨터에서 실행

```
pip install -r requirements.txt
python producer.py --reset --speed 60        # 터미널 1: 데이터를 흘려보냄
uvicorn backend.app.main:app --reload        # 터미널 2: 서버와 화면
```

http://localhost:8000 이 화면, http://localhost:8000/docs 가 API 문서입니다.
설정 값은 `.env.example`을 `.env`로 복사해 채웁니다. 비워 두면 로컬 SQLite를 쓰고 AI 분석 키는 화면에서 넣습니다.

화면 코드를 고칠 때만 Node가 필요합니다.

```
cd frontend
npm install
npm run dev        # 고칠 때마다 dist를 다시 만듦
npm run build      # 배포용으로 묶음 (결과인 dist도 커밋합니다)
```

## 배포 (Render + Supabase)

Render 무료 서버는 파일이 재시작 때 지워지므로 저장소는 Supabase를 씁니다.

1. Supabase에서 프로젝트를 만들고 SQL Editor에서 `supabase_schema.sql`을 한 번 실행합니다.
2. Render에서 New > Blueprint로 이 저장소를 고릅니다 (`render.yaml`을 읽습니다). 환경변수에 `SUPABASE_URL`, `SUPABASE_KEY`(anon 키), `OPENAI_API_KEY`를 넣습니다.
3. 노트북의 `.env`에 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`(service_role 키)를 넣고 `python producer.py --reset`을 실행합니다.

service_role 키는 노트북의 `.env`에만 두고 GitHub이나 Render에는 넣지 않습니다.
Render 무료 서버는 15분 동안 요청이 없으면 잠들고, 다음 접속 때 깨어나는 데 1분쯤 걸립니다. 발표 전에 미리 한 번 열어 두세요.

알림을 쓰려면 `SLACK_WEBHOOK_URL` 또는 `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO`를 환경변수에 넣습니다. 서버가 15초마다 새 경보를 확인해 한 번씩 보냅니다.

## 실제 서버 붙이기

과거 데이터 대신 실제 리눅스 서버의 값을 받을 수 있습니다.

1. 모니터링 서버의 환경변수 `INGEST_TOKEN`에 추측하기 어려운 긴 값을 넣습니다 (예: `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
   Supabase를 쓴다면 서버가 데이터를 써야 하므로 `SUPABASE_SERVICE_KEY`도 서버 환경변수에 넣습니다. 이 키는 브라우저로 나가지 않습니다.
2. 리눅스 서버에 `agent/aiops_agent.py` 하나를 복사하고 실행합니다. 파이썬 3.8 이상이면 추가 설치가 없습니다.

```
python3 aiops_agent.py --once --dry-run --log /var/log/syslog     # 보내지 않고 값만 확인
export AIOPS_SERVER=https://<모니터링 서버 주소>
export AIOPS_TOKEN=<INGEST_TOKEN과 같은 값>
python3 aiops_agent.py --log /var/log/syslog
```

계속 켜 두려면 `agent/aiops-agent.service`를 참고해 systemd에 등록합니다.

- 처음 보는 서버는 설정 > 데이터 수집에서 정한 시간(기본 60분) 동안 값을 지켜본 뒤, 그 서버의 값으로 평소 범위를 정하고 탐지를 시작합니다. 운영 환경이 바뀌면 같은 화면에서 다시 학습시킵니다.
- 실제 서버에는 정답 라벨이 없으므로 성능 수치(Precision, Recall, F1)는 GAIA 데이터로만 계산합니다.
- 로그의 수준은 줄 안의 단어(error, fail, warn 등)로 추정하고, 시각은 수집한 시각을 씁니다.
- 과거 데이터 시연과 실제 수집을 같은 저장소에 섞으면 시각이 달라 화면이 어긋납니다. 바꿀 때는 저장소를 비웁니다.
- 토큰은 서버 전체가 하나를 같이 씁니다. 서버마다 다른 토큰을 주고 회수하는 기능은 없습니다.

## 탐지 방식

과거 데이터를 시간순으로 앞 70%와 뒤 30%로 나누고, 앞 70%에서 서비스별 평소 범위를 정합니다.
CPU나 메모리가 `중심값 + K × 퍼진 정도`를 넘으면 이상으로 봅니다 (평균·표준편차 또는 중앙값·보정 MAD).
기본값인 평균·표준편차, K=3의 뒤 30% 성능은 Precision 0.777, Recall 0.579, F1 0.664입니다.
