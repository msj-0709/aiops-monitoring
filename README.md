# 서버 이상 탐지 · AI 원인 설명 시연 웹앱

GAIA MicroSS 데이터의 CPU·메모리 수치로 이상을 탐지하고, 같은 시간대의 로그를 근거로 생성형 AI가 원인을 설명하는 Streamlit 웹앱입니다.

## 구조

| 파일 | 역할 |
|---|---|
| `app.py` | 웹앱. 저장소를 주기적으로 조회해 탐지 기준을 적용하고 레포트를 만듭니다 |
| `producer.py` | 서비스 하나의 수집기. 그 서비스의 메트릭 기록과 로그 파일을 읽어 시간차를 두고 저장소에 넣음 |
| `run_all.py` | 서비스마다 수집기를 하나씩, 서로 다른 프로세스로 띄움 |
| `setup_services.py` | 합쳐져 있는 과거 데이터를 서비스별 폴더(`services/<서비스>/metrics.csv`, `app.log`)로 나눔 |
| `detection.py` | 탐지 로직 (평균±K·표준편차, 중앙값±K·보정 MAD, 평가, K값 비교) |
| `explain.py` | 프롬프트 구성, OpenAI 호출, 로그 인용 검증, 레포트 작성 |
| `ui.py` | 화면 조각(HTML)과 스타일 |
| `notify.py` | 새 경보를 Slack 웹훅과 이메일로 전송 |
| `report_docx.py` | 원인 분석 레포트를 Word 보고서 양식으로 작성 |
| `storage.py` | 저장소. 기본은 로컬 SQLite, Supabase 키가 있으면 Supabase |
| `data/` | 노트북에서 전처리한 메트릭(744,760행)과 로그(36,229행) |
| `supabase_schema.sql` | Supabase 테이블 생성 SQL |

기준(평소 범위)은 과거 데이터의 앞 70%로 정하고, producer는 뒤 30% 기간의 데이터를 재생합니다.

## 1. 내 컴퓨터에서 실행 (설정 없이 SQLite)

```
pip install -r requirements.txt
streamlit run app.py
```

다른 터미널에서:

```
python setup_services.py      # 처음 한 번
python run_all.py --reset
```

기본은 2021-08-29 18:30(UTC)부터 60배속(데이터 1분 = 실제 1초)입니다. 30초쯤 지나면 여러 서비스에서 메모리 장애가 이어집니다.

- `--speed 20`: 더 천천히
- `--start "2021-08-19 10:30"`: 다른 구간
- `--minutes 120`: 재생 길이
- `--reset`: 저장소의 기존 스트림을 비우고 시작

AI 레포트를 쓰려면 사이드바에 OpenAI API 키를 입력하거나, `.streamlit/secrets.toml.example`을 `secrets.toml`로 복사해 `OPENAI_API_KEY`를 채웁니다.

## 2. Streamlit Cloud 배포 (Supabase 필요)

Streamlit Cloud에서는 producer를 함께 돌릴 수 없으므로, 웹앱은 Cloud에서, producer는 내 컴퓨터에서 실행하고 둘이 Supabase를 공유합니다.

1. Supabase에서 프로젝트를 만들고 SQL Editor에서 `supabase_schema.sql`을 실행합니다.
2. Supabase의 API 설정에서 Project URL, anon(publishable) 키, service_role(secret) 키를 확인합니다.
3. 이 폴더를 GitHub 저장소에 올립니다. (`secrets.toml`과 `stream.db`는 `.gitignore`로 제외됩니다)
4. Streamlit Cloud에서 저장소와 `app.py`를 지정해 앱을 만들고, Secrets에 아래를 넣습니다.

   ```
   OPENAI_API_KEY = "..."
   OPENAI_MODEL = "gpt-6.2-sol"
   SUPABASE_URL = "https://xxxx.supabase.co"
   SUPABASE_KEY = "anon 키"
   ```

5. 내 컴퓨터의 `.streamlit/secrets.toml`에 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`(service_role 키)를 넣고 `python setup_services.py`(처음 한 번)와 `python run_all.py --reset`을 실행합니다.

service_role 키는 쓰기 권한이 있으므로 GitHub와 Streamlit Cloud에는 넣지 않습니다.

## 화면

왼쪽 메뉴의 여섯 쪽으로 나뉩니다.

- **대시보드**: 전체 서비스를 한 번에 봅니다. 요약, 평소 범위를 넘은 서비스 수의 추이, 상태 변화 기록, 서비스별 사용률 막대, 전체 서비스의 작은 그래프.
- **서비스**: 서비스 하나를 깊게 봅니다. 지금 CPU와 메모리 값(상한까지 남은 정도), 지표별 큰 그래프, 그 서비스의 경보와 최근 로그.
- **경보**: 왼쪽 목록에서 경보를 고르면 오른쪽에 그 경보의 수치와 그래프가 나오고, 아래 탭에서 처리(확인함·해결됨, 담당자, 메모), AI 원인 분석, 관련 로그를 한 화면에서 다룹니다.
- **로그**: 구간, 수준, 서비스, 검색어로 로그를 찾고 CSV로 저장합니다.
- **리포트**: 기간 요약(이상 구간 수, 기준 초과 시간, 서비스별 집계)과 저장된 AI 분석 레포트.
- **설정**: 탐지 기준(방식, K, 집계 단위와 그 성능 평가), 서비스별 기준, 컬럼 매핑, 알림과 AI, 내 데이터로 시험(CSV 업로드).

설정에서 바꾼 값은 '저장'을 눌러야 대시보드와 경보에 적용되고, 저장소에 남아 다시 접속해도 유지됩니다.

## 알림 보내기

새 경보가 생기면 Slack 웹훅과 이메일로 한 번씩 보냅니다. 주소와 비밀번호는 Secrets에 넣습니다.

```
SLACK_WEBHOOK_URL = "https://hooks.slack.com/services/..."
SMTP_HOST = "smtp.gmail.com"
SMTP_USER = "보내는 주소"
SMTP_PASSWORD = "앱 비밀번호"
ALERT_EMAIL_TO = "받는 주소"
```

화면을 처음 열었을 때 지난 경보가 한꺼번에 나가지 않도록, 데이터 시각 기준 최근 15분 안에 시작한 경보만 보냅니다.

## 저장되는 것

경보 처리 내용, 레포트 이력, 서비스별 기준, 컬럼 매핑, 알림 기록은 저장소의 `app_state` 표에 들어갑니다. `producer.py --reset`은 스트림과 경보 처리 내용, 알림 기록을 비우고, 레포트 이력과 서비스별 기준은 남깁니다. Supabase 없이 Streamlit Cloud에서 실행하면 앱이 다시 시작될 때 이 내용이 사라집니다.

## 알아둘 점

- 데이터 시각은 모두 UTC입니다.
- 이 데이터의 로그는 대부분 장애 주입 기록과 반복 안내문입니다. 장애 구간 200건을 표본으로 확인했을 때 약 78%는 주입 로그 말고 같은 서비스의 다른 로그가 없었습니다. 사이드바의 "장애 주입 로그 제외"를 켜면 AI가 근거 부족으로 판단을 보류하는지 확인할 수 있습니다.
- CPU 장애는 약 3초로 짧아 1분 단위 수치로는 탐지되지 않습니다.

## 수집 구조: 서비스마다 수집기 하나

실제 운영에서는 서비스마다 다른 서버, 다른 경로에 로그가 쌓이고, 서비스마다 수집기(agent)가 따로 붙습니다. 이 프로젝트도 같은 모양입니다.

```
services/webservice1/app.log, metrics.csv ──▶ producer.py webservice1 ─┐
services/dbservice1/app.log,  metrics.csv ──▶ producer.py dbservice1  ─┼─▶ 저장소 ◀── 웹앱
...                                                                    ─┘
```

- 서비스마다 읽을 파일의 위치는 `services.toml`에 있습니다. 경로를 바꾸거나 `--log`로 지정하면 다른 위치의 로그를 읽습니다.
- 수집기는 서로 독립적입니다. `python producer.py webservice2`처럼 하나만 띄울 수 있고, 하나를 멈추면 대시보드에서 그 서비스의 값만 멈춥니다.
- 따로 떠 있는 수집기들이 같은 시점의 데이터를 보내도록 '재생 시계'를 저장소에 적어 두고 함께 봅니다. 나중에 띄운 수집기는 그동안 쌓인 것을 먼저 보내고 합류합니다.
- 화면의 새 경보 알림을 누르면 `/alarms?alarm=<경보 ID>` 주소로 그 경보가 열립니다.

## 시연 실행 (윈도우)

노트북마다 한 번만 저장소 주소와 키를 등록합니다. 등록한 뒤에는 명령 프롬프트를 새로 엽니다.

```
setx SUPABASE_URL "https://<프로젝트>.supabase.co"
setx SUPABASE_SERVICE_KEY "<Supabase의 Secret key>"
```

그다음부터는 `start_demo.bat`을 더블클릭하면 됩니다. 저장소를 비우고, 서비스마다 창을 하나씩 열어 그 서비스의 수집기를 실행합니다.
기본은 `webservice2`와 `logservice1`이고, `start_demo.bat webservice1 dbservice1`처럼 바꿀 수 있습니다.

노트북을 쓸 수 없을 때는 GitHub의 Actions 탭에서 "수집기 실행"을 눌러 같은 수집기를 GitHub의 서버에서 돌릴 수 있습니다.
