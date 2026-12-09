"""서버 이상 탐지 + 생성형 AI 원인 설명 시연 웹앱 (Streamlit).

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
import ui
from storage import METRIC_COLUMNS, get_store

st.set_page_config(page_title="서버 이상 탐지", page_icon="📈", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

METRIC_LABELS = ex.METRIC_LABELS
ALL_METRICS = ["cpu_usage", "memory_usage"]
DEFAULT_MODEL = "gpt-6.2-sol"
FONT = "'Open Sans', 'Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif"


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


def read_stream(mapping, minutes, metrics, limit=8000):
    """저장소에서 최근 스트림을 읽어 컬럼 매핑과 집계를 적용."""
    raw = store().fetch_metrics(limit=limit)
    if raw.empty:
        return pd.DataFrame()
    df = pd.DataFrame({"time": pd.to_datetime(raw[mapping["time"]], errors="coerce"),
                       "service": raw[mapping["service"]].astype(str)})
    for m in metrics:
        df[m] = pd.to_numeric(raw[mapping[m]], errors="coerce")
    if "is_anomaly" in raw.columns:
        df["is_anomaly"] = pd.to_numeric(raw["is_anomaly"], errors="coerce").fillna(0).astype(int)
    if "anomaly_type" in raw.columns:
        df["anomaly_type"] = raw["anomaly_type"]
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


def make_chart(data, metrics, minutes, title):
    """지표별 추이 + 평소 범위 상한(점선) + 탐지된 시점(빨간 점) + 실제 장애 구간(음영)."""
    fig = make_subplots(rows=len(metrics), cols=1, shared_xaxes=True, vertical_spacing=0.13,
                        subplot_titles=[METRIC_LABELS.get(m, m) for m in metrics])
    for i, m in enumerate(metrics, start=1):
        fig.add_trace(go.Scatter(x=data["time"], y=data[m], mode="lines", name=METRIC_LABELS.get(m, m),
                                 line=dict(color=ui.BLUE, width=1.8), showlegend=False,
                                 hovertemplate="%{x|%m-%d %H:%M}<br>%{y:.1%}<extra></extra>"), row=i, col=1)
        fig.add_trace(go.Scatter(x=data["time"], y=data[f"upper_{m}"], mode="lines", name="평소 범위 상한",
                                 line=dict(color=ui.ORANGE, width=1.3, dash="dash"), showlegend=False,
                                 hoverinfo="skip"), row=i, col=1)
        hits = data[data[f"over_{m}"]]
        fig.add_trace(go.Scatter(x=hits["time"], y=hits[m], mode="markers", name="탐지된 이상",
                                 marker=dict(color=ui.RED, size=7), showlegend=False,
                                 hovertemplate="%{x|%m-%d %H:%M}<br>%{y:.1%} 기준 초과<extra></extra>"), row=i, col=1)
    for start, end in label_runs(data):
        fig.add_vrect(x0=start, x1=end + pd.Timedelta(minutes=minutes), fillcolor=ui.BAND, opacity=0.7,
                      line_width=0, layer="below", row="all", col=1)
    fig.update_annotations(font=dict(family=FONT, size=13, color=ui.MUTED), x=0.012, xanchor="left")
    style_chart(fig, title, 185 * len(metrics) + 80)
    fig.update_yaxes(tickformat=".0%")
    return fig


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
                      help="클수록 범위가 넓어져 오탐은 줄고 미탐은 늘어납니다")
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
with st.sidebar.expander("컬럼 매핑"):
    st.caption("스트림 테이블의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 고릅니다.")
    stream_columns = METRIC_COLUMNS
    mapping = {}
    for field, title in [("time", "시각"), ("service", "서비스"), ("cpu_usage", "CPU"), ("memory_usage", "메모리")]:
        mapping[field] = st.selectbox(title, stream_columns, index=stream_columns.index(field), key=f"map_{field}")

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


def detect_stream(limit=8000):
    """스트림을 읽어 탐지까지 적용. (탐지 결과, 알림으로 볼 이상 구간) 반환."""
    stream = read_stream(mapping, minutes, metrics, limit)
    if stream.empty:
        return stream, pd.DataFrame()
    detected = det.detect(stream, center, spread, k, list(metrics))
    events = det.to_events(detected, list(metrics), gap_minutes)
    return detected, events[events["points"] >= min_points].reset_index(drop=True)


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
tab_live, tab_report, tab_eval, tab_help = st.tabs(["실시간 모니터링", "AI 원인 설명", "탐지 기준 평가", "실행 안내"])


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

    # 새로 생긴 이상 구간은 알림으로 표시
    seen = st.session_state.setdefault("seen_events", set())
    for _, event in events.iterrows():
        key = (event["service"], str(event["start"]))
        if key not in seen:
            seen.add(key)
            st.toast(f"{event['service']}에서 이상을 탐지했습니다 ({event['start']:%H:%M})", icon="🚨")

    latest = detected["time"].max()
    services = sorted(detected["service"].unique())
    default_service = events.iloc[0]["service"] if len(events) else services[0]
    selected = st.session_state.get("live_service")
    selected = selected if selected in services else default_service
    recent = detected[detected["time"] >= latest - pd.Timedelta(minutes=window)]

    html(ui.summary(detected, events, criteria_text) + ui.gap() + ui.service_table(detected, list(metrics), selected))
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
# 2) AI 원인 설명 레포트
# ----------------------------------------------------------------------------
def show_report(result, context, logs, event):
    if result["errors"]:
        st.error("AI 응답을 처리하지 못한 실행이 있습니다: " + " / ".join(result["errors"]))
    if not result["reports"]:
        return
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
                    st.session_state["report"] = {"key": event_key, "result": result}
            saved = st.session_state.get("report")
            if saved and saved["key"] == event_key:
                show_report(saved["result"], context, logs, event)
            else:
                html(ui.container("원인 분석 레포트", ui.note("'원인 분석하기'를 누르면 왼쪽 자료만 근거로 원인 후보, 판단 근거, 확신도, 권장 조치를 작성합니다.")))


# ----------------------------------------------------------------------------
# 3) 탐지 기준 평가 (과거 데이터의 뒤 30%)
# ----------------------------------------------------------------------------
with tab_eval:
    train, test, cut_time = prepared(minutes, metrics)
    evaluated = det.detect(test, center, spread, k, list(metrics))
    score = det.evaluate(test["is_anomaly"] == 1, evaluated["pred"])
    html(ui.score_summary(score, f"앞 70%({cut_time:%Y-%m-%d %H:%M}까지)로 기준을 정하고, 그 뒤 30%({len(test):,}개 시점)로 평가했습니다. "
                                 "왼쪽 설정을 바꾸면 바로 다시 계산합니다."))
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
# 4) 실행 안내
# ----------------------------------------------------------------------------
with tab_help:
    try:
        metric_rows, log_rows = store().count()
        st.write(f"저장소는 **{store().name}**이고, 지금까지 메트릭 {metric_rows:,}행과 로그 {log_rows:,}행을 받았습니다.")
    except Exception as error:
        st.error(f"저장소 상태를 읽지 못했습니다: {error}")
    st.markdown("""
**실시간 구조**

1. `producer.py`가 과거 데이터를 실제 시간차를 두고 저장소에 넣습니다.
2. 이 웹앱은 저장소를 주기적으로 조회해서, 새로 들어온 데이터에 탐지 기준을 적용합니다.
3. 탐지된 이상 구간은 'AI 원인 설명' 탭에서 같은 시간대의 로그와 함께 분석합니다.

**producer 실행** (웹앱과 다른 터미널에서)

```
python producer.py --reset                 # 2021-08-29 18:30부터 60배속
python producer.py --reset --speed 20      # 더 천천히
```

Supabase를 쓰는 경우 producer를 실행하는 컴퓨터에도 `SUPABASE_URL`과 `SUPABASE_SERVICE_KEY`가 필요합니다. 자세한 내용은 README를 보세요.
""")
