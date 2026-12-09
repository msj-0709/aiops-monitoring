"""서버 이상 탐지 + 생성형 AI 원인 설명 웹앱 (Streamlit).

실행:  streamlit run app.py
데이터: 별도 프로세스 producer.py가 저장소(SQLite 또는 Supabase)에 흘려보내는 스트림을 주기적으로 조회합니다.
"""
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import detection as det
import explain as ex
import notify
import ui
from storage import get_store

st.set_page_config(page_title="서비스 모니터링", page_icon="📈", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

METRIC_LABELS = ex.METRIC_LABELS
ALL_METRICS = ["cpu_usage", "memory_usage"]
DEFAULT_MODEL = "gpt-6.2-sol"
FONT = "'Open Sans', 'Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif"
INCIDENT_STATES = ["열림", "확인함", "해결됨"]
STATE_KIND = {"열림": "alarm", "확인함": "na", "해결됨": "ok"}


def html(content):
    """HTML 조각을 화면에 그림 (구버전 Streamlit에서는 markdown으로 대체)."""
    if hasattr(st, "html"):
        st.html(content)
    else:
        st.markdown(content, unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# 설정값과 데이터 불러오기
# ----------------------------------------------------------------------------
def secret(name, default=None):
    """Streamlit Cloud의 Secrets 또는 환경변수에서 값을 읽음."""
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.environ.get(name, default)


@st.cache_resource
def store():
    try:
        settings = dict(st.secrets)
    except Exception:
        settings = None
    return get_store(settings)


@st.cache_data(show_spinner="과거 데이터를 불러오는 중입니다...")
def history():
    return det.load_history()


@st.cache_data(show_spinner="기준 기간과 평가 기간을 나누는 중입니다...")
def prepared(minutes, metrics):
    """집계 후 시간순으로 앞 70%(기준 설정) / 뒤 30%(평가) 분리."""
    df = det.aggregate(history(), minutes, list(metrics))
    return det.split_by_time(df)


@st.cache_data(show_spinner=False)
def baseline(minutes, method, metrics):
    train, _, _ = prepared(minutes, metrics)
    return det.make_baseline(train, method, list(metrics))


@st.cache_data(show_spinner="K값별 성능을 계산하는 중입니다...")
def k_table(minutes, metrics):
    train, test, _ = prepared(minutes, metrics)
    return det.k_comparison(train, test, list(metrics))


@st.cache_data(show_spinner="기간 요약을 계산하는 중입니다...")
def period_events(minutes, method, k, metrics):
    """평가 기간 전체에서 탐지된 이상 구간 (기간 요약용)."""
    _, test, _ = prepared(minutes, metrics)
    center, spread = baseline(minutes, method, metrics)
    detected = det.detect(test, center, spread, k, list(metrics))
    return det.to_events(detected, list(metrics), 2 * minutes)


@st.cache_data(ttl=5, show_spinner=False)
def service_settings():
    """서비스별 기준: {서비스: {"k": 숫자 또는 None, "muted": bool}}"""
    try:
        return store().get_state("service_setting")
    except Exception:
        return {}


DEFAULT_MAPPING = {"time": "time", "service": "service", "cpu_usage": "cpu_usage", "memory_usage": "memory_usage",
                   "label": "is_anomaly", "unit": "ratio"}
MAPPING_ROLES = [("time", "시각"), ("service", "서비스"), ("cpu_usage", "CPU 사용률"), ("memory_usage", "메모리 사용률")]


@st.cache_data(ttl=5, show_spinner=False)
def load_mapping():
    """저장된 컬럼 매핑 (없으면 기본값). 컬럼 매핑 탭에서 바꿉니다."""
    try:
        saved = store().get_state("config").get("mapping", {})
    except Exception:
        saved = {}
    return {**DEFAULT_MAPPING, **saved}


def apply_mapping(raw, mapping, metrics):
    """원본 표에 컬럼 매핑을 적용해 표준 형식(time, service, 지표, is_anomaly)으로 바꿈."""
    scale = 100.0 if mapping.get("unit") == "percent" else 1.0
    df = pd.DataFrame({"time": pd.to_datetime(raw[mapping["time"]], errors="coerce"),
                       "service": raw[mapping["service"]].astype(str)})
    for m in metrics:
        df[m] = pd.to_numeric(raw[mapping[m]], errors="coerce") / scale
    label = mapping.get("label")
    if label and label in raw.columns:
        df["is_anomaly"] = (pd.to_numeric(raw[label], errors="coerce").fillna(0) > 0).astype(int)
    if "anomaly_type" in raw.columns:
        df["anomaly_type"] = raw["anomaly_type"]
    return df


@st.cache_data(show_spinner=False)
def sample_csv():
    """업로드 기능을 시험해 볼 예시 파일 (서비스 3개, 3일)."""
    df = history()
    part = df[(df["time"] >= "2021-08-27") & (df["time"] < "2021-08-30")
              & df["service"].isin(["dbservice1", "redisservice1", "webservice2"])]
    part = part.rename(columns={"time": "timestamp", "cpu_usage": "cpu", "memory_usage": "mem", "is_anomaly": "label"})
    return part[["timestamp", "service", "cpu", "mem", "label"]].to_csv(index=False)


def read_stream(mapping, minutes, metrics, limit=8000):
    """저장소에서 최근 스트림을 읽어 컬럼 매핑과 집계를 적용."""
    raw = store().fetch_metrics(limit=limit)
    if raw.empty:
        return pd.DataFrame()
    df = apply_mapping(raw, mapping, metrics)
    df = df.dropna(subset=["time"])
    return det.aggregate(df, minutes, list(metrics))


def label_runs(df):
    """정답 라벨(is_anomaly=1)이 이어지는 구간의 (시작, 끝) 목록."""
    if "is_anomaly" not in df.columns or df.empty:
        return []
    flagged = df["is_anomaly"] == 1
    block = (flagged != flagged.shift()).cumsum()
    return [(g["time"].min(), g["time"].max()) for _, g in df[flagged].groupby(block[flagged])]


def style_chart(fig, title, height):
    """콘솔의 컨테이너처럼 흰 바탕에 제목을 왼쪽 위에 둠."""
    fig.update_layout(title=dict(text=f"<b>{title}</b>", font=dict(family=FONT, size=17, color=ui.INK), x=0.012, xanchor="left", y=0.965, yanchor="top"),
                      height=height, margin=dict(l=10, r=14, t=52, b=10), paper_bgcolor=ui.SURFACE, plot_bgcolor=ui.SURFACE,
                      font=dict(family=FONT, color=ui.INK, size=12), hoverlabel=dict(font=dict(family=FONT)))
    fig.update_xaxes(showgrid=False, linecolor=ui.LINE, tickfont=dict(color=ui.MUTED))
    fig.update_yaxes(gridcolor=ui.DIVIDER, zeroline=False, tickfont=dict(color=ui.MUTED))
    return fig


def make_chart(data, metrics, minutes, title, percent=True):
    """지표별 추이 + 평소 범위 상한(점선) + 탐지된 시점(빨간 점) + 실제 장애 구간(음영)."""
    number = "%{y:.1%}" if percent else "%{y:,.4g}"
    fig = make_subplots(rows=len(metrics), cols=1, shared_xaxes=True, vertical_spacing=0.13,
                        subplot_titles=[METRIC_LABELS.get(m, m) for m in metrics])
    for i, m in enumerate(metrics, start=1):
        fig.add_trace(go.Scatter(x=data["time"], y=data[m], mode="lines", name=METRIC_LABELS.get(m, m),
                                 line=dict(color=ui.BLUE, width=1.8), showlegend=False,
                                 hovertemplate="%{x|%m-%d %H:%M}<br>" + number + "<extra></extra>"), row=i, col=1)
        fig.add_trace(go.Scatter(x=data["time"], y=data[f"upper_{m}"], mode="lines", name="평소 범위 상한",
                                 line=dict(color=ui.ORANGE, width=1.3, dash="dash"), showlegend=False,
                                 hoverinfo="skip"), row=i, col=1)
        hits = data[data[f"over_{m}"]]
        fig.add_trace(go.Scatter(x=hits["time"], y=hits[m], mode="markers", name="탐지된 이상",
                                 marker=dict(color=ui.RED, size=7), showlegend=False,
                                 hovertemplate="%{x|%m-%d %H:%M}<br>" + number + " 기준 초과<extra></extra>"), row=i, col=1)
    for start, end in label_runs(data):
        fig.add_vrect(x0=start, x1=end + pd.Timedelta(minutes=minutes), fillcolor=ui.BAND, opacity=0.7,
                      line_width=0, layer="below", row="all", col=1)
    fig.update_annotations(font=dict(family=FONT, size=13, color=ui.MUTED), x=0.012, xanchor="left")
    style_chart(fig, title, 185 * len(metrics) + 80)
    if percent:
        fig.update_yaxes(tickformat=".0%")
    return fig


def event_id(event):
    return f"{event['service']}|{pd.Timestamp(event['start']).isoformat()}"


def event_label(event):
    metric = ui.METRIC_LABELS.get(event["peak_metric"], event["peak_metric"])
    return f"{event['start']:%m-%d %H:%M}  {event['service']}  {metric} {ui.pct(event['peak_value'])}"


def pick_service(services, default, key):
    """서비스 선택. 알약 모양 버튼을 쓸 수 있으면 쓰고, 없으면 선택 상자."""
    if st.session_state.get(key) not in services:
        st.session_state[key] = default
    if hasattr(st, "pills"):
        chosen = st.pills("서비스", services, selection_mode="single", key=key, label_visibility="collapsed")
    else:
        chosen = st.selectbox("서비스", services, key=key, label_visibility="collapsed")
    return chosen or default


# ----------------------------------------------------------------------------
# 사이드바: 전처리와 탐지 기준 설정
# ----------------------------------------------------------------------------
st.sidebar.header("탐지 기준")
method = st.sidebar.radio("평소 범위를 정하는 방식", options=list(det.METHOD_NAMES), format_func=det.METHOD_NAMES.get,
                          help="위쪽 기준 = 중심값 + K × 퍼진 정도")
k = st.sidebar.slider("계수 K", min_value=1.5, max_value=5.0, value=3.0, step=0.5,
                      help="클수록 범위가 넓어져 오탐은 줄고 미탐은 늘어납니다. 서비스별로 다르게 하려면 설정 탭을 쓰세요")
metrics = st.sidebar.multiselect("사용할 지표", ALL_METRICS, default=ALL_METRICS, format_func=METRIC_LABELS.get)
if not metrics:
    st.sidebar.warning("지표를 하나 이상 골라야 합니다. 두 지표를 모두 사용합니다.")
    metrics = ALL_METRICS
metrics = tuple(metrics)
min_points = st.sidebar.slider("알림으로 볼 최소 연속 시점 수", 1, 5, 2,
                               help="기준을 한 번만 살짝 넘은 경우를 알림에서 뺍니다. 평가 점수에는 영향을 주지 않습니다")

st.sidebar.header("전처리")
minutes = st.sidebar.selectbox("집계 단위", [1, 5, 10], format_func=lambda v: f"{v}분",
                               help="이 단위로 묶어 평균을 낸 뒤 탐지합니다. 기준도 같은 단위로 다시 계산합니다")
mapping = load_mapping()
st.sidebar.caption("들어오는 데이터의 컬럼을 맞추려면 '컬럼 매핑' 탭을 쓰세요.")

st.sidebar.header("화면")
refresh = st.sidebar.slider("새로고침 주기(초)", 1, 10, 2)
window = st.sidebar.slider("그래프에 보여줄 최근 구간(분)", 30, 600, 180, step=30)

st.sidebar.header("AI 원인 설명")
model = st.sidebar.text_input("OpenAI 모델", value=secret("OPENAI_MODEL", DEFAULT_MODEL))
api_key = secret("OPENAI_API_KEY")
if api_key:
    st.sidebar.caption("OpenAI API 키가 Secrets에 설정되어 있습니다.")
else:
    api_key = st.sidebar.text_input("OpenAI API 키", type="password", help="Secrets에 OPENAI_API_KEY를 넣으면 이 칸은 사라집니다")
exclude_injection = st.sidebar.checkbox(
    "장애 주입 로그 빼고 분석", value=False,
    help="[memory_anomalies]처럼 원인이 그대로 적힌 로그를 AI에 주지 않습니다. 근거가 없을 때 판단을 보류하는지 확인할 수 있습니다")
pad_minutes = st.sidebar.slider("이상 구간 앞뒤로 볼 로그 범위(분)", 0, 30, 10, step=5)
repeats = st.sidebar.slider("반복 분석 횟수", 1, 3, 1, help="2 이상이면 같은 사례를 여러 번 분석해 답이 같은지 확인합니다")

center, spread = baseline(minutes, method, metrics)
gap_minutes = 2 * minutes
criteria_text = f"{det.METHOD_NAMES[method]}, K={k:g}, 집계 {minutes}분"

# 알림 채널 (주소와 비밀번호는 Secrets나 환경변수에서만 읽음)
WEBHOOK_URL = secret("SLACK_WEBHOOK_URL")
EMAIL_CONFIG = None
if secret("SMTP_HOST") and secret("SMTP_USER") and secret("SMTP_PASSWORD") and secret("ALERT_EMAIL_TO"):
    EMAIL_CONFIG = {"host": secret("SMTP_HOST"), "port": secret("SMTP_PORT", 465), "user": secret("SMTP_USER"),
                    "password": secret("SMTP_PASSWORD"), "to": secret("ALERT_EMAIL_TO")}
APP_URL = secret("APP_URL", "")


def detect_stream(limit=8000):
    """스트림을 읽어 탐지까지 적용. (탐지 결과, 알림으로 볼 이상 구간) 반환.

    서비스별 기준(설정 탭)을 반영합니다: 서비스별 K, 알림 끔.
    """
    stream = read_stream(mapping, minutes, metrics, limit)
    if stream.empty:
        return stream, pd.DataFrame()
    settings = service_settings()
    k_by_service = {s: v["k"] for s, v in settings.items() if v.get("k")}
    muted = [s for s, v in settings.items() if v.get("muted")]
    detected = det.detect(stream, center, spread, k, list(metrics), k_by_service)
    detected.loc[detected["service"].isin(muted), "pred"] = False
    events = det.to_events(detected, list(metrics), gap_minutes)
    return detected, events[events["points"] >= min_points].reset_index(drop=True)


def notify_new_events(events, latest):
    """새 경보를 화면 알림과 외부 채널로 한 번씩만 보냄."""
    seen = st.session_state.setdefault("seen_events", set())
    fresh = [e for _, e in events.iterrows() if event_id(e) not in seen]
    if not fresh:
        return
    channels_on = bool(WEBHOOK_URL or EMAIL_CONFIG) and st.session_state.get("notify_on", True)
    try:
        notified = store().get_state("notified") if channels_on else {}
    except Exception:
        notified, channels_on = {}, False
    for event in fresh:
        key = event_id(event)
        seen.add(key)
        st.toast(f"{event['service']}에서 이상을 탐지했습니다 ({event['start']:%H:%M})", icon="🚨")
        # 화면을 처음 열었을 때 지난 경보가 한꺼번에 나가지 않도록, 최근 15분 안에 시작한 것만 외부로 전송
        recent = latest - event["start"] <= pd.Timedelta(minutes=15)
        if channels_on and recent and key not in notified:
            text = notify.alert_text(event, criteria_text, ui.METRIC_LABELS.get(event["peak_metric"], event["peak_metric"]), APP_URL)
            results = notify.send_alert(text, WEBHOOK_URL, EMAIL_CONFIG)
            try:
                store().put_state("notified", key, {"service": event["service"], "start": str(event["start"]), "results": results})
            except Exception:
                pass


# ----------------------------------------------------------------------------
# 머리말: 최신 데이터 시각을 주기적으로 갱신
# ----------------------------------------------------------------------------
@st.fragment(run_every=f"{refresh}s")
def top():
    try:
        detected, _ = detect_stream(limit=200)
    except Exception:
        detected = pd.DataFrame()
    latest = None if detected.empty else detected["time"].max()
    html(ui.topbar(latest, store().name, window))


top()
(tab_live, tab_incident, tab_report, tab_logs, tab_period, tab_eval,
 tab_mapping, tab_upload, tab_settings) = st.tabs(["실시간 모니터링", "경보 관리", "AI 원인 설명", "로그 탐색", "기간 요약",
                                                   "탐지 기준 평가", "컬럼 매핑", "데이터 업로드", "설정"])


# ----------------------------------------------------------------------------
# 1) 실시간 모니터링: 저장소를 주기적으로 조회
# ----------------------------------------------------------------------------
@st.fragment(run_every=f"{refresh}s")
def live_view():
    try:
        detected, events = detect_stream()
    except Exception as error:
        st.error(f"스트림을 읽지 못했습니다: {error}")
        return
    if detected.empty:
        st.info("아직 들어온 데이터가 없습니다. 다른 터미널에서 `python producer.py --reset`을 실행하면 이 화면이 채워집니다.")
        return

    latest = detected["time"].max()
    notify_new_events(events, latest)
    muted = [s for s, v in service_settings().items() if v.get("muted")]
    services = sorted(detected["service"].unique())
    default_service = events.iloc[0]["service"] if len(events) else services[0]
    selected = st.session_state.get("live_service")
    selected = selected if selected in services else default_service
    recent = detected[detected["time"] >= latest - pd.Timedelta(minutes=window)]

    html(ui.summary(detected, events, criteria_text) + ui.gap() + ui.service_table(detected, list(metrics), selected, muted=muted))
    service = pick_service(services, default_service, "live_service")

    chart_col, history_col = st.columns([5, 3])
    with chart_col:
        st.plotly_chart(make_chart(recent[recent["service"] == service], list(metrics), minutes, service), key="live_chart")
        html(ui.legend())
    with history_col:
        html(ui.alarm_history(events, latest, gap_minutes))


with tab_live:
    live_view()


# ----------------------------------------------------------------------------
# 2) 경보 관리: 경보마다 처리 상태, 담당자, 메모
# ----------------------------------------------------------------------------
with tab_incident:
    try:
        detected, events = detect_stream()
        incident_states = store().get_state("incident")
    except Exception as error:
        detected, events, incident_states = pd.DataFrame(), pd.DataFrame(), {}
        st.error(f"경보 목록을 읽지 못했습니다: {error}")
    if events.empty:
        st.info("처리할 경보가 아직 없습니다. 데이터가 들어와 이상이 탐지되면 여기에 쌓입니다.")
        st.button("목록 새로고침", key="incident_refresh_empty")
    else:
        records = []
        for _, e in events.iterrows():
            saved = incident_states.get(event_id(e), {})
            records.append({"id": event_id(e), "event": e, "status": saved.get("status", "열림"),
                            "assignee": saved.get("assignee", ""), "note": saved.get("note", "")})
        counts = {state: sum(r["status"] == state for r in records) for state in INCIDENT_STATES}
        html(ui.key_values("경보 처리 현황", [("열림", counts["열림"]), ("확인함", counts["확인함"]),
                                          ("해결됨", counts["해결됨"]), ("전체", len(records))]))

        filter_col, refresh_col = st.columns([5, 1])
        shown_state = filter_col.selectbox("상태로 거르기", ["전체"] + INCIDENT_STATES, key="incident_filter")
        refresh_col.write("")
        refresh_col.button("목록 새로고침", key="incident_refresh")
        shown = [r for r in records if shown_state in ("전체", r["status"])]
        table = pd.DataFrame([{
            "시작": f"{r['event']['start']:%m-%d %H:%M}", "서비스": r["event"]["service"],
            "내용": f"{ui.METRIC_LABELS.get(r['event']['peak_metric'], r['event']['peak_metric'])} {ui.pct(r['event']['peak_value'])} (상한 {ui.pct(r['event']['peak_upper'])})",
            "처리 상태": ui.status(STATE_KIND[r["status"]], r["status"]), "담당자": r["assignee"] or "–", "메모": r["note"] or "–",
        } for r in shown])
        html(ui.data_table(f"경보 ({len(shown)})", table, "최근 스트림에서 탐지된 경보입니다.", wrap=("메모",),
                           empty="이 상태의 경보가 없습니다."))

        if shown:
            html(ui.gap())
            by_id = {r["id"]: r for r in shown}
            chosen_id = st.selectbox("처리할 경보", list(by_id), format_func=lambda i: event_label(by_id[i]["event"]), key="incident_pick")
            current = by_id[chosen_id]
            state_col, owner_col = st.columns(2)
            new_status = state_col.selectbox("처리 상태", INCIDENT_STATES, index=INCIDENT_STATES.index(current["status"]), key=f"st_{chosen_id}")
            new_assignee = owner_col.text_input("담당자", value=current["assignee"], key=f"as_{chosen_id}")
            new_note = st.text_area("메모", value=current["note"], key=f"nt_{chosen_id}", placeholder="확인한 내용이나 조치한 내용을 적어 두세요")
            if st.button("처리 내용 저장", type="primary", key="incident_save"):
                try:
                    store().put_state("incident", chosen_id, {"status": new_status, "assignee": new_assignee.strip(), "note": new_note.strip(),
                                                              "service": current["event"]["service"], "start": str(current["event"]["start"])})
                    st.success("처리 내용을 저장했습니다.")
                    st.rerun()
                except Exception as error:
                    st.error(f"저장하지 못했습니다: {error}")


# ----------------------------------------------------------------------------
# 3) AI 원인 설명 레포트
# ----------------------------------------------------------------------------
def show_report(result, context, logs, event):
    """레포트와 검증 결과를 그리고, 내려받을 마크다운을 돌려줌."""
    if result["errors"]:
        st.error("AI 응답을 처리하지 못한 실행이 있습니다: " + " / ".join(result["errors"]))
    if not result["reports"]:
        return None
    report = result["reports"][0]
    html(ui.report(report))
    html(ui.gap())

    citations = ex.verify_citations(report, logs)
    comparison = ex.compare_with_actual(report, event.get("actual_type"))
    consistency = None
    consistency_text = None
    if len(result["categories"]) > 1:
        consistency = {"consistent": result["consistent"], "categories": result["categories"]}
        consistency_text = ("일치" if result["consistent"] else "불일치") + f" (실행별 1순위 분류: {', '.join(result['categories'])})"
    html(ui.checks(citations, comparison, consistency))

    markdown = ex.report_to_markdown(context, report, logs, citations, comparison, consistency_text, criteria_text)
    file_name = f"report_{event['service']}_{pd.Timestamp(event['start']):%Y%m%d_%H%M}.md"
    st.download_button("레포트 파일로 저장", markdown, file_name=file_name, mime="text/markdown")
    return markdown


def save_report(event, result, markdown):
    """생성한 레포트를 이력에 저장."""
    report = result["reports"][0]
    created = pd.Timestamp.now(tz="UTC")
    store().put_state("report", f"{event_id(event)}|{created:%Y%m%d%H%M%S}", {
        "created": created.isoformat(), "service": event["service"], "start": str(event["start"]), "model": model,
        "category": ex.top_category(report), "insufficient": bool(report.get("insufficient_evidence")),
        "cause": (report.get("cause_candidates") or [{}])[0].get("cause", ""), "markdown": markdown})


with tab_report:
    try:
        detected, events = detect_stream()
    except Exception as error:
        detected, events = pd.DataFrame(), pd.DataFrame()
        st.error(f"스트림을 읽지 못했습니다: {error}")
    if events.empty:
        st.info("분석할 이상 구간이 아직 없습니다. producer.py가 데이터를 넣기 시작하면 여기에 목록이 생깁니다.")
        st.button("목록 새로고침")
    else:
        pick_col, refresh_col = st.columns([5, 1])
        chosen = pick_col.selectbox("분석할 이상 구간", list(events.index), format_func=lambda i: event_label(events.loc[i]))
        refresh_col.write("")
        refresh_col.button("목록 새로고침")
        event = events.loc[chosen].to_dict()
        context = ex.build_context(event, detected, list(metrics))
        pad = pd.Timedelta(minutes=pad_minutes + minutes)
        try:
            raw_logs = store().fetch_logs(pd.Timestamp(event["start"]) - pad, pd.Timestamp(event["end"]) + pad)
        except Exception as error:
            raw_logs = pd.DataFrame()
            st.error(f"로그를 읽지 못했습니다: {error}")
        logs = ex.select_logs(raw_logs, event["service"], event["start"], event["end"],
                              pad_minutes=pad_minutes + minutes, exclude_injection=exclude_injection)

        left, right = st.columns(2)
        with left:
            log_note = "AI에 주는 로그입니다." + (" 장애 주입 로그는 뺐습니다." if exclude_injection else "")
            html(ui.facts(event, context) + ui.gap() + ui.log_table(logs, log_note))
            with st.expander("AI에 보내는 프롬프트 전체 보기"):
                for message in ex.build_messages(context, logs):
                    st.caption(message["role"])
                    st.code(message["content"], language="markdown")
        with right:
            event_key = f"{event['service']}|{event['start']}|{exclude_injection}|{pad_minutes}|{repeats}|{model}"
            if st.button("원인 분석하기", type="primary"):
                if not api_key:
                    st.warning("OpenAI API 키가 없습니다. 사이드바에 키를 입력하거나 Secrets에 OPENAI_API_KEY를 넣어 주세요.")
                else:
                    with st.spinner("수치와 로그를 분석하는 중입니다..."):
                        result = ex.explain(context, logs, lambda messages: ex.call_openai(messages, model, api_key), repeats)
                    st.session_state["report"] = {"key": event_key, "result": result, "saved": False}
            saved = st.session_state.get("report")
            if saved and saved["key"] == event_key:
                markdown = show_report(saved["result"], context, logs, event)
                if markdown and not saved["saved"]:
                    try:
                        save_report(event, saved["result"], markdown)
                        saved["saved"] = True
                    except Exception as error:
                        st.warning(f"레포트 이력에 저장하지 못했습니다: {error}")
            else:
                html(ui.container("원인 분석 레포트", ui.note("'원인 분석하기'를 누르면 왼쪽 자료만 근거로 원인 후보, 판단 근거, 확신도, 권장 조치를 작성합니다.")))

    # 레포트 이력
    html(ui.gap())
    try:
        saved_reports = store().get_state("report")
    except Exception as error:
        saved_reports = {}
        st.error(f"레포트 이력을 읽지 못했습니다: {error}")
    keys = sorted(saved_reports, key=lambda key: saved_reports[key].get("created", ""), reverse=True)
    history_table = pd.DataFrame([{
        "작성 시각(UTC)": pd.Timestamp(saved_reports[key]["created"]).strftime("%m-%d %H:%M"),
        "서비스": saved_reports[key].get("service", ""), "이상 시작": str(saved_reports[key].get("start", ""))[5:16],
        "원인": "(판단 보류)" if saved_reports[key].get("insufficient") else saved_reports[key].get("cause", ""),
        "분류": saved_reports[key].get("category", ""), "모델": saved_reports[key].get("model", ""),
    } for key in keys[:20]])
    html(ui.data_table(f"레포트 이력 ({len(keys)})", history_table, "생성한 레포트는 자동으로 저장됩니다. 최근 20건을 보여줍니다.",
                       wrap=("원인",), empty="아직 저장된 레포트가 없습니다."))
    if keys:
        opened = st.selectbox("다시 열 레포트", keys, key="report_history_pick",
                              format_func=lambda key: f"{pd.Timestamp(saved_reports[key]['created']):%m-%d %H:%M}  {saved_reports[key].get('service', '')}")
        with st.expander("레포트 내용 보기"):
            st.markdown(saved_reports[opened].get("markdown", ""))
        st.download_button("이 레포트 파일로 저장", saved_reports[opened].get("markdown", ""),
                           file_name=f"report_{saved_reports[opened].get('service', 'service')}.md", mime="text/markdown", key="report_history_download")


# ----------------------------------------------------------------------------
# 4) 로그 탐색
# ----------------------------------------------------------------------------
with tab_logs:
    try:
        stream_now = read_stream(mapping, minutes, metrics, limit=200)
    except Exception:
        stream_now = pd.DataFrame()
    if stream_now.empty:
        st.info("아직 들어온 데이터가 없어 탐색할 로그가 없습니다.")
    else:
        latest_time = stream_now["time"].max()
        range_col, level_col, word_col = st.columns([2, 2, 3])
        back_minutes = range_col.selectbox("조회 구간", [30, 60, 180, 360, 720], index=2, format_func=lambda v: f"최근 {v}분", key="log_range")
        levels = level_col.multiselect("수준", ["INFO", "WARNING", "ERROR"], default=["INFO", "WARNING", "ERROR"], key="log_levels")
        keyword = word_col.text_input("검색어", key="log_keyword", placeholder="예: memory, failed, upload")
        log_services = st.multiselect("서비스 (비우면 전체)", sorted(stream_now["service"].unique()), key="log_services")
        try:
            found = store().fetch_logs(latest_time - pd.Timedelta(minutes=back_minutes), latest_time + pd.Timedelta(minutes=1), limit=5000)
        except Exception as error:
            found = pd.DataFrame(columns=["time", "service", "level", "content"])
            st.error(f"로그를 읽지 못했습니다: {error}")
        total = len(found)
        if levels:
            found = found[found["level"].isin(levels)]
        if log_services:
            found = found[found["service"].isin(log_services)]
        if keyword.strip():
            found = found[found["content"].astype(str).str.contains(keyword.strip(), case=False, regex=False)]
        by_level = found["level"].value_counts()
        html(ui.key_values("검색 결과", [("조건에 맞는 로그", f"{len(found):,}"), ("ERROR", int(by_level.get("ERROR", 0))),
                                        ("WARNING", int(by_level.get("WARNING", 0))), ("INFO", int(by_level.get("INFO", 0)))],
                           f"데이터 시각 {latest_time:%m-%d %H:%M} 기준 최근 {back_minutes}분에 들어온 로그 {total:,}건 중에서 찾았습니다."))
        html(ui.gap())
        shown_logs = found.sort_values("time", ascending=False).head(200)
        log_view = pd.DataFrame({"시각": pd.to_datetime(shown_logs["time"]).dt.strftime("%m-%d %H:%M:%S"), "서비스": shown_logs["service"],
                                 "수준": shown_logs["level"], "내용": shown_logs["content"]})
        html(ui.data_table(f"로그 ({len(found):,})", log_view, "최신 순으로 200건까지 보여줍니다.", wrap=("내용",),
                           empty="조건에 맞는 로그가 없습니다."))
        if len(found):
            st.download_button("검색 결과 CSV로 저장", found.to_csv(index=False), file_name="logs.csv", mime="text/csv", key="log_download")


# ----------------------------------------------------------------------------
# 5) 기간 요약
# ----------------------------------------------------------------------------
with tab_period:
    all_events = period_events(minutes, method, k, metrics)
    all_events = all_events[all_events["points"] >= min_points]
    _, test, cut_time = prepared(minutes, metrics)
    first_day, last_day = test["time"].min().date(), test["time"].max().date()
    picked = st.date_input("요약할 기간", value=(first_day, last_day), min_value=first_day, max_value=last_day, key="period_range")
    if isinstance(picked, (list, tuple)) and len(picked) == 2:
        day_from, day_to = picked
    else:
        day_from, day_to = first_day, last_day
    in_range = all_events[(all_events["start"].dt.date >= day_from) & (all_events["start"].dt.date <= day_to)].copy()
    in_range["minutes"] = in_range["points"] * minutes
    in_range["recorded"] = in_range["actual_type"].notna()

    if in_range.empty:
        st.info("이 기간에는 탐지된 이상 구간이 없습니다.")
    else:
        busiest = in_range["service"].value_counts()
        matched = int(in_range["recorded"].sum())
        html(ui.key_values("기간 요약", [("탐지된 이상 구간", f"{len(in_range):,}"), ("기준을 넘은 시간", f"{int(in_range['minutes'].sum()):,}분"),
                                        ("장애 기록과 겹친 구간", f"{matched:,} ({matched / len(in_range):.0%})"),
                                        ("경보가 가장 많은 서비스", f"{busiest.index[0]} ({busiest.iloc[0]})")],
                           f"{day_from} ~ {day_to}, 기준: {criteria_text}. 과거 데이터의 평가 기간(뒤 30%)을 대상으로 계산했습니다."))
        html(ui.gap())

        daily = in_range.assign(day=in_range["start"].dt.date).groupby(["day", "recorded"]).size().unstack(fill_value=0)
        daily_chart = go.Figure()
        for flag, name, color in [(True, "장애 기록과 겹친 구간", ui.BLUE), (False, "장애 기록이 없는 구간", "#B4BEC9")]:
            if flag in daily.columns:
                daily_chart.add_trace(go.Bar(x=list(daily.index), y=daily[flag], name=name, marker_color=color))
        style_chart(daily_chart, "날짜별 이상 구간 수", 300)
        daily_chart.update_layout(barmode="stack", legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0.3, font=dict(color=ui.MUTED)))
        st.plotly_chart(daily_chart, key="period_chart")

        left, right = st.columns([5, 3])
        with left:
            per_service = in_range.groupby("service").agg(구간=("service", "size"), 시간=("minutes", "sum"), 평균=("minutes", "mean"),
                                                          겹침=("recorded", "sum"), 최고=("peak_value", "max")).reset_index()
            per_service = per_service.sort_values("구간", ascending=False)
            view = pd.DataFrame({"서비스": per_service["service"], "이상 구간": per_service["구간"].map("{:,}".format),
                                 "기준 초과 시간": per_service["시간"].map(lambda v: f"{int(v):,}분"),
                                 "평균 지속": per_service["평균"].map(lambda v: f"{v:.1f}분"),
                                 "장애 기록과 겹침": per_service["겹침"].map(lambda v: f"{int(v):,}"),
                                 "최고 값": per_service["최고"].map(ui.pct)})
            html(ui.data_table("서비스별", view, numeric=("이상 구간", "기준 초과 시간", "평균 지속", "장애 기록과 겹침", "최고 값")))
        with right:
            cause = in_range["actual_type"].fillna("기록 없음").value_counts()
            html(ui.data_table("장애 기록 기준 유형", pd.DataFrame({"유형": cause.index, "구간 수": cause.map("{:,}".format).values}), numeric=("구간 수",)))
            try:
                ai_categories = pd.Series([v.get("category", "unknown") for v in store().get_state("report").values()], dtype=object).value_counts()
            except Exception:
                ai_categories = pd.Series(dtype=int)
            html(ui.gap() + ui.data_table("AI 레포트 기준 원인 분류", pd.DataFrame({"분류": ai_categories.index, "레포트 수": ai_categories.values}),
                                          "저장된 레포트 이력에서 집계했습니다.", numeric=("레포트 수",), empty="아직 저장된 레포트가 없습니다."))
        export = in_range.drop(columns=["recorded"]).rename(columns={"minutes": "duration_minutes"})
        st.download_button("이상 구간 목록 CSV로 저장", export.to_csv(index=False), file_name="anomaly_events.csv", mime="text/csv", key="period_download")


# ----------------------------------------------------------------------------
# 6) 탐지 기준 평가 (과거 데이터의 뒤 30%)
# ----------------------------------------------------------------------------
with tab_eval:
    train, test, cut_time = prepared(minutes, metrics)
    evaluated = det.detect(test, center, spread, k, list(metrics))
    score = det.evaluate(test["is_anomaly"] == 1, evaluated["pred"])
    html(ui.score_summary(score, f"앞 70%({cut_time:%Y-%m-%d %H:%M}까지)로 기준을 정하고, 그 뒤 30%({len(test):,}개 시점)로 평가했습니다. "
                                 "왼쪽 설정을 바꾸면 바로 다시 계산합니다. 서비스별 기준은 여기에 반영하지 않습니다."))
    html(ui.gap())

    left, right = st.columns([2, 5])
    comparison = k_table(minutes, metrics)
    best = comparison.loc[comparison["F1"].idxmax()]
    with left:
        html(ui.confusion_table(score))
    with right:
        html(ui.k_table(comparison, k, f"F1이 가장 높은 기준은 {best['방식']}, K={best['K']:g}입니다 "
                                       f"(F1 {best['F1']:.3f}, 오탐 {best['오탐 수']:,}건)."))

    f1_chart = go.Figure()
    for (name, group), color in zip(comparison.groupby("방식", sort=False), [ui.BLUE, ui.ORANGE]):
        f1_chart.add_trace(go.Scatter(x=group["K"], y=group["F1"], mode="lines+markers", name=name,
                                      line=dict(color=color, width=2), marker=dict(size=8)))
    style_chart(f1_chart, "K값에 따른 F1", 270)
    f1_chart.update_layout(xaxis_title="계수 K", legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0.3, font=dict(color=ui.MUTED)))
    st.plotly_chart(f1_chart, key="f1_chart")

    services = sorted(test["service"].unique())
    service = pick_service(services, services[0], "eval_service")
    days = sorted(test.loc[(test["service"] == service) & (test["is_anomaly"] == 1), "time"].dt.date.unique())
    if not days:
        days = sorted(test["time"].dt.date.unique())
    day = st.selectbox("실제 장애가 있었던 날", days, key="eval_day")
    one_day = evaluated[(evaluated["service"] == service) & (evaluated["time"].dt.date == day)]
    st.plotly_chart(make_chart(one_day, list(metrics), minutes, f"{service}, {day}"), key="eval_chart")
    html(ui.legend())


# ----------------------------------------------------------------------------
# 컬럼 매핑: 들어오는 데이터의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 정함
# ----------------------------------------------------------------------------
def check_mapping(raw, chosen):
    """고른 컬럼이 역할에 맞게 읽히는지 점검한 표."""
    rows = []
    scale = 100.0 if chosen["unit"] == "percent" else 1.0
    for role, title in MAPPING_ROLES + [("label", "정답 라벨")]:
        column = chosen.get(role)
        if not column:
            rows.append({"역할": title, "고른 컬럼": "(없음)", "예시 값": "–", "점검": ui.status("na", "쓰지 않음")})
            continue
        values = raw[column]
        example = ", ".join(str(v)[:19] for v in values.dropna().head(2)) or "–"
        if role == "time":
            parsed = pd.to_datetime(values, errors="coerce")
            ok = parsed.notna().mean()
            verdict = ui.status("ok", f"시각으로 읽음 ({ok:.0%})") if ok >= 0.99 else ui.status("alarm", f"시각으로 읽히지 않는 값 {1 - ok:.0%}")
        elif role == "service":
            count = values.astype(str).nunique()
            verdict = ui.status("ok", f"서비스 {count}개") if count <= 200 else ui.status("alarm", f"값이 {count}종류라 서비스 이름이 아닐 수 있음")
        elif role == "label":
            numbers = pd.to_numeric(values, errors="coerce")
            ok = numbers.dropna().isin([0, 1]).all() and numbers.notna().all()
            verdict = ui.status("ok", f"0/1로 읽음 (1이 {int((numbers > 0).sum())}행)") if ok else ui.status("alarm", "0과 1이 아닌 값이 있음")
        else:
            numbers = pd.to_numeric(values, errors="coerce") / scale
            ok = numbers.notna().mean()
            if ok < 0.99:
                verdict = ui.status("alarm", f"숫자로 읽히지 않는 값 {1 - ok:.0%}")
            elif numbers.max() > 1.5:
                verdict = ui.status("alarm", f"값이 최대 {numbers.max():,.1f}. 단위를 퍼센트로 바꿔 보세요")
            else:
                verdict = ui.status("ok", f"{numbers.min():.1%} ~ {numbers.max():.1%}")
        rows.append({"역할": title, "고른 컬럼": column, "예시 값": example, "점검": verdict})
    return pd.DataFrame(rows)


with tab_mapping:
    html(ui.note("저장소에 들어오는 원본 데이터의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 정합니다. "
                 "저장하면 실시간 모니터링, 경보 관리, AI 원인 설명에 바로 적용됩니다."))
    try:
        raw_sample = store().fetch_metrics(limit=300)
    except Exception as error:
        raw_sample = pd.DataFrame()
        st.error(f"원본 데이터를 읽지 못했습니다: {error}")
    if raw_sample.empty:
        st.info("아직 들어온 데이터가 없습니다. producer.py가 데이터를 넣기 시작하면 원본 컬럼이 여기에 나타납니다.")
    else:
        raw_columns = list(raw_sample.columns)
        preview = raw_sample.tail(5).astype(str)
        html(ui.data_table(f"원본 데이터 (컬럼 {len(raw_columns)}개)", preview, "가장 최근에 들어온 5행을 받은 그대로 보여줍니다."))
        html(ui.gap())

        def pick(column, title, role, optional=False):
            options = (["(없음)"] if optional else []) + raw_columns
            current = mapping.get(role) or "(없음)"
            index = options.index(current) if current in options else 0
            value = column.selectbox(title, options, index=index, key=f"mapping_{role}")
            return None if value == "(없음)" else value

        row1 = st.columns(4)
        chosen = {role: pick(row1[i], title, role) for i, (role, title) in enumerate(MAPPING_ROLES)}
        row2 = st.columns(4)
        chosen["label"] = pick(row2[0], "정답 라벨 (없으면 비움)", "label", optional=True)
        units = ["ratio", "percent"]
        chosen["unit"] = row2[1].selectbox("지표 값의 단위", units, index=units.index(mapping.get("unit", "ratio")), key="mapping_unit",
                                           format_func={"ratio": "비율 (0 ~ 1)", "percent": "퍼센트 (0 ~ 100)"}.get)

        used = [chosen[role] for role, _ in MAPPING_ROLES]
        duplicated = sorted({c for c in used if used.count(c) > 1})
        if duplicated:
            st.warning("같은 컬럼을 두 역할에 골랐습니다: " + ", ".join(duplicated))
        checked = check_mapping(raw_sample, chosen)
        problems = sum('ao-st alarm' in str(v) for v in checked["점검"])
        html(ui.data_table("매핑 점검", checked, f"최근 {len(raw_sample)}행으로 각 컬럼이 역할에 맞게 읽히는지 확인했습니다.", wrap=("점검",)))
        html(ui.gap())
        try:
            mapped = apply_mapping(raw_sample, chosen, ALL_METRICS).tail(5)
            shown = pd.DataFrame({"시각": mapped["time"].astype(str), "서비스": mapped["service"],
                                  "CPU 사용률": mapped["cpu_usage"].map(ui.pct), "메모리 사용률": mapped["memory_usage"].map(ui.pct)})
            if "is_anomaly" in mapped.columns:
                shown["정답 라벨"] = mapped["is_anomaly"]
            html(ui.data_table("매핑 결과 미리보기", shown, "이 형식으로 바뀐 뒤 집계와 탐지에 쓰입니다.",
                               numeric=("CPU 사용률", "메모리 사용률", "정답 라벨")))
        except Exception as error:
            st.error(f"이 매핑으로는 데이터를 읽을 수 없습니다: {error}")

        changed = any(chosen.get(key) != mapping.get(key) for key in DEFAULT_MAPPING)
        save_col, reset_col, _ = st.columns([1, 1, 4])
        if save_col.button("매핑 저장", type="primary", key="mapping_save", disabled=bool(duplicated)):
            try:
                store().put_state("config", "mapping", chosen)
                load_mapping.clear()
                st.success("컬럼 매핑을 저장했습니다." + (f" 점검에서 확인이 필요한 항목이 {problems}개 있습니다." if problems else ""))
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")
        if reset_col.button("기본값으로 되돌리기", key="mapping_reset"):
            try:
                store().put_state("config", "mapping", DEFAULT_MAPPING)
                load_mapping.clear()
                st.rerun()
            except Exception as error:
                st.error(f"되돌리지 못했습니다: {error}")
        if changed:
            st.caption("바꾼 내용이 아직 저장되지 않았습니다.")


# ----------------------------------------------------------------------------
# 7) 데이터 업로드: 내 CSV에 같은 탐지 방식 적용
# ----------------------------------------------------------------------------
def parse_time(series):
    """문자열 시각 또는 숫자(초·밀리초) 시각을 datetime으로."""
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_datetime(series, unit="ms" if series.dropna().abs().median() > 1e11 else "s", errors="coerce")
    return pd.to_datetime(series, errors="coerce")


with tab_upload:
    html(ui.note("시각과 지표 값이 들어 있는 CSV를 올리면, 컬럼을 맞춘 뒤 같은 방식으로 탐지합니다. "
                 "시간순으로 앞 70%로 평소 범위를 정하고 뒤 30%에 적용합니다. 탐지 방식, K, 집계 단위는 왼쪽 설정을 따릅니다."))
    uploaded = st.file_uploader("CSV 파일", type=["csv"], key="upload_file")
    st.download_button("예시 CSV 내려받기", sample_csv(), file_name="sample_metrics.csv", mime="text/csv", key="sample_download")
    if uploaded is not None:
        try:
            raw = pd.read_csv(uploaded)
        except Exception as error:
            raw = None
            st.error(f"파일을 읽지 못했습니다. 쉼표로 구분된 CSV인지 확인해 주세요: {error}")
        if raw is not None and len(raw.columns) >= 2:
            columns = list(raw.columns)
            guess = lambda words, fallback: next((c for c in columns if any(w in str(c).lower() for w in words)), fallback)
            none_service, none_label = "(없음, 전체를 한 서비스로)", "(없음)"
            c1, c2 = st.columns(2)
            time_col = c1.selectbox("시각 컬럼", columns, index=columns.index(guess(["time", "date", "시각", "ts"], columns[0])), key="up_time")
            service_options = [none_service] + columns
            service_col = c2.selectbox("서비스 컬럼", service_options, index=service_options.index(guess(["service", "host", "name", "서비스"], none_service)), key="up_service")
            label_options = [none_label] + columns
            label_col = c1.selectbox("정답 라벨 컬럼 (0/1, 있으면)", label_options, index=label_options.index(guess(["label", "anomaly", "정답"], none_label)), key="up_label")
            numeric = [c for c in columns if pd.api.types.is_numeric_dtype(raw[c]) and c not in (time_col, service_col, label_col)]
            value_cols = c2.multiselect("지표 컬럼", numeric, default=numeric[:2], key="up_values")

            if not value_cols:
                st.warning("숫자로 된 지표 컬럼을 하나 이상 골라 주세요.")
            else:
                data = pd.DataFrame({"time": parse_time(raw[time_col]),
                                     "service": raw[service_col].astype(str) if service_col != none_service else "전체"})
                for column in value_cols:
                    data[column] = pd.to_numeric(raw[column], errors="coerce")
                if label_col != none_label:
                    data["is_anomaly"] = (pd.to_numeric(raw[label_col], errors="coerce").fillna(0) > 0).astype(int)
                dropped = int(data["time"].isna().sum())
                data = data.dropna(subset=["time"])
                if len(data) < 20:
                    st.error("시각으로 읽을 수 있는 행이 너무 적습니다. 시각 컬럼을 다시 골라 주세요.")
                else:
                    grouped = det.aggregate(data, minutes, value_cols)
                    up_train, up_test, up_cut = det.split_by_time(grouped)
                    up_center, up_spread = det.make_baseline(up_train, method, value_cols)
                    up_detected = det.detect(up_test, up_center, up_spread, k, value_cols)
                    up_events = det.to_events(up_detected, value_cols, gap_minutes)
                    up_events = up_events[up_events["points"] >= min_points]
                    html(ui.key_values("탐지 결과", [("읽은 행", f"{len(data):,}"), ("서비스", grouped["service"].nunique()),
                                                    ("적용 구간의 시점", f"{len(up_test):,}"), ("탐지된 이상 구간", f"{len(up_events):,}")],
                                       f"{up_cut:%Y-%m-%d %H:%M}까지로 평소 범위를 정하고 그 뒤에 적용했습니다. 기준: {criteria_text}."
                                       + (f" 시각을 읽지 못한 {dropped:,}행은 뺐습니다." if dropped else "")))
                    if "is_anomaly" in up_detected.columns:
                        html(ui.gap() + ui.score_summary(det.evaluate(up_detected["is_anomaly"] == 1, up_detected["pred"]),
                                                         "올린 파일의 정답 라벨과 비교한 성능입니다."))
                    up_services = sorted(up_detected["service"].unique())
                    up_service = pick_service(up_services, up_services[0], "up_pick") if len(up_services) > 1 else up_services[0]
                    st.plotly_chart(make_chart(up_detected[up_detected["service"] == up_service], value_cols, minutes, str(up_service), percent=False),
                                    key="upload_chart")
                    html(ui.legend())
                    events_view = pd.DataFrame({"서비스": up_events["service"], "시작": up_events["start"].dt.strftime("%Y-%m-%d %H:%M"),
                                                "끝": up_events["end"].dt.strftime("%H:%M"), "시점 수": up_events["points"],
                                                "지표": up_events["peak_metric"], "최댓값": up_events["peak_value"].map("{:,.4g}".format),
                                                "상한": up_events["peak_upper"].map("{:,.4g}".format)}).head(100)
                    html(ui.data_table(f"탐지된 이상 구간 ({len(up_events):,})", events_view, "최근 순으로 100건까지 보여줍니다.",
                                       numeric=("시점 수", "최댓값", "상한"), empty="탐지된 이상 구간이 없습니다."))
                    result_csv = up_detected[["service", "time"] + value_cols + [f"upper_{c}" for c in value_cols] + ["pred"]].to_csv(index=False)
                    st.download_button("탐지 결과 CSV로 저장", result_csv, file_name="detection_result.csv", mime="text/csv", key="upload_download")
        elif raw is not None:
            st.error("컬럼이 두 개 이상 있어야 합니다 (시각과 지표 값).")


# ----------------------------------------------------------------------------
# 8) 설정: 서비스별 기준, 알림, 실행 안내
# ----------------------------------------------------------------------------
with tab_settings:
    left, right = st.columns(2)
    with left:
        settings_now = service_settings()
        known = sorted(set(center.index) | set(settings_now))
        view = pd.DataFrame([{"서비스": s, "K": f"{settings_now[s]['k']:g}" if settings_now.get(s, {}).get("k") else f"기본값 ({k:g})",
                              "알림": ui.status("na", "끔") if settings_now.get(s, {}).get("muted") else ui.status("ok", "켬")} for s in known])
        html(ui.data_table("서비스별 기준", view, "서비스마다 K를 따로 정하거나 알림을 끌 수 있습니다. 실시간 탐지와 경보에 반영됩니다.", numeric=("K",)))
        target = st.selectbox("바꿀 서비스", known, key="setting_service")
        saved_setting = settings_now.get(target, {})
        use_default = st.checkbox("사이드바의 K를 그대로 사용", value=not saved_setting.get("k"), key=f"sd_{target}")
        own_k = st.number_input("이 서비스의 K", min_value=1.0, max_value=8.0, value=float(saved_setting.get("k") or k), step=0.5,
                                disabled=use_default, key=f"sk_{target}")
        muted_now = st.checkbox("이 서비스의 알림 끄기", value=bool(saved_setting.get("muted")), key=f"sm_{target}",
                                help="점검 중인 서비스처럼 경보를 받고 싶지 않을 때 씁니다")
        if st.button("서비스 기준 저장", type="primary", key="setting_save"):
            try:
                store().put_state("service_setting", target, {"k": None if use_default else float(own_k), "muted": bool(muted_now)})
                service_settings.clear()
                st.success(f"{target}의 기준을 저장했습니다.")
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")
    with right:
        channels = pd.DataFrame([
            {"채널": "Slack 웹훅", "상태": ui.status("ok", "설정됨") if WEBHOOK_URL else ui.status("na", "설정 안 됨"), "설정 이름": "SLACK_WEBHOOK_URL"},
            {"채널": "이메일", "상태": ui.status("ok", "설정됨") if EMAIL_CONFIG else ui.status("na", "설정 안 됨"),
             "설정 이름": "SMTP_HOST, SMTP_USER, SMTP_PASSWORD, ALERT_EMAIL_TO"}])
        html(ui.data_table("알림 채널", channels, "주소와 비밀번호는 Secrets에 넣습니다. 새 경보가 생기면 설정된 채널로 한 번씩 보냅니다.", wrap=("설정 이름",)))
        st.checkbox("새 경보를 알림 채널로 보내기", value=True, key="notify_on")
        if st.button("시험 알림 보내기", key="notify_test", disabled=not (WEBHOOK_URL or EMAIL_CONFIG)):
            for result in notify.send_alert("[시험] 서비스 모니터링에서 보낸 시험 알림입니다.", WEBHOOK_URL, EMAIL_CONFIG, subject="[시험] 서비스 모니터링 알림"):
                (st.success if result["성공"] else st.error)(f"{result['채널']}: {result['결과']}")
        try:
            sent = store().get_state("notified")
        except Exception:
            sent = {}
        sent_rows = []
        for value in list(sent.values())[::-1][:8]:
            outcome = ", ".join(f"{r['채널']} {r['결과']}" for r in value.get("results", [])) or "–"
            sent_rows.append({"이상 시작": str(value.get("start", ""))[5:16], "서비스": value.get("service", ""), "결과": outcome})
        html(ui.gap() + ui.data_table(f"보낸 알림 ({len(sent)})", pd.DataFrame(sent_rows), wrap=("결과",), empty="아직 보낸 알림이 없습니다."))

    html(ui.gap())
    try:
        metric_rows, log_rows = store().count()
        st.write(f"저장소는 **{store().name}**이고, 지금까지 메트릭 {metric_rows:,}행과 로그 {log_rows:,}행을 받았습니다.")
    except Exception as error:
        st.error(f"저장소 상태를 읽지 못했습니다: {error}")
    with st.expander("실행 안내"):
        st.markdown("""
1. `producer.py`가 과거 데이터를 실제 시간차를 두고 저장소에 넣습니다.
2. 이 웹앱은 저장소를 주기적으로 조회해서, 새로 들어온 데이터에 탐지 기준을 적용합니다.
3. 탐지된 경보는 '경보 관리'에서 처리 상태를 남기고, 'AI 원인 설명'에서 로그와 함께 분석합니다.

```
python producer.py --reset                 # 2021-08-29 18:30부터 60배속
python producer.py --reset --speed 20      # 더 천천히
```

Supabase를 쓰는 경우 producer를 실행하는 컴퓨터에도 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`가 필요합니다. 자세한 내용은 README를 보세요.
""")
