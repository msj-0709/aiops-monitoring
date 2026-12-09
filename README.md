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

- **실시간 모니터링**: 저장소를 주기적으로 조회합니다. 평소 범위 상한(점선), 탐지된 이상(빨간 점), 실제 장애 구간(음영), 새 이상 알림을 보여줍니다.
- **AI 원인 설명**: 이상 구간을 고르면 수치와 같은 시간대의 로그로 프롬프트를 만들고, "원인 후보 → 판단 근거 → 확신도 → 권장 조치" 형식의 레포트를 생성합니다. 인용한 로그가 실제 입력에 있는지, 실제 장애 유형과 맞는지, 반복했을 때 같은지 검증하고, 레포트를 파일로 내려받을 수 있습니다.
- **탐지 기준 평가**: 뒤 30% 기간으로 Precision, Recall, F1, 오탐 수, 혼동 행렬, 방식·K값 비교를 계산합니다.
- **사이드바**: 탐지 방식, K, 사용할 지표, 집계 단위, 컬럼 매핑, 새로고침 주기, AI 설정을 바꿀 수 있습니다.

## 알아둘 점

- 데이터 시각은 모두 UTC입니다.
- 이 데이터의 로그는 대부분 장애 주입 기록과 반복 안내문입니다. 장애 구간 200건을 표본으로 확인했을 때 약 78%는 주입 로그 말고 같은 서비스의 다른 로그가 없었습니다. 사이드바의 "장애 주입 로그 제외"를 켜면 AI가 근거 부족으로 판단을 보류하는지 확인할 수 있습니다.
- CPU 장애는 약 3초로 짧아 1분 단위 수치로는 탐지되지 않습니다.
