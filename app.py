"""서버 이상 탐지 + 생성형 AI 원인 설명 웹앱 (Streamlit).

실행:  streamlit run app.py
데이터: 별도 프로세스 producer.py가 저장소(SQLite 또는 Supabase)에 흘려보내는 스트림을 주기적으로 조회합니다.

화면은 왼쪽 메뉴의 여섯 쪽입니다: 대시보드(전체), 서비스(하나를 깊게), 경보, 로그, 리포트, 설정.
경보 하나를 고르면 그래프, 처리, 원인 분석, 관련 로그를 한 화면에서 봅니다.
"""
import os
import time
import zlib

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import detection as det
import explain as ex
import notify
import report_docx
import ui
from storage import get_store

st.set_page_config(page_title="서비스 모니터링", page_icon="📈", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

METRIC_LABELS = ex.METRIC_LABELS
ALL_METRICS = ["cpu_usage", "memory_usage"]
FONT = "'Open Sans', 'Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif"
INCIDENT_STATES = ["열림", "확인함", "해결됨"]
STATE_KIND = {"열림": "alarm", "확인함": "na", "해결됨": "ok"}
MAPPING_ROLES = [("time", "시각"), ("service", "서비스"), ("cpu_usage", "CPU 사용률"), ("memory_usage", "메모리 사용률")]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DEFAULTS = {
    "detection": {"method": "std", "k": 3.0, "metrics": ALL_METRICS, "minutes": 1, "min_points": 2},
    "display": {"refresh": 2, "window": 180},
    "ai": {"model": "gpt-6.2-sol", "exclude_injection": False, "pad_minutes": 10, "repeats": 1},
    "mapping": {"time": "time", "service": "service", "cpu_usage": "cpu_usage", "memory_usage": "memory_usage",
                "label": "is_anomaly", "unit": "ratio"},
}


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


@st.cache_data(ttl=5, show_spinner=False)
def load_config():
    """저장된 설정 (없는 항목은 기본값). 설정 쪽에서 바꿉니다."""
    try:
        saved = store().get_state("config")
    except Exception:
        saved = {}
    return {name: {**default, **saved.get(name, {})} for name, default in DEFAULTS.items()}


def save_config(name, value):
    store().put_state("config", name, value)
    load_config.clear()


@st.cache_data(ttl=5, show_spinner=False)
def service_settings():
    """서비스별 기준: {서비스: {"k": 숫자 또는 None, "method": "std"/"mad" 또는 None, "muted": bool}}"""
    try:
        return store().get_state("service_setting")
    except Exception:
        return {}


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


@st.cache_data(show_spinner=False)
def sample_csv():
    """업로드 기능을 시험해 볼 예시 파일 (서비스 3개, 3일)."""
    df = history()
    part = df[(df["time"] >= "2021-08-27") & (df["time"] < "2021-08-30")
              & df["service"].isin(["dbservice1", "redisservice1", "webservice2"])]
    part = part.rename(columns={"time": "timestamp", "cpu_usage": "cpu", "memory_usage": "mem", "is_anomaly": "label"})
    return part[["timestamp", "service", "cpu", "mem", "label"]].to_csv(index=False)


# 현재 설정 (설정 쪽에서 저장한 값)
config = load_config()
method = config["detection"]["method"]
k = float(config["detection"]["k"])
metrics = tuple(m for m in config["detection"]["metrics"] if m in ALL_METRICS) or tuple(ALL_METRICS)
minutes = int(config["detection"]["minutes"])
min_points = int(config["detection"]["min_points"])
refresh = int(config["display"]["refresh"])
window = int(config["display"]["window"])
mapping = config["mapping"]
claude_key = secret("ANTHROPIC_API_KEY")  # 있으면 OpenAI 대신 Claude로 원인 분석
model = (secret("ANTHROPIC_MODEL") or "claude-sonnet-5-5") if claude_key else (secret("OPENAI_MODEL") or config["ai"]["model"])
exclude_injection = bool(config["ai"]["exclude_injection"])
pad_minutes = int(config["ai"]["pad_minutes"])
repeats = int(config["ai"]["repeats"])
api_key = claude_key or secret("OPENAI_API_KEY") or st.session_state.get("typed_api_key")
call_llm = ex.call_anthropic if claude_key else ex.call_openai

def combined_baseline(minutes_, default_method, metrics_, method_by_service):
    """기본 방식의 기준에, 방식을 따로 정한 서비스만 그 방식의 기준으로 바꿔 넣음."""
    base_center, base_spread = baseline(minutes_, default_method, metrics_)
    overrides = {s: baseline(minutes_, m, metrics_) for s, m in method_by_service.items()
                 if m in det.METHOD_NAMES and m != default_method}
    return det.mix_baseline(base_center, base_spread, overrides) if overrides else (base_center, base_spread)


center, spread = combined_baseline(minutes, method, metrics,
                                   {s: v["method"] for s, v in service_settings().items() if v.get("method")})
gap_minutes = 2 * minutes
criteria_text = f"{det.METHOD_NAMES[method]}, K={k:g}, 집계 {minutes}분"

# 알림 채널 (주소와 비밀번호는 Secrets나 환경변수에서만 읽음)
WEBHOOK_URL = secret("SLACK_WEBHOOK_URL")
EMAIL_CONFIG = None
if secret("SMTP_HOST") and secret("SMTP_USER") and secret("SMTP_PASSWORD") and secret("ALERT_EMAIL_TO"):
    EMAIL_CONFIG = {"host": secret("SMTP_HOST"), "port": secret("SMTP_PORT", 465), "user": secret("SMTP_USER"),
                    "password": secret("SMTP_PASSWORD"), "to": secret("ALERT_EMAIL_TO")}
APP_URL = secret("APP_URL", "")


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


def read_stream(limit=8000):
    """저장소에서 최근 스트림을 읽어 컬럼 매핑과 집계를 적용."""
    raw = store().fetch_metrics(limit=limit)
    if raw.empty:
        return pd.DataFrame()
    df = apply_mapping(raw, mapping, metrics).dropna(subset=["time"])
    return det.aggregate(df, minutes, list(metrics))


def detect_stream(limit=8000):
    """스트림을 읽어 탐지까지 적용. (탐지 결과, 경보로 볼 이상 구간) 반환. 서비스별 K와 알림 끔을 반영."""
    stream = read_stream(limit)
    if stream.empty:
        return stream, pd.DataFrame()
    settings = service_settings()
    k_by_service = {s: v["k"] for s, v in settings.items() if v.get("k")}
    muted = [s for s, v in settings.items() if v.get("muted")]
    detected = det.detect(stream, center, spread, k, list(metrics), k_by_service)
    detected.loc[detected["service"].isin(muted), "pred"] = False
    events = det.to_events(detected, list(metrics), gap_minutes)
    return detected, events[events["points"] >= min_points].reset_index(drop=True)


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


def problem_id(event):
    """경보 번호 (서비스와 시작 시각에서 만든 고정 번호)."""
    return f"P-{zlib.crc32(event_id(event).encode()) % 100000:05d}"


def problem_title(event):
    return f"{event['service']} {ui.METRIC_LABELS.get(event['peak_metric'], event['peak_metric'])} 사용률 급증"


def severity(event):
    """평소 범위에서 얼마나 벗어났는지로 나눈 심각도."""
    return "심각" if event["peak_z"] >= 5 else "주의"


def pick_service(services, default, key):
    """서비스 선택. 알약 모양 버튼을 쓸 수 있으면 쓰고, 없으면 선택 상자."""
    if st.session_state.get(key) not in services:
        st.session_state[key] = default
    if hasattr(st, "pills"):
        chosen = st.pills("서비스", services, selection_mode="single", key=key, label_visibility="collapsed")
    else:
        chosen = st.selectbox("서비스", services, key=key, label_visibility="collapsed")
    return chosen or default


def incident_states():
    try:
        return store().get_state("incident")
    except Exception:
        return {}


def notify_new_events(events, latest):
    """새 경보를 화면 알림과 외부 채널로 한 번씩만 보냄."""
    # 화면을 처음 열었을 때 이미 있던 경보는 '새 경보'가 아니므로 화면 알림을 띄우지 않음
    first_look = "seen_events" not in st.session_state
    seen = st.session_state.setdefault("seen_events", set())
    fresh = [e for _, e in events.sort_values("start").iterrows() if event_id(e) not in seen] if len(events) else []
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
        if not first_look:
            label = f"{event['service']}에서 이상을 탐지했습니다 ({event['start']:%H:%M})"
            st.toast(label, icon="🚨")
            # 알림을 누르면 그 경보로 갈 수 있도록 알림 글과 경보를 짝지어 둠 (make_toasts_clickable에서 사용)
            targets = st.session_state.setdefault("toast_targets", {})
            targets[label] = key
            for old in list(targets)[:-8]:
                targets.pop(old, None)
            # 대시보드 위쪽에 가장 최근 경보로 바로 가는 버튼을 띄울 수 있게 기억해 둠
            st.session_state["new_alarm"] = {"id": key, "service": event["service"], "start": f"{event['start']:%H:%M}",
                                             "metric": ui.METRIC_LABELS.get(event["peak_metric"], event["peak_metric"])}
        # 화면을 처음 열었을 때 지난 경보가 한꺼번에 나가지 않도록, 최근 15분 안에 시작한 것만 외부로 전송
        recent = latest - event["start"] <= pd.Timedelta(minutes=15)
        if channels_on and recent and key not in notified:
            text = notify.alert_text(event, criteria_text, ui.METRIC_LABELS.get(event["peak_metric"], event["peak_metric"]), APP_URL)
            results = notify.send_alert(text, WEBHOOK_URL, EMAIL_CONFIG)
            try:
                store().put_state("notified", key, {"service": event["service"], "start": str(event["start"]), "results": results})
            except Exception:
                pass


def is_receiving(latest):
    """새 데이터가 들어오고 있는지. 최신 데이터 시각이 한동안 그대로면 수집기가 멈춘 것으로 봄.

    True: 들어오는 중, False: 멈춤, None: 화면을 막 열어 아직 판단할 수 없음."""
    now = time.time()
    watch = st.session_state.get("receive_watch")
    if watch is None:
        st.session_state["receive_watch"] = {"latest": latest, "changed": None, "opened": now}
        return None
    if latest != watch["latest"]:
        watch.update(latest=latest, changed=now)
        return True
    quiet_for = now - (watch["changed"] or watch["opened"])
    limit = max(15, 6 * refresh)
    if quiet_for < limit:
        return True if watch["changed"] else None
    return False


def make_toasts_clickable():
    """화면 알림을 누르면 그 경보의 화면으로 이동하게 함.

    Streamlit의 알림은 누를 수 없게 만들어져 있어, 작은 스크립트로 알림에 클릭 동작을 붙입니다.
    스크립트가 막힌 환경에서는 아무 일도 일어나지 않고, 대시보드 위쪽의 '이 경보 보기' 버튼은 그대로 쓸 수 있습니다."""
    targets = st.session_state.get("toast_targets")
    if not targets:
        return
    try:
        import streamlit.components.v1 as components
    except Exception:
        return
    components.html("""<script>
const targets = %s;
const page = window.parent;
function wire() {
  page.document.querySelectorAll('[data-testid="stToast"]').forEach((toast) => {
    if (toast.dataset.alarmWired) return;
    const text = toast.innerText || "";
    for (const [label, alarm] of Object.entries(targets)) {
      if (!text.includes(label)) continue;
      toast.dataset.alarmWired = "1";
      toast.style.cursor = "pointer";
      toast.title = "눌러서 이 경보 보기";
      toast.addEventListener("click", (event) => {
        if (event.target.closest("button")) return;  // 닫기(X) 버튼은 그대로 닫기만
        const base = page.location.pathname.replace(/\\/(dashboard|service|alarms|logs|reports|settings)?\\/?$/, "");
        page.location.href = base + "/alarms?alarm=" + encodeURIComponent(alarm);
      });
    }
  });
}
wire();
setInterval(wire, 400);
</script>""" % json.dumps(targets, ensure_ascii=False), height=0)


def new_alarm_banner():
    """방금 탐지된 경보를 알리고, 누르면 그 경보의 처리·원인 분석 화면으로 바로 이동."""
    alarm = st.session_state.get("new_alarm")
    if not alarm:
        return
    text_col, go_col, close_col = st.columns([6, 2, 1])
    text_col.warning(f"새 경보: {alarm['service']}의 {alarm['metric']} 사용률이 평소 범위를 넘었습니다 ({alarm['start']} 탐지)", icon="🚨")
    if go_col.button("이 경보 보기", key="new_alarm_go", type="primary", use_container_width=True):
        st.session_state["goto_alarm"] = alarm["id"]
        st.session_state.pop("new_alarm", None)
        st.rerun()  # 화면 전체를 다시 그려 page_dashboard에서 경보 화면으로 넘어감
    if close_col.button("닫기", key="new_alarm_close", use_container_width=True):
        st.session_state.pop("new_alarm", None)
        st.rerun()


# ----------------------------------------------------------------------------
# 대시보드: 지금 상태를 한눈에
# ----------------------------------------------------------------------------
@st.fragment(run_every=f"{refresh}s")
def dashboard_live():
    try:
        detected, events = detect_stream()
    except Exception as error:
        st.error(f"데이터를 읽지 못했습니다: {error}")
        return
    if detected.empty:
        html(ui.topbar(None, store().name, window))
        st.info("아직 들어온 데이터가 없습니다. 다른 터미널에서 `python run_all.py --reset`을 실행하면 이 화면이 채워집니다.")
        return

    latest = detected["time"].max()
    notify_new_events(events, latest)
    states = incident_states()
    open_count = sum(states.get(event_id(e), {}).get("status", "열림") == "열림" for _, e in events.iterrows())
    muted = [s for s, v in service_settings().items() if v.get("muted")]
    html(ui.topbar(latest, store().name, window, is_receiving(latest)))
    new_alarm_banner()
    make_toasts_clickable()
    html(ui.summary(detected, events, criteria_text, open_count))

    # 서비스별 시간표: 어느 서비스가 언제 평소 범위를 넘었는지
    recent = detected[detected["time"] >= latest - pd.Timedelta(minutes=window)]
    trend_col, history_col = st.columns([5, 3])
    with trend_col:
        html(ui.alarm_timeline(recent, latest, window, minutes))
    with history_col:
        html(ui.alarm_history(events, latest, gap_minutes, limit=4))

    html(ui.service_table(detected, list(metrics), None, muted=muted))

    # 모든 서비스를 한꺼번에: 지표 하나를 골라 작은 그래프로
    order = [m for m in ["memory_usage", "cpu_usage"] if m in metrics]
    shown_metric = order[0]
    if len(order) > 1:
        shown_metric = st.radio("한꺼번에 볼 지표", order, format_func=lambda m: METRIC_LABELS[m], horizontal=True, key="dash_metric")
    html(ui.metric_grid(detected, shown_metric, window))


def page_dashboard():
    target_alarm = st.session_state.pop("goto_alarm", None)
    if target_alarm and "경보" in PAGE_OBJECTS and hasattr(st, "switch_page"):
        st.session_state["alarm_pick"] = target_alarm
        st.switch_page(PAGE_OBJECTS["경보"])
    dashboard_live()
    # 서비스 하나를 자세히 보려면 '서비스' 쪽으로 이동
    pick_col, go_col, _ = st.columns([3, 2, 4])
    target = pick_col.selectbox("자세히 볼 서비스", sorted(center.index), key="dash_target", label_visibility="collapsed")
    if go_col.button("이 서비스 자세히 보기", key="dash_go"):
        st.session_state["detail_service"] = target
        if "서비스" in PAGE_OBJECTS and hasattr(st, "switch_page"):
            st.switch_page(PAGE_OBJECTS["서비스"])
        else:
            st.info("왼쪽 메뉴에서 '서비스'를 눌러 주세요.")


# ----------------------------------------------------------------------------
# 서비스: 서비스 하나를 깊게
# ----------------------------------------------------------------------------
RANGES = {"1시간": 60, "3시간": 180, "6시간": 360, "12시간": 720}


@st.fragment(run_every=f"{refresh}s")
def service_live():
    service = st.session_state.get("detail_service")
    span = RANGES.get(st.session_state.get("detail_range", "3시간"), 180)
    try:
        detected, events = detect_stream()
    except Exception as error:
        st.error(f"데이터를 읽지 못했습니다: {error}")
        return
    mine = detected[detected["service"] == service] if not detected.empty else detected
    if mine.empty:
        html(ui.service_heading(service, ui.status("na", "데이터 없음")))
        st.info("이 서비스의 데이터가 아직 들어오지 않았습니다. producer.py가 데이터를 넣기 시작하면 채워집니다.")
        return

    latest = detected["time"].max()
    mine = mine.sort_values("time")
    last = mine.iloc[-1]
    setting = service_settings().get(service, {})
    alarm = bool(last["pred"]) and last["time"] == latest
    state = ui.status("na", "알림 끔") if setting.get("muted") else (ui.status("alarm", "경보 상태") if alarm else ui.status("ok", "정상"))
    own_k = setting.get("k") or k
    html(ui.service_heading(service, state, f"데이터 시각 {latest:%Y-%m-%d %H:%M} UTC. 이 서비스의 기준: {det.METHOD_NAMES[method]}, K={own_k:g}"
                                            + (" (이 서비스만 따로 정함)" if setting.get("k") else "") + "."))

    # 지금 값
    cards = st.columns(len(metrics))
    for column, m in zip(cards, metrics):
        with column:
            html(ui.gauge_card(f"{METRIC_LABELS[m]} 지금", last[m], last[f"upper_{m}"], center[m].get(service, float("nan")), bool(last[f"over_{m}"])))

    # 지표마다 큰 그래프 하나씩
    shown = mine[mine["time"] >= latest - pd.Timedelta(minutes=span)]
    left, right = st.columns([5, 3])
    with left:
        for m in metrics:
            st.plotly_chart(make_chart(shown, [m], minutes, METRIC_LABELS[m]), key=f"detail_chart_{m}")
        html(ui.legend())
    with right:
        states = incident_states()
        own_events = events[events["service"] == service] if len(events) else events
        alarm_rows = pd.DataFrame([{
            "시작": f"{e['start']:%m-%d %H:%M}", "지속": f"{int(e['points']) * minutes}분",
            "내용": f"{ui.METRIC_LABELS.get(e['peak_metric'], e['peak_metric'])} {ui.pct(e['peak_value'])}",
            "처리": ui.status(STATE_KIND[states.get(event_id(e), {}).get('status', '열림')], states.get(event_id(e), {}).get("status", "열림")),
        } for _, e in own_events.head(8).iterrows()])
        html(ui.data_table(f"이 서비스의 경보 ({len(own_events)})", alarm_rows, "처리와 원인 분석은 '경보' 메뉴에서 합니다.", html=("처리",),
                           empty="이 서비스에서 탐지된 경보가 없습니다."))
        try:
            logs = store().fetch_logs(latest - pd.Timedelta(minutes=span), latest + pd.Timedelta(minutes=1), limit=3000)
            logs = logs[logs["service"] == service].sort_values("time", ascending=False).head(8)
        except Exception:
            logs = pd.DataFrame(columns=["time", "level", "content"])
        log_rows = pd.DataFrame({"시각": pd.to_datetime(logs["time"]).dt.strftime("%H:%M:%S"), "수준": logs["level"], "내용": logs["content"]})
        html(ui.gap() + ui.data_table("이 서비스의 최근 로그", log_rows, wrap=("내용",), empty="이 구간에 이 서비스의 로그가 없습니다."))


def page_service():
    services = sorted(center.index)
    if st.session_state.get("detail_service") not in services:
        st.session_state["detail_service"] = services[0]
    pick_col, range_col = st.columns([3, 4])
    pick_col.selectbox("서비스", services, key="detail_service")
    range_col.radio("그래프 구간", list(RANGES), index=1, horizontal=True, key="detail_range")
    service_live()


# ----------------------------------------------------------------------------
# 경보: 목록에서 하나를 고르면 그래프, 처리, 원인 분석, 로그를 한 화면에서
# ----------------------------------------------------------------------------
def show_report(result, context, logs, event, record):
    """레포트와 검증 결과를 그리고, 이력에 저장할 내용(마크다운, Word 보고서용 자료)을 돌려줌."""
    if result["errors"]:
        st.error("AI 응답을 처리하지 못한 실행이 있습니다: " + " / ".join(result["errors"]))
    if not result["reports"]:
        return None
    report = result["reports"][0]
    citations = ex.verify_citations(report, logs)
    comparison = ex.compare_with_actual(report, event.get("actual_type"))
    consistency = None
    consistency_text = None
    if len(result["categories"]) > 1:
        consistency = {"consistent": result["consistent"], "categories": result["categories"]}
        consistency_text = ("일치" if result["consistent"] else "불일치") + f" (실행별 1순위 분류: {', '.join(result['categories'])})"
    html(ui.report(report) + ui.gap() + ui.checks(citations, comparison, consistency))
    markdown = ex.report_to_markdown(context, report, logs, citations, comparison, consistency_text, criteria_text)
    payload = report_docx.make_payload(event, context, report, logs, citations, comparison, consistency_text, criteria_text, model,
                                       problem_id(event), problem_title(event), severity(event), minutes, record)
    file_name = f"원인분석보고서_{event['service']}_{pd.Timestamp(event['start']):%Y%m%d_%H%M}.docx"
    try:
        st.download_button("Word 보고서로 저장", report_docx.build_report_docx(payload), file_name=file_name, mime=DOCX_MIME,
                           type="primary", key="report_download")
    except Exception as error:
        st.warning(f"Word 보고서를 만들지 못했습니다: {error}")
    return {"markdown": markdown, "payload": payload}


def save_report(event, result, content):
    """생성한 레포트를 이력에 저장 (다시 열거나 Word로 내려받을 수 있게)."""
    report = result["reports"][0]
    created = pd.Timestamp.now(tz="UTC")
    store().put_state("report", f"{event_id(event)}|{created:%Y%m%d%H%M%S}", {
        "created": created.isoformat(), "event": event_id(event), "service": event["service"], "start": str(event["start"]),
        "model": model, "category": ex.top_category(report), "insufficient": bool(report.get("insufficient_evidence")),
        "cause": (report.get("cause_candidates") or [{}])[0].get("cause", ""),
        "markdown": content["markdown"], "payload": content["payload"]})


def saved_report_download(saved, key):
    """이력에 저장된 레포트를 Word 보고서로 내려받는 버튼 (예전 형식이면 마크다운으로)."""
    name = f"원인분석보고서_{saved.get('service', 'service')}_{str(saved.get('start', ''))[:16].replace('-', '').replace(':', '').replace(' ', '_')}"
    if saved.get("payload"):
        try:
            st.download_button("Word 보고서로 저장", report_docx.build_report_docx(saved["payload"]), file_name=name + ".docx", mime=DOCX_MIME, key=key)
            return
        except Exception as error:
            st.warning(f"Word 보고서를 만들지 못했습니다: {error}")
    st.download_button("파일로 저장", saved.get("markdown", ""), file_name=name + ".md", mime="text/markdown", key=key + "_md")


def page_alarms():
    html(ui.page_title("경보", "목록에서 경보를 고르면 오른쪽에서 그래프 확인, 처리, 원인 분석을 한 번에 할 수 있습니다."))
    try:
        detected, events = detect_stream()
    except Exception as error:
        st.error(f"경보 목록을 읽지 못했습니다: {error}")
        return
    if events.empty:
        st.info("처리할 경보가 아직 없습니다. 데이터가 들어와 이상이 탐지되면 여기에 쌓입니다.")
        st.button("새로고침", key="alarm_refresh_empty")
        return

    states = incident_states()
    records = {}
    for _, e in events.iterrows():
        saved = states.get(event_id(e), {})
        records[event_id(e)] = {"event": e.to_dict(), "status": saved.get("status", "열림"),
                                "assignee": saved.get("assignee", ""), "note": saved.get("note", "")}

    list_col, detail_col = st.columns([2, 5])
    with list_col:
        counts = {state: sum(r["status"] == state for r in records.values()) for state in INCIDENT_STATES}
        shown_state = st.selectbox("상태", ["전체"] + INCIDENT_STATES, key="alarm_filter",
                                   format_func=lambda v: f"전체 ({len(records)})" if v == "전체" else f"{v} ({counts[v]})")
        ids = [i for i, r in records.items() if shown_state in ("전체", r["status"])]
        if not ids:
            st.info("이 상태의 경보가 없습니다.")
            return
        if st.session_state.get("alarm_pick") not in ids:
            st.session_state["alarm_pick"] = ids[0]

        def label(i):
            e = records[i]["event"]
            return f"{problem_id(e)}  {e['service']}  {e['start']:%H:%M}  ({records[i]['status']})"
        chosen_id = st.radio("경보 목록", ids, format_func=label, key="alarm_pick")
        st.button("새로고침", key="alarm_refresh")

    record = records[chosen_id]
    event = record["event"]
    with detail_col:
        context = ex.build_context(event, detected, list(metrics))
        latest = detected["time"].max()
        ongoing = latest - pd.Timestamp(event["end"]) <= pd.Timedelta(minutes=gap_minutes)
        timeline = [("탐지", f"{pd.Timestamp(event['start']):%Y-%m-%d %H:%M}"),
                    ("정상 복귀", "아직 기준을 넘고 있습니다" if ongoing else f"{pd.Timestamp(event['end']) + pd.Timedelta(minutes=minutes):%H:%M}"),
                    ("지속", f"{int(event['points']) * minutes}분")]
        described = f"{record['status']}, 심각도 {severity(event)}, 담당자 {record['assignee'] or '없음'}"
        html(ui.facts(event, context, title=f"{problem_id(event)}  {problem_title(event)}", description=described, extra_rows=timeline))

        around = detected[(detected["service"] == event["service"])
                          & (detected["time"] >= pd.Timestamp(event["start"]) - pd.Timedelta(minutes=60))
                          & (detected["time"] <= pd.Timestamp(event["end"]) + pd.Timedelta(minutes=60))]
        st.plotly_chart(make_chart(around, list(metrics), minutes, "경보 앞뒤 1시간"), key="alarm_chart")
        html(ui.legend())

        tab_handle, tab_cause, tab_logs = st.tabs(["처리", "원인 분석", "관련 로그"])
        pad = pd.Timedelta(minutes=pad_minutes + minutes)
        try:
            raw_logs = store().fetch_logs(pd.Timestamp(event["start"]) - pad, pd.Timestamp(event["end"]) + pad, limit=20000)
        except Exception as error:
            raw_logs = pd.DataFrame()
            st.error(f"로그를 읽지 못했습니다: {error}")
        logs = ex.select_logs(raw_logs, event["service"], event["start"], event["end"],
                              pad_minutes=pad_minutes + minutes, exclude_injection=exclude_injection)

        def save_incident(status, assignee, note):
            store().put_state("incident", chosen_id, {"status": status, "assignee": assignee.strip(), "note": note.strip(),
                                                      "service": event["service"], "start": str(event["start"])})

        with tab_handle:
            quick1, quick2, _ = st.columns([2, 2, 5])
            if quick1.button("확인함으로 표시", key="alarm_ack", disabled=record["status"] != "열림"):
                save_incident("확인함", record["assignee"], record["note"])
                st.rerun()
            if quick2.button("해결됨으로 표시", key="alarm_resolve", disabled=record["status"] == "해결됨"):
                save_incident("해결됨", record["assignee"], record["note"])
                st.rerun()
            state_col, owner_col = st.columns(2)
            new_status = state_col.selectbox("처리 상태", INCIDENT_STATES, index=INCIDENT_STATES.index(record["status"]), key=f"st_{chosen_id}")
            new_assignee = owner_col.text_input("담당자", value=record["assignee"], key=f"as_{chosen_id}")
            new_note = st.text_area("메모", value=record["note"], key=f"nt_{chosen_id}", placeholder="확인한 내용이나 조치한 내용을 적어 두세요")
            if st.button("저장", type="primary", key="alarm_save"):
                try:
                    save_incident(new_status, new_assignee, new_note)
                    st.success("저장했습니다.")
                    st.rerun()
                except Exception as error:
                    st.error(f"저장하지 못했습니다: {error}")

        with tab_cause:
            reports = st.session_state.setdefault("reports", {})
            if st.button("AI로 원인 분석하기", type="primary", key="alarm_analyze"):
                if not api_key:
                    st.warning("AI API 키가 없습니다. Secrets에 ANTHROPIC_API_KEY(Claude) 또는 OPENAI_API_KEY를 넣어 주세요.")
                else:
                    with st.spinner("수치와 로그를 분석하는 중입니다..."):
                        result = ex.explain(context, logs, lambda messages: call_llm(messages, model, api_key), repeats)
                    reports[chosen_id] = {"result": result, "saved": False}
            current = reports.get(chosen_id)
            if current:
                content = show_report(current["result"], context, logs, event, record)
                if content and not current["saved"]:
                    try:
                        save_report(event, current["result"], content)
                        current["saved"] = True
                    except Exception as error:
                        st.warning(f"레포트 이력에 저장하지 못했습니다: {error}")
            else:
                try:
                    earlier = [v for v in store().get_state("report").values() if v.get("event") == chosen_id]
                except Exception:
                    earlier = []
                if earlier:
                    st.caption(f"이 경보로 만든 레포트가 {len(earlier)}건 있습니다. 가장 최근 것을 보여줍니다.")
                    st.markdown(earlier[-1].get("markdown", ""))
                    saved_report_download(earlier[-1], "alarm_saved_download")
                else:
                    html(ui.note(f"버튼을 누르면 이 경보의 수치와 같은 시간대의 로그 {len(logs)}건만 근거로 "
                                 "원인 후보, 판단 근거, 확신도, 권장 조치를 작성하고, 인용한 로그가 실제로 있는지 검증합니다."))

        with tab_logs:
            log_note = "원인 분석에 쓰는 로그입니다. 경보 앞뒤 " + f"{pad_minutes + minutes}분을 봅니다." + (" 장애 주입 로그는 뺐습니다." if exclude_injection else "")
            html(ui.log_table(logs, log_note))
            with st.expander("AI에 보내는 프롬프트 전체 보기"):
                for message in ex.build_messages(context, logs):
                    st.caption(message["role"])
                    st.code(message["content"], language="markdown")


# ----------------------------------------------------------------------------
# 로그
# ----------------------------------------------------------------------------
def page_logs():
    html(ui.page_title("로그", "들어온 로그를 구간, 수준, 서비스, 검색어로 찾습니다."))
    try:
        stream_now = read_stream(limit=200)
    except Exception:
        stream_now = pd.DataFrame()
    if stream_now.empty:
        st.info("아직 들어온 데이터가 없어 찾을 로그가 없습니다.")
        return
    latest_time = stream_now["time"].max()
    range_col, level_col, service_col, word_col = st.columns([2, 3, 3, 3])
    back_minutes = range_col.selectbox("구간", [30, 60, 180, 360, 720], index=2, format_func=lambda v: f"최근 {v}분", key="log_range")
    levels = level_col.multiselect("수준", ["INFO", "WARNING", "ERROR"], default=["INFO", "WARNING", "ERROR"], key="log_levels")
    log_services = service_col.multiselect("서비스", sorted(stream_now["service"].unique()), key="log_services", placeholder="전체")
    keyword = word_col.text_input("검색어", key="log_keyword", placeholder="예: memory, failed")
    try:
        found = store().fetch_logs(latest_time - pd.Timedelta(minutes=back_minutes), latest_time + pd.Timedelta(minutes=1), limit=5000)
    except Exception as error:
        found = pd.DataFrame(columns=["time", "service", "level", "content"])
        st.error(f"로그를 읽지 못했습니다: {error}")
    if levels:
        found = found[found["level"].isin(levels)]
    if log_services:
        found = found[found["service"].isin(log_services)]
    if keyword.strip():
        found = found[found["content"].astype(str).str.contains(keyword.strip(), case=False, regex=False)]
    by_level = found["level"].value_counts()
    shown_logs = found.sort_values("time", ascending=False).head(200)
    log_view = pd.DataFrame({"시각": pd.to_datetime(shown_logs["time"]).dt.strftime("%m-%d %H:%M:%S"), "서비스": shown_logs["service"],
                             "수준": shown_logs["level"], "내용": shown_logs["content"]})
    html(ui.data_table(f"로그 ({len(found):,})", log_view,
                       f"ERROR {int(by_level.get('ERROR', 0))}건, WARNING {int(by_level.get('WARNING', 0))}건, INFO {int(by_level.get('INFO', 0))}건. 최신 순으로 200건까지 보여줍니다.",
                       wrap=("내용",), empty="조건에 맞는 로그가 없습니다."))
    if len(found):
        st.download_button("CSV로 저장", found.to_csv(index=False), file_name="logs.csv", mime="text/csv", key="log_download")


# ----------------------------------------------------------------------------
# 리포트: 기간 요약과 분석 레포트 이력
# ----------------------------------------------------------------------------
def page_reports():
    html(ui.page_title("리포트", "기간별 요약과, AI로 만든 원인 분석 레포트를 모아 봅니다."))
    tab_period, tab_history = st.tabs(["기간 요약", "분석 레포트"])
    with tab_period:
        all_events = period_events(minutes, method, k, metrics)
        all_events = all_events[all_events["points"] >= min_points]
        _, test, _ = prepared(minutes, metrics)
        first_day, last_day = test["time"].min().date(), test["time"].max().date()
        picked = st.date_input("기간", value=(first_day, last_day), min_value=first_day, max_value=last_day, key="period_range")
        day_from, day_to = picked if isinstance(picked, (list, tuple)) and len(picked) == 2 else (first_day, last_day)
        in_range = all_events[(all_events["start"].dt.date >= day_from) & (all_events["start"].dt.date <= day_to)].copy()
        in_range["minutes"] = in_range["points"] * minutes
        in_range["recorded"] = in_range["actual_type"].notna()
        if in_range.empty:
            st.info("이 기간에는 탐지된 이상 구간이 없습니다.")
        else:
            busiest = in_range["service"].value_counts()
            matched = int(in_range["recorded"].sum())
            html(ui.key_values("요약", [("탐지된 이상 구간", f"{len(in_range):,}"), ("기준을 넘은 시간", f"{int(in_range['minutes'].sum()):,}분"),
                                       ("장애 기록과 겹친 구간", f"{matched:,} ({matched / len(in_range):.0%})"),
                                       ("경보가 가장 많은 서비스", f"{busiest.index[0]} ({busiest.iloc[0]})")],
                               f"과거 데이터의 평가 기간(뒤 30%)을 대상으로 계산했습니다. 기준: {criteria_text}."))
            html(ui.gap())
            daily = in_range.assign(day=in_range["start"].dt.date).groupby(["day", "recorded"]).size().unstack(fill_value=0)
            daily_chart = go.Figure()
            for flag, name, color in [(True, "장애 기록과 겹친 구간", ui.BLUE), (False, "장애 기록이 없는 구간", "#B4BEC9")]:
                if flag in daily.columns:
                    daily_chart.add_trace(go.Bar(x=list(daily.index), y=daily[flag], name=name, marker_color=color))
            style_chart(daily_chart, "날짜별 이상 구간 수", 300)
            daily_chart.update_layout(barmode="stack", legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0.3, font=dict(color=ui.MUTED)))
            st.plotly_chart(daily_chart, key="period_chart")

            per_service = in_range.groupby("service").agg(구간=("service", "size"), 시간=("minutes", "sum"), 평균=("minutes", "mean"),
                                                          겹침=("recorded", "sum"), 최고=("peak_value", "max")).reset_index()
            per_service = per_service.sort_values("구간", ascending=False)
            view = pd.DataFrame({"서비스": per_service["service"], "이상 구간": per_service["구간"].map("{:,}".format),
                                 "기준 초과 시간": per_service["시간"].map(lambda v: f"{int(v):,}분"),
                                 "평균 지속": per_service["평균"].map(lambda v: f"{v:.1f}분"),
                                 "장애 기록과 겹침": per_service["겹침"].map(lambda v: f"{int(v):,}"),
                                 "최고 값": per_service["최고"].map(ui.pct)})
            html(ui.data_table("서비스별", view, numeric=("이상 구간", "기준 초과 시간", "평균 지속", "장애 기록과 겹침", "최고 값")))
            export = in_range.drop(columns=["recorded"]).rename(columns={"minutes": "duration_minutes"})
            st.download_button("이상 구간 목록 CSV로 저장", export.to_csv(index=False), file_name="anomaly_events.csv", mime="text/csv", key="period_download")

    with tab_history:
        try:
            saved_reports = store().get_state("report")
        except Exception as error:
            saved_reports = {}
            st.error(f"레포트 이력을 읽지 못했습니다: {error}")
        keys = sorted(saved_reports, key=lambda key: saved_reports[key].get("created", ""), reverse=True)
        history_table = pd.DataFrame([{
            "작성 시각(UTC)": pd.Timestamp(saved_reports[key]["created"]).strftime("%m-%d %H:%M"),
            "서비스": saved_reports[key].get("service", ""), "경보 시작": str(saved_reports[key].get("start", ""))[5:16],
            "원인": "(판단 보류)" if saved_reports[key].get("insufficient") else saved_reports[key].get("cause", ""),
            "분류": saved_reports[key].get("category", ""),
        } for key in keys[:20]])
        html(ui.data_table(f"분석 레포트 ({len(keys)})", history_table, "경보에서 원인 분석을 하면 자동으로 저장됩니다. 최근 20건을 보여줍니다.",
                           wrap=("원인",), empty="아직 저장된 레포트가 없습니다. 경보에서 'AI로 원인 분석하기'를 누르면 여기에 쌓입니다."))
        if keys:
            opened = st.selectbox("열어 볼 레포트", keys, key="report_history_pick",
                                  format_func=lambda key: f"{pd.Timestamp(saved_reports[key]['created']):%m-%d %H:%M}  {saved_reports[key].get('service', '')}")
            with st.expander("레포트 내용", expanded=True):
                st.markdown(saved_reports[opened].get("markdown", ""))
            saved_report_download(saved_reports[opened], "report_history_download")


# ----------------------------------------------------------------------------
# 설정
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
            ok = pd.to_datetime(values, errors="coerce").notna().mean()
            verdict = ui.status("ok", f"시각으로 읽음 ({ok:.0%})") if ok >= 0.99 else ui.status("alarm", f"시각으로 읽히지 않는 값 {1 - ok:.0%}")
        elif role == "service":
            count = values.astype(str).nunique()
            verdict = ui.status("ok", f"서비스 {count}개") if count <= 200 else ui.status("alarm", f"값이 {count}종류라 서비스 이름이 아닐 수 있음")
        elif role == "label":
            numbers = pd.to_numeric(values, errors="coerce")
            ok = numbers.notna().all() and numbers.isin([0, 1]).all()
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


def parse_time(series):
    """문자열 시각 또는 숫자(초·밀리초) 시각을 datetime으로."""
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_datetime(series, unit="ms" if series.dropna().abs().median() > 1e11 else "s", errors="coerce")
    return pd.to_datetime(series, errors="coerce")


def settings_detection():
    html(ui.note("평소 범위를 어떻게 정할지 고릅니다. '전체 기본값'은 모든 서비스에 적용되고, 서비스를 고르면 그 서비스만 따로 정할 수 있습니다. "
                 "값을 바꾸면 아래 성능이 바로 다시 계산되고, '저장'을 눌러야 대시보드와 경보에 적용됩니다."))
    methods = list(det.METHOD_NAMES)
    saved_all = dict(service_settings())
    known = sorted(baseline(minutes, method, metrics)[0].index)
    everyone = "전체 기본값"

    def target_label(name):
        if name == everyone:
            return f"{everyone} (모든 서비스)"
        own = saved_all.get(name, {})
        return f"{name}  · 따로 지정됨" if own.get("k") or own.get("method") else name
    target = st.selectbox("기준을 바꿀 대상", [everyone] + known, format_func=target_label, key="set_target")

    new_method, new_k, new_minutes, new_metrics, new_min_points = method, k, minutes, tuple(metrics), min_points
    pending = saved_all  # 아래 성능 계산에 쓸 서비스별 기준 (고르는 중인 값 포함)
    if target == everyone:
        c1, c2, c3 = st.columns(3)
        new_method = c1.radio("평소 범위를 정하는 방식", methods, index=methods.index(method), format_func=det.METHOD_NAMES.get, key="set_method")
        new_k = c2.slider("계수 K", min_value=1.5, max_value=5.0, value=k, step=0.5, key="set_k",
                          help="위쪽 기준 = 중심값 + K × 퍼진 정도. 클수록 오탐은 줄고 미탐은 늘어납니다")
        new_minutes = c3.selectbox("집계 단위", [1, 5, 10], index=[1, 5, 10].index(minutes), format_func=lambda v: f"{v}분", key="set_minutes")
        c4, c5 = st.columns([2, 1])
        new_metrics = c4.multiselect("사용할 지표", ALL_METRICS, default=list(metrics), format_func=METRIC_LABELS.get, key="set_metrics") or ALL_METRICS
        new_min_points = c5.slider("경보로 볼 최소 연속 시점 수", 1, 5, min_points, key="set_min_points",
                                   help="기준을 한 번만 살짝 넘은 경우를 경보에서 뺍니다")
        new_metrics = tuple(new_metrics)
        changed = (new_method, float(new_k), int(new_minutes), new_metrics, int(new_min_points)) != (method, k, minutes, metrics, min_points)
        if st.button("저장", type="primary", key="set_detection_save", disabled=not changed):
            try:
                save_config("detection", {"method": new_method, "k": float(new_k), "metrics": list(new_metrics),
                                          "minutes": int(new_minutes), "min_points": int(new_min_points)})
                st.success("탐지 기준을 저장했습니다.")
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")
        if changed:
            st.caption("바꾼 내용이 아직 저장되지 않았습니다. 아래 성능은 바꾼 값으로 계산한 것입니다.")
    else:
        own = saved_all.get(target, {})
        follow = "follow"
        choices = [follow] + methods
        saved_method = own.get("method") if own.get("method") in methods else follow
        c1, c2, c3 = st.columns(3)
        picked = c1.radio(f"{target}의 방식", choices, index=choices.index(saved_method), key=f"svc_method_{target}",
                          format_func=lambda v: f"기본값 따르기 ({det.METHOD_NAMES[method]})" if v == follow else det.METHOD_NAMES[v])
        follow_k = c2.checkbox(f"기본 K({k:g})를 그대로 사용", value=not own.get("k"), key=f"svc_follow_k_{target}")
        own_k = c2.slider(f"{target}의 계수 K", min_value=1.5, max_value=8.0, value=float(own.get("k") or k), step=0.5,
                          disabled=follow_k, key=f"svc_k_{target}", help="클수록 이 서비스의 경보가 줄어듭니다")
        muted_now = c3.checkbox("이 서비스의 알림 끄기", value=bool(own.get("muted")), key=f"svc_muted_{target}",
                                help="점검 중인 서비스처럼 경보를 받고 싶지 않을 때 씁니다")
        chosen = {"k": None if follow_k else float(own_k), "method": None if picked == follow else picked, "muted": bool(muted_now)}
        before = {"k": own.get("k") or None, "method": own.get("method") or None, "muted": bool(own.get("muted"))}
        changed = chosen != before
        save_col, reset_col, _ = st.columns([1, 2, 5])
        if save_col.button("저장", type="primary", key=f"svc_save_{target}", disabled=not changed):
            try:
                store().put_state("service_setting", target, chosen)
                service_settings.clear()
                st.success(f"{target}의 탐지 기준을 저장했습니다.")
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")
        if reset_col.button("기본값으로 되돌리기", key=f"svc_reset_{target}", disabled=not (before["k"] or before["method"] or before["muted"])):
            try:
                store().put_state("service_setting", target, {"k": None, "method": None, "muted": False})
                service_settings.clear()
                st.rerun()
            except Exception as error:
                st.error(f"되돌리지 못했습니다: {error}")
        if changed:
            st.caption(f"바꾼 내용이 아직 저장되지 않았습니다. 아래 성능은 {target}에 바꾼 값을 넣어 계산한 것입니다.")
        pending = {**saved_all, target: chosen}

    # 고른 값으로 계산한 성능 (과거 데이터의 뒤 30%)
    train, test, cut_time = prepared(new_minutes, new_metrics)
    own_k = {s: v["k"] for s, v in pending.items() if v.get("k")}
    own_method = {s: v["method"] for s, v in pending.items() if v.get("method") in det.METHOD_NAMES}
    new_center, new_spread = combined_baseline(new_minutes, new_method, new_metrics, own_method)
    evaluated = det.detect(test, new_center, new_spread, new_k, list(new_metrics), own_k)
    score = det.evaluate(test["is_anomaly"] == 1, evaluated["pred"])
    html(ui.gap() + ui.score_summary(score, f"앞 70%({cut_time:%Y-%m-%d %H:%M}까지)로 기준을 정하고, 그 뒤 30%({len(test):,}개 시점)로 평가했습니다."))
    # 서비스별로 나눠 본 기준과 성능
    try:
        method_names = {s: det.METHOD_NAMES[own_method.get(s, new_method)] + (" (따로 지정)" if s in own_method else "") for s in known}
        by_service = det.per_service(test, new_center, new_spread, new_k, list(new_metrics), own_k, METRIC_LABELS, method_names)
        numeric = tuple(c for c in by_service.columns if c != "서비스")
        html(ui.gap() + ui.data_table("서비스별 탐지 기준과 성능", by_service,
                                      "평소 값과 상한은 서비스마다 따로 계산합니다. 성능은 그 서비스의 뒤 30% 기간만 본 값입니다. "
                                      "위의 '기준을 바꿀 대상'에서 서비스를 고르면 그 서비스만 방식과 K를 바꿀 수 있습니다.",
                                      numeric=tuple(c for c in numeric if c != "방식")))
    except Exception as error:
        st.caption(f"서비스별 표를 만들지 못했습니다: {error}")
    with st.expander("자세한 평가 보기: 혼동 행렬, 방식과 K값 비교, 날짜별 그래프"):
        comparison = k_table(new_minutes, new_metrics)
        best = comparison.loc[comparison["F1"].idxmax()]
        # 확대해서 봐도 잘리지 않도록 옆으로 나란히 두지 않고 위아래로 놓음
        html(ui.k_table(comparison, new_k, f"F1이 가장 높은 기준은 {best['방식']}, K={best['K']:g}입니다 "
                                           f"(F1 {best['F1']:.3f}, 오탐 {best['오탐 수']:,}건).")
             + ui.gap() + ui.confusion_table(score))
        f1_chart = go.Figure()
        for (name, group), color in zip(comparison.groupby("방식", sort=False), [ui.BLUE, ui.ORANGE]):
            f1_chart.add_trace(go.Scatter(x=group["K"], y=group["F1"], mode="lines+markers", name=name,
                                          line=dict(color=color, width=2), marker=dict(size=8)))
        style_chart(f1_chart, "K값에 따른 F1", 270)
        f1_chart.update_layout(xaxis_title="계수 K", legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0.3, font=dict(color=ui.MUTED)))
        st.plotly_chart(f1_chart, key="f1_chart")
        services = sorted(test["service"].unique())
        service = pick_service(services, services[0], "eval_service")
        days = sorted(test.loc[(test["service"] == service) & (test["is_anomaly"] == 1), "time"].dt.date.unique()) or sorted(test["time"].dt.date.unique())
        day = st.selectbox("실제 장애가 있었던 날", days, key="eval_day")
        one_day = evaluated[(evaluated["service"] == service) & (evaluated["time"].dt.date == day)]
        st.plotly_chart(make_chart(one_day, list(new_metrics), new_minutes, f"{service}, {day}"), key="eval_chart")
        html(ui.legend())
    with st.expander("화면 새로고침과 그래프 구간"):
        d1, d2 = st.columns(2)
        new_refresh = d1.slider("새로고침 주기(초)", 1, 10, refresh, key="set_refresh")
        new_window = d2.slider("대시보드 그래프에 보여줄 최근 구간(분)", 30, 600, window, step=30, key="set_window")
        if st.button("저장", key="set_display_save", disabled=(new_refresh, new_window) == (refresh, window)):
            save_config("display", {"refresh": int(new_refresh), "window": int(new_window)})
            st.rerun()


def settings_services():
    settings_now = service_settings()
    known = sorted(set(center.index) | set(settings_now))
    left, right = st.columns([3, 2])
    with left:
        view = pd.DataFrame([{"서비스": s, "K": f"{settings_now[s]['k']:g}" if settings_now.get(s, {}).get("k") else f"기본값 ({k:g})",
                              "알림": ui.status("na", "끔") if settings_now.get(s, {}).get("muted") else ui.status("ok", "켬")} for s in known])
        html(ui.data_table("서비스별 기준", view, "서비스마다 K를 따로 정하거나 알림을 끌 수 있습니다.", numeric=("K",), html=("알림",)))
    with right:
        target = st.selectbox("바꿀 서비스", known, key="setting_service")
        saved_setting = settings_now.get(target, {})
        use_default = st.checkbox("기본 K를 그대로 사용", value=not saved_setting.get("k"), key=f"sd_{target}")
        own_k = st.number_input("이 서비스의 K", min_value=1.0, max_value=8.0, value=float(saved_setting.get("k") or k), step=0.5,
                                disabled=use_default, key=f"sk_{target}")
        muted_now = st.checkbox("이 서비스의 알림 끄기", value=bool(saved_setting.get("muted")), key=f"sm_{target}",
                                help="점검 중인 서비스처럼 경보를 받고 싶지 않을 때 씁니다")
        if st.button("저장", type="primary", key="setting_save"):
            try:
                store().put_state("service_setting", target, {"k": None if use_default else float(own_k), "muted": bool(muted_now),
                                                              "method": saved_setting.get("method")})
                service_settings.clear()
                st.success(f"{target}의 기준을 저장했습니다.")
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")


def settings_mapping():
    html(ui.note("들어오는 원본 데이터의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 정합니다. 저장하면 대시보드와 경보에 바로 적용됩니다."))
    try:
        raw_sample = store().fetch_metrics(limit=300)
    except Exception as error:
        raw_sample = pd.DataFrame()
        st.error(f"원본 데이터를 읽지 못했습니다: {error}")
    if raw_sample.empty:
        st.info("아직 들어온 데이터가 없습니다. producer.py가 데이터를 넣기 시작하면 원본 컬럼이 여기에 나타납니다.")
        return
    raw_columns = list(raw_sample.columns)
    html(ui.data_table(f"원본 데이터 (컬럼 {len(raw_columns)}개)", raw_sample.tail(4).astype(str), "가장 최근에 들어온 4행을 받은 그대로 보여줍니다."))

    def pick(column, title, role, optional=False):
        options = (["(없음)"] if optional else []) + raw_columns
        current = mapping.get(role) or "(없음)"
        value = column.selectbox(title, options, index=options.index(current) if current in options else 0, key=f"mapping_{role}")
        return None if value == "(없음)" else value

    row1 = st.columns(3)
    row2 = st.columns(3)
    chosen = {"time": pick(row1[0], "시각", "time"), "service": pick(row1[1], "서비스", "service"),
              "label": pick(row1[2], "정답 라벨 (없으면 비움)", "label", optional=True),
              "cpu_usage": pick(row2[0], "CPU 사용률", "cpu_usage"), "memory_usage": pick(row2[1], "메모리 사용률", "memory_usage")}
    units = ["ratio", "percent"]
    chosen["unit"] = row2[2].selectbox("지표 값의 단위", units, index=units.index(mapping.get("unit", "ratio")), key="mapping_unit",
                                       format_func={"ratio": "비율 (0 ~ 1)", "percent": "퍼센트 (0 ~ 100)"}.get)
    used = [chosen[role] for role, _ in MAPPING_ROLES]
    duplicated = sorted({c for c in used if used.count(c) > 1})
    if duplicated:
        st.warning("같은 컬럼을 두 역할에 골랐습니다: " + ", ".join(duplicated))
    checked = check_mapping(raw_sample, chosen)
    problems = sum("ao-st alarm" in str(v) for v in checked["점검"])
    html(ui.data_table("매핑 점검", checked, f"최근 {len(raw_sample)}행으로 각 컬럼이 역할에 맞게 읽히는지 확인했습니다.", wrap=("점검",), html=("점검",)))
    with st.expander("매핑 결과 미리보기"):
        try:
            mapped = apply_mapping(raw_sample, chosen, ALL_METRICS).tail(5)
            shown = pd.DataFrame({"시각": mapped["time"].astype(str), "서비스": mapped["service"],
                                  "CPU 사용률": mapped["cpu_usage"].map(ui.pct), "메모리 사용률": mapped["memory_usage"].map(ui.pct)})
            if "is_anomaly" in mapped.columns:
                shown["정답 라벨"] = mapped["is_anomaly"]
            html(ui.data_table("매핑 결과", shown, "이 형식으로 바뀐 뒤 집계와 탐지에 쓰입니다.", numeric=("CPU 사용률", "메모리 사용률", "정답 라벨")))
        except Exception as error:
            st.error(f"이 매핑으로는 데이터를 읽을 수 없습니다: {error}")
    changed = any(chosen.get(key) != mapping.get(key) for key in DEFAULTS["mapping"])
    save_col, reset_col, _ = st.columns([1, 2, 5])
    if save_col.button("저장", type="primary", key="mapping_save", disabled=bool(duplicated) or not changed):
        try:
            save_config("mapping", chosen)
            st.success("컬럼 매핑을 저장했습니다." + (f" 점검에서 확인이 필요한 항목이 {problems}개 있습니다." if problems else ""))
            st.rerun()
        except Exception as error:
            st.error(f"저장하지 못했습니다: {error}")
    if reset_col.button("기본값으로 되돌리기", key="mapping_reset"):
        try:
            save_config("mapping", DEFAULTS["mapping"])
            st.rerun()
        except Exception as error:
            st.error(f"되돌리지 못했습니다: {error}")


def settings_notify_ai():
    left, right = st.columns(2)
    with left:
        channels = pd.DataFrame([
            {"채널": "Slack 웹훅", "상태": ui.status("ok", "설정됨") if WEBHOOK_URL else ui.status("na", "설정 안 됨")},
            {"채널": "이메일", "상태": ui.status("ok", "설정됨") if EMAIL_CONFIG else ui.status("na", "설정 안 됨")}])
        html(ui.data_table("알림 채널", channels, "새 경보가 생기면 설정된 채널로 한 번씩 보냅니다. 주소와 비밀번호는 Secrets에 넣습니다 (README 참고).", html=("상태",)))
        st.checkbox("새 경보를 알림 채널로 보내기", value=True, key="notify_on")
        if st.button("시험 알림 보내기", key="notify_test", disabled=not (WEBHOOK_URL or EMAIL_CONFIG)):
            for result in notify.send_alert("[시험] 서비스 모니터링에서 보낸 시험 알림입니다.", WEBHOOK_URL, EMAIL_CONFIG, subject="[시험] 서비스 모니터링 알림"):
                (st.success if result["성공"] else st.error)(f"{result['채널']}: {result['결과']}")
        try:
            sent = store().get_state("notified")
        except Exception:
            sent = {}
        sent_rows = []
        for value in list(sent.values())[::-1][:6]:
            outcome = ", ".join(f"{r['채널']} {r['결과']}" for r in value.get("results", [])) or "–"
            sent_rows.append({"경보 시작": str(value.get("start", ""))[5:16], "서비스": value.get("service", ""), "결과": outcome})
        html(ui.gap() + ui.data_table(f"보낸 알림 ({len(sent)})", pd.DataFrame(sent_rows), wrap=("결과",), empty="아직 보낸 알림이 없습니다."))
    with right:
        ai = config["ai"]
        html(ui.container("AI 원인 분석", ui.note("경보에서 'AI로 원인 분석하기'를 누를 때 쓰는 설정입니다.")))
        if claude_key:
            st.caption(f"Claude API 키가 Secrets에 설정되어 있어 Claude로 분석합니다. 모델: {model}")
        new_model = st.text_input("OpenAI 모델", value=ai["model"], key="set_model", disabled=bool(secret("OPENAI_MODEL")) or bool(claude_key),
                                  help="Secrets에 OPENAI_MODEL이 있으면 그 값을 씁니다")
        if secret("OPENAI_API_KEY"):
            st.caption("OpenAI API 키가 Secrets에 설정되어 있습니다.")
        else:
            typed = st.text_input("OpenAI API 키", type="password", key="set_api_key",
                                  help="이 브라우저 세션에서만 쓰고 저장하지 않습니다. 계속 쓰려면 Secrets에 OPENAI_API_KEY를 넣으세요")
            if typed:
                st.session_state["typed_api_key"] = typed
        new_pad = st.slider("경보 앞뒤로 볼 로그 범위(분)", 0, 30, int(ai["pad_minutes"]), step=5, key="set_pad")
        new_repeats = st.slider("반복 분석 횟수", 1, 3, int(ai["repeats"]), key="set_repeats", help="2 이상이면 같은 경보를 여러 번 분석해 답이 같은지 확인합니다")
        new_exclude = st.checkbox("장애 주입 로그 빼고 분석", value=bool(ai["exclude_injection"]), key="set_exclude",
                                  help="[memory_anomalies]처럼 원인이 그대로 적힌 로그를 AI에 주지 않습니다. 근거가 없을 때 판단을 보류하는지 확인할 수 있습니다")
        new_ai = {"model": new_model, "exclude_injection": bool(new_exclude), "pad_minutes": int(new_pad), "repeats": int(new_repeats)}
        if st.button("저장", type="primary", key="set_ai_save", disabled=new_ai == ai):
            try:
                save_config("ai", new_ai)
                st.success("AI 분석 설정을 저장했습니다.")
                st.rerun()
            except Exception as error:
                st.error(f"저장하지 못했습니다: {error}")


def settings_upload():
    html(ui.note("시각과 지표 값이 들어 있는 CSV를 올리면 같은 방식으로 탐지해 봅니다. 시간순으로 앞 70%로 평소 범위를 정하고 뒤 30%에 적용합니다."))
    up_col, sample_col = st.columns([4, 1])
    uploaded = up_col.file_uploader("CSV 파일", type=["csv"], key="upload_file")
    sample_col.write("")
    sample_col.download_button("예시 CSV 받기", sample_csv(), file_name="sample_metrics.csv", mime="text/csv", key="sample_download")
    if uploaded is None:
        return
    try:
        raw = pd.read_csv(uploaded)
    except Exception as error:
        st.error(f"파일을 읽지 못했습니다. 쉼표로 구분된 CSV인지 확인해 주세요: {error}")
        return
    if len(raw.columns) < 2:
        st.error("컬럼이 두 개 이상 있어야 합니다 (시각과 지표 값).")
        return
    columns = list(raw.columns)
    guess = lambda words, fallback: next((c for c in columns if any(w in str(c).lower() for w in words)), fallback)
    none_service, none_label = "(없음, 전체를 한 서비스로)", "(없음)"
    c1, c2, c3, c4 = st.columns(4)
    time_col = c1.selectbox("시각 컬럼", columns, index=columns.index(guess(["time", "date", "시각", "ts"], columns[0])), key="up_time")
    service_options = [none_service] + columns
    service_col = c2.selectbox("서비스 컬럼", service_options, index=service_options.index(guess(["service", "host", "name", "서비스"], none_service)), key="up_service")
    label_options = [none_label] + columns
    label_col = c3.selectbox("정답 라벨 컬럼 (0/1)", label_options, index=label_options.index(guess(["label", "anomaly", "정답"], none_label)), key="up_label")
    numeric = [c for c in columns if pd.api.types.is_numeric_dtype(raw[c]) and c not in (time_col, service_col, label_col)]
    value_cols = c4.multiselect("지표 컬럼", numeric, default=numeric[:2], key="up_values")
    if not value_cols:
        st.warning("숫자로 된 지표 컬럼을 하나 이상 골라 주세요.")
        return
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
        return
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
        html(ui.gap() + ui.score_summary(det.evaluate(up_detected["is_anomaly"] == 1, up_detected["pred"]), "올린 파일의 정답 라벨과 비교한 성능입니다."))
    up_services = sorted(up_detected["service"].unique())
    up_service = pick_service(up_services, up_services[0], "up_pick") if len(up_services) > 1 else up_services[0]
    st.plotly_chart(make_chart(up_detected[up_detected["service"] == up_service], value_cols, minutes, str(up_service), percent=False), key="upload_chart")
    html(ui.legend())
    events_view = pd.DataFrame({"서비스": up_events["service"], "시작": up_events["start"].dt.strftime("%Y-%m-%d %H:%M"),
                                "끝": up_events["end"].dt.strftime("%H:%M"), "시점 수": up_events["points"], "지표": up_events["peak_metric"],
                                "최댓값": up_events["peak_value"].map("{:,.4g}".format), "상한": up_events["peak_upper"].map("{:,.4g}".format)}).head(100)
    html(ui.data_table(f"탐지된 이상 구간 ({len(up_events):,})", events_view, "최근 순으로 100건까지 보여줍니다.",
                       numeric=("시점 수", "최댓값", "상한"), empty="탐지된 이상 구간이 없습니다."))
    result_csv = up_detected[["service", "time"] + value_cols + [f"upper_{c}" for c in value_cols] + ["pred"]].to_csv(index=False)
    st.download_button("탐지 결과 CSV로 저장", result_csv, file_name="detection_result.csv", mime="text/csv", key="upload_download")


def page_settings():
    html(ui.page_title("설정", "탐지 기준과 데이터, 알림을 정합니다. 바꾼 내용은 '저장'을 눌러야 적용됩니다."))
    tabs = st.tabs(["탐지 기준", "서비스별 기준", "컬럼 매핑", "알림과 AI", "내 데이터로 시험"])
    for tab, body in zip(tabs, [settings_detection, settings_services, settings_mapping, settings_notify_ai, settings_upload]):
        with tab:
            body()
    html(ui.gap())
    try:
        metric_rows, log_rows = store().count()
        st.caption(f"저장소: {store().name}. 지금까지 메트릭 {metric_rows:,}행과 로그 {log_rows:,}행을 받았습니다.")
    except Exception as error:
        st.error(f"저장소 상태를 읽지 못했습니다: {error}")
    with st.expander("데이터를 흘려보내는 방법"):
        st.markdown("""
서비스마다 수집기(`producer.py`)가 하나씩 떠서 자기 서비스의 메트릭과 로그 파일을 읽어 저장소에 넣고, 이 웹앱은 저장소를 주기적으로 조회합니다.

```
python setup_services.py                   # 처음 한 번: 서비스별 폴더 만들기
python run_all.py --reset                  # 모든 서비스의 수집기를 각각 실행
python producer.py webservice2             # 서비스 하나의 수집기만 실행
```

Supabase를 쓰는 경우 producer를 실행하는 컴퓨터에도 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`가 필요합니다. 자세한 내용은 README를 보세요.
""")


# ----------------------------------------------------------------------------
# 왼쪽 메뉴
# ----------------------------------------------------------------------------
PAGES = [("대시보드", page_dashboard, ":material/dashboard:"), ("서비스", page_service, ":material/dns:"),
         ("경보", page_alarms, ":material/notifications:"),
         ("로그", page_logs, ":material/list_alt:"), ("리포트", page_reports, ":material/bar_chart:"),
         ("설정", page_settings, ":material/settings:")]

# 주소로 화면을 바로 열 수 있게 화면마다 고정된 경로를 줌 (예: /alarms?alarm=<경보 ID>)
PAGE_PATHS = {"대시보드": "dashboard", "서비스": "service", "경보": "alarms", "로그": "logs", "리포트": "reports", "설정": "settings"}
try:
    linked_alarm = st.query_params.get("alarm")
    if linked_alarm:
        st.session_state["alarm_pick"] = linked_alarm
        del st.query_params["alarm"]
except Exception:
    pass

PAGE_OBJECTS = {}
if hasattr(st, "navigation") and hasattr(st, "Page"):
    for i, (title, function, icon) in enumerate(PAGES):
        PAGE_OBJECTS[title] = st.Page(function, title=title, icon=icon, url_path=PAGE_PATHS[title], default=(i == 0))
    navigation = st.navigation(list(PAGE_OBJECTS.values()))
    navigation.run()
else:
    st.sidebar.markdown("**MicroSS 모니터링**")
    choice = st.sidebar.radio("메뉴", [title for title, _, _ in PAGES], label_visibility="collapsed")
    dict((title, function) for title, function, _ in PAGES)[choice]()
