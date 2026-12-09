# 서버 이상 탐지 · AI 원인 설명 시연 웹앱

GAIA MicroSS 데이터의 CPU·메모리 수치로 이상을 탐지하고, 같은 시간대의 로그를 근거로 생성형 AI가 원인을 설명하는 Streamlit 웹앱입니다.

## 구조

| 파일 | 역할 |
|---|---|
| `app.py` | 웹앱. 저장소를 주기적으로 조회해 탐지 기준을 적용하고 레포트를 만듭니다 |
| `producer.py` | 과거 데이터를 실제 시간차를 두고 저장소에 넣는 별도 프로세스 |
| `detection.py` | 탐지 로직 (평균±K·표준편차, 중앙값±K·보정 MAD, 평가, K값 비교) |
| `explain.py` | 프롬프트 구성, OpenAI 호출, 로그 인용 검증, 레포트 작성 |
| `ui.py` | 화면 조각(HTML)과 스타일 |
| `notify.py` | 새 경보를 Slack 웹훅과 이메일로 전송 |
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
python producer.py --reset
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

5. 내 컴퓨터의 `.streamlit/secrets.toml`에 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`(service_role 키)를 넣고 `python producer.py --reset`을 실행합니다.

service_role 키는 쓰기 권한이 있으므로 GitHub와 Streamlit Cloud에는 넣지 않습니다.

## 화면

- **실시간 모니터링**: 저장소를 주기적으로 조회합니다. 요약, 서비스별 상태 표, 평소 범위 상한이 그려진 그래프, 상태 변화 기록을 보여줍니다.
- **경보 관리**: 경보마다 처리 상태(열림, 확인함, 해결됨), 담당자, 메모를 남깁니다.
- **AI 원인 설명**: 이상 구간을 고르면 수치와 같은 시간대의 로그로 "원인 후보 → 판단 근거 → 확신도 → 권장 조치" 레포트를 만들고, 인용·정답·반복 일관성을 검증합니다. 생성한 레포트는 이력에 저장됩니다.
- **로그 탐색**: 조회 구간, 수준, 서비스, 검색어로 로그를 찾고 CSV로 저장합니다.
- **기간 요약**: 평가 기간에서 고른 날짜 범위의 이상 구간 수, 기준 초과 시간, 서비스별 집계, 유형별 집계를 보여줍니다.
- **탐지 기준 평가**: 뒤 30% 기간으로 Precision, Recall, F1, 오탐 수, 혼동 행렬, 방식·K값 비교를 계산합니다.
- **컬럼 매핑**: 저장소에 들어오는 원본 데이터의 어떤 컬럼을 시각, 서비스, CPU, 메모리, 정답 라벨로 쓸지 고릅니다. 각 컬럼이 역할에 맞게 읽히는지 점검하고 결과를 미리 본 뒤 저장합니다.
- **데이터 업로드**: 내 CSV를 올려 컬럼을 맞춘 뒤 같은 방식으로 탐지합니다. 예시 파일을 내려받을 수 있습니다.
- **설정**: 서비스별 K와 알림 끄기, 알림 채널 상태와 시험 알림.
- **사이드바**: 탐지 방식, K, 사용할 지표, 집계 단위, 새로고침 주기, AI 설정.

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
