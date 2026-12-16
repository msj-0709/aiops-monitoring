"""화면 조각(HTML)과 스타일. app.py가 st.html로 그립니다.

클라우드 관리 콘솔의 관례를 따랐습니다: 밝은 바탕, 제목 줄이 있는 흰 컨테이너, 키-값 요약,
상태 표시(아이콘 + 글자)가 들어간 표. 색은 상태를 알릴 때만 씁니다.
"""
from html import escape

import pandas as pd

BG = "#F7F8F9"
SURFACE = "#FFFFFF"
LINE = "#D5DBE1"      # 컨테이너 테두리
DIVIDER = "#E9EBED"   # 표 안쪽 구분선
INK = "#0F1B2A"
MUTED = "#5F6B7A"
BLUE = "#0972D3"      # 지표 선, 링크, 주요 버튼
RED = "#D91515"       # 경보
GREEN = "#037F0C"     # 정상
ORANGE = "#C9580A"    # 평소 범위 상한(임계선)
BAND = "#F4E3C1"      # 실제 장애 구간 음영
NAVY = "#0F1B2A"      # 상단 막대

METRIC_LABELS = {"cpu_usage": "CPU", "memory_usage": "메모리"}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&family=Open+Sans:wght@400;600;700&display=swap');
/* 자동 갱신 때 화면이 흐려졌다 돌아오는 깜빡임을 없앰 */
[data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}
[data-testid="stElementContainer"], [data-testid="stVerticalBlock"], [data-testid="stPlotlyChart"] {{ transition: none !important; }}
[data-testid="stStatusWidget"] {{ visibility: hidden !important; }}
html, body, .stApp, [class*="st-"], button, input, textarea {{
  font-family: 'Open Sans', 'Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
}}
/* 위 규칙이 Streamlit의 아이콘 글꼴까지 바꾸면 아이콘이 'dashboard' 같은 글자로 보이므로 되돌림 */
[data-testid="stIconMaterial"], [class*="material-symbols"], [class*="material-icons"] {{
  font-family: 'Material Symbols Rounded', 'Material Symbols Outlined', 'Material Icons' !important;
}}
.block-container {{ padding-top: 2.6rem; max-width: 1360px; }}
[data-testid="stPlotlyChart"] {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; padding: 6px 8px; }}
.stButton button, .stDownloadButton button {{ border-radius: 20px; font-weight: 700; }}
.ao {{ color: {INK}; font-size: 14px; line-height: 1.5; font-variant-numeric: tabular-nums; }}
.ao * {{ box-sizing: border-box; }}

/* 상단 막대 */
.ao-top {{ display: flex; align-items: center; justify-content: space-between; background: {NAVY}; color: #fff;
          border-radius: 8px; padding: 10px 18px; }}
.ao-top .name {{ font-size: 16px; font-weight: 700; }}
.ao-top .right {{ display: flex; align-items: center; font-size: 13px; }}
.ao-top .right span {{ padding: 0 14px; border-left: 1px solid #414D5C; color: #D1D5DB; }}
.ao-top .right span:first-child {{ border-left: none; }}
.ao-top .right b {{ color: #fff; font-weight: 700; }}
.ao-dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #29AD32; margin-right: 7px; }}
.ao-dot.off {{ background: #8C96A3; }}

/* 컨테이너 */
.ao-c {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; }}
.ao-c > .h {{ padding: 14px 20px 2px; }}
.ao-c > .h .t {{ font-size: 18px; font-weight: 700; color: {INK}; }}
.ao-c > .h .d {{ font-size: 13px; color: {MUTED}; }}
.ao-c > .b {{ padding: 10px 20px 16px; }}
/* 화면을 확대해 폭이 좁아지면 표가 잘리지 않고 카드 안에서 좌우로 넘겨 볼 수 있게 함 */
.ao-c > .b {{ overflow-x: auto; }}
.ao-c {{ max-width: 100%; }}
.ao-gap {{ height: 18px; }}
.ao-page {{ font-size: 24px; font-weight: 700; color: {INK}; margin: 6px 0 2px; }}
.ao-page-sub {{ font-size: 14px; color: {MUTED}; margin-bottom: 14px; }}
.ao-brand {{ font-size: 17px; font-weight: 700; color: {INK}; padding: 4px 0 10px; }}

/* 키-값 요약 */
.ao-kv {{ display: grid; grid-template-columns: repeat(4, 1fr); }}
.ao-kv > div {{ padding: 0 20px; border-left: 1px solid {DIVIDER}; }}
.ao-kv > div:first-child {{ padding-left: 0; border-left: none; }}
.ao-kv .k {{ font-size: 13px; color: {MUTED}; }}
.ao-kv .v {{ font-size: 24px; font-weight: 700; color: {INK}; }}
.ao-kv .v.alarm {{ color: {RED}; }}

/* 상태 표시 */
.ao-st {{ display: inline-flex; align-items: center; gap: 5px; font-weight: 400; white-space: nowrap; }}
.ao-st svg {{ width: 15px; height: 15px; flex: none; }}
.ao-st.alarm {{ color: {RED}; }}
.ao-st.ok {{ color: {GREEN}; }}
.ao-st.na {{ color: {MUTED}; }}

/* 서비스별 이상 시간표 */
.ao-tl .row {{ display: flex; align-items: center; gap: 12px; padding: 7px 0; }}
.ao-tl .nm {{ flex: 0 0 118px; font-size: 14px; font-weight: 600; color: {INK}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ao-tl .track {{ position: relative; flex: 1 1 auto; height: 20px; background: #EEF1F4; border-radius: 4px; overflow: hidden; }}
.ao-tl .track span {{ position: absolute; top: 0; bottom: 0; background: {RED}; }}
.ao-tl .sum {{ flex: 0 0 74px; text-align: right; font-size: 13px; color: {MUTED}; white-space: nowrap; }}
.ao-tl .sum.over {{ color: {RED}; font-weight: 700; }}
.ao-tl .axis {{ display: flex; justify-content: space-between; margin: 2px 86px 0 130px; font-size: 12px; color: {MUTED}; }}
.ao-tl .key {{ display: flex; gap: 16px; margin-top: 10px; font-size: 12px; color: {MUTED}; }}
.ao-tl .key i {{ display: inline-block; width: 14px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }}

/* 표 */
.ao-table {{ width: 100%; border-collapse: collapse; font-size: 14px; color: {INK}; }}
.ao-table th {{ text-align: left; font-weight: 700; color: {INK}; padding: 8px 14px; border-bottom: 1px solid {LINE}; white-space: nowrap; }}
.ao-table td {{ text-align: left; padding: 10px 14px; border-bottom: 1px solid {DIVIDER}; vertical-align: middle; }}
.ao-table th:first-child, .ao-table td:first-child {{ padding-left: 0; }}
.ao-table tr:last-child td {{ border-bottom: none; }}
.ao-table .num {{ text-align: right; }}
.ao-table tr.sel td {{ background: #F0F7FF; }}
.ao-table tr.sel td:first-child {{ box-shadow: inset 3px 0 0 {BLUE}; padding-left: 10px; }}
.ao-table tr.pick td {{ background: #F0F7FF; font-weight: 700; }}
.ao-table .over {{ color: {RED}; font-weight: 700; }}
.ao-table .mut {{ color: {MUTED}; }}
.ao-table th.grp {{ text-align: center; border-left: 1px solid {DIVIDER}; }}
.ao-table td.sep, .ao-table th.sep {{ border-left: 1px solid {DIVIDER}; }}
.ao-table .name {{ color: {BLUE}; font-weight: 600; }}
.ao-table svg.spark {{ display: block; width: 130px; height: 24px; }}
.ao-table td {{ white-space: nowrap; }}
.ao-table td.wrap {{ white-space: normal; overflow-wrap: break-word; width: 100%; }}
.ao-empty {{ color: {MUTED}; padding: 8px 0; }}

/* 사용률 막대: 채워진 길이가 현재 값, 세로선이 평소 범위 상한 */
.ao-use {{ display: flex; align-items: center; gap: 10px; }}
.ao-use .n {{ width: 54px; text-align: right; font-weight: 700; font-size: 15px; }}
.ao-use .n.over {{ color: {RED}; }}
.ao-g {{ position: relative; width: 120px; height: 10px; background: {DIVIDER}; border-radius: 5px; flex: none; }}
.ao-g .bar {{ position: absolute; left: 0; top: 0; bottom: 0; background: {BLUE}; border-radius: 5px; }}
.ao-g.over .bar {{ background: {RED}; }}
.ao-g .lim {{ position: absolute; top: -4px; bottom: -4px; width: 2px; background: {INK}; }}
.ao-use svg.spark {{ width: 96px; height: 24px; flex: none; }}
.ao-big {{ font-size: 44px; font-weight: 700; line-height: 1.1; color: {INK}; }}
.ao-big.over {{ color: {RED}; }}
.ao-g.wide {{ width: 100%; height: 14px; border-radius: 7px; margin: 12px 0 8px; }}
.ao-g.wide .bar {{ border-radius: 7px; }}
.ao-g.wide .lim {{ top: -5px; bottom: -5px; width: 3px; }}
.ao-svc {{ display: flex; align-items: center; gap: 16px; margin: 4px 0 14px; }}
.ao-svc .nm {{ font-size: 28px; font-weight: 700; color: {INK}; }}
.ao-svc .st {{ font-size: 15px; }}

/* 전체 서비스 작은 그래프 */
.ao-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px 18px; }}
.ao-mini .top {{ display: flex; justify-content: space-between; align-items: baseline; }}
.ao-mini .nm {{ font-size: 13px; font-weight: 600; color: {INK}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ao-mini .val {{ font-size: 16px; font-weight: 700; }}
.ao-mini .val.over {{ color: {RED}; }}
.ao-mini svg {{ display: block; width: 100%; height: 64px; border-bottom: 1px solid {DIVIDER}; }}
.ao-mini .ax {{ display: flex; justify-content: space-between; font-size: 11px; color: {MUTED}; }}
@media (max-width: 1000px) {{ .ao-grid {{ grid-template-columns: repeat(2, 1fr); }} }}

/* 레포트 */
.ao-report h3 {{ font-size: 13px; font-weight: 400; color: {MUTED}; margin: 14px 0 2px; padding: 0; }}
.ao-report h3:first-child {{ margin-top: 0; }}
.ao-report .cause {{ font-size: 16px; font-weight: 700; }}
.ao-report ul {{ margin: 2px 0 0; padding-left: 20px; }}
.ao-report li {{ margin: 3px 0; }}
.ao-report .src {{ font-weight: 700; }}
.ao-report .other {{ border-top: 1px solid {DIVIDER}; margin-top: 14px; padding-top: 12px; }}
.ao-flash {{ border: 1px solid #8D6605; background: #FFFCE9; color: {INK}; border-radius: 8px; padding: 8px 14px; margin-bottom: 12px; }}
.ao-row {{ display: grid; grid-template-columns: 110px 1fr; gap: 10px; padding: 6px 0; border-bottom: 1px solid {DIVIDER}; }}
.ao-row:last-child {{ border-bottom: none; }}
.ao-row .k {{ color: {MUTED}; }}
.ao-check {{ display: flex; gap: 10px; align-items: flex-start; padding: 7px 0; border-bottom: 1px solid {DIVIDER}; }}
.ao-check:last-child {{ border-bottom: none; }}
.ao-check .txt {{ color: {INK}; }}
.ao-note {{ color: {MUTED}; font-size: 13px; margin: 6px 0; }}
.ao-legend {{ color: {MUTED}; font-size: 13px; margin: 4px 0 6px; }}
.ao-legend i {{ display: inline-block; vertical-align: middle; margin: 0 6px 2px 14px; }}
.ao-legend i:first-child {{ margin-left: 0; }}
</style>
"""

ICONS = {
    "alarm": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><circle cx="8" cy="8" r="6.5"/><path d="M5.5 5.5l5 5M10.5 5.5l-5 5"/></svg>',
    "ok": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><circle cx="8" cy="8" r="6.5"/><path d="M5 8.2l2 2 4-4.2"/></svg>',
    "na": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><circle cx="8" cy="8" r="6.5"/><path d="M5 8h6"/></svg>',
}


def pct(value):
    return "–" if pd.isna(value) else f"{value * 100:.1f}%"


class Html(str):
    """이미 HTML인 값 (표에 넣을 때 다시 이스케이프하지 않음)."""


def status(kind, text):
    """상태 표시: 아이콘과 글자를 함께 (색만으로 구분하지 않음)."""
    return Html(f'<span class="ao-st {kind}">{ICONS[kind]}{escape(text)}</span>')


def data_table(title, df, description="", numeric=(), wrap=(), empty="표시할 내용이 없습니다.", html=()):
    """일반 표. numeric 컬럼은 오른쪽 정렬, wrap 컬럼은 줄바꿈 허용.

    html 컬럼의 값은 status()로 만든 HTML이라 그대로 넣습니다. (pandas가 문자열 컬럼을 일반 문자열로 바꾸면
    Html 표시가 사라져 태그가 글자로 보이므로, 컬럼 이름으로 따로 알려 줍니다.)"""
    if df is None or len(df) == 0:
        return container(title, f'<div class="ao-empty">{escape(empty)}</div>', description)
    head = "".join(f'<th class="{"num" if c in numeric else ""}">{escape(str(c))}</th>' for c in df.columns)
    rows = []
    for record in df.itertuples(index=False):
        cells = ""
        for column, value in zip(df.columns, record):
            cls = "num" if column in numeric else ("wrap" if column in wrap else "")
            text = value if isinstance(value, Html) or column in html else escape("" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value))
            cells += f'<td class="{cls}">{text}</td>'
        rows.append(f"<tr>{cells}</tr>")
    return container(title, f'<table class="ao-table"><tr>{head}</tr>{"".join(rows)}</table>', description)


def key_values(title, items, description=""):
    """키-값 요약 한 줄. items: [(이름, 값)]"""
    body = '<div class="ao-kv">' + "".join(f'<div><div class="k">{escape(str(k))}</div><div class="v">{escape(str(v))}</div></div>' for k, v in items) + "</div>"
    return container(title, body, description)


def container(title, body, description=""):
    desc = f'<div class="d">{escape(description)}</div>' if description else ""
    return f'<div class="ao ao-c"><div class="h"><div class="t">{escape(title)}</div>{desc}</div><div class="b">{body}</div></div>'


def gap():
    return '<div class="ao-gap"></div>'


def note(text):
    return f'<div class="ao ao-note">{escape(text)}</div>'


def topbar(latest, backend, window, receiving=True):
    """상단 막대: 화면 이름, 수신 상태, 조회 구간, 최신 데이터 시각.

    receiving: True면 새 데이터가 들어오는 중, False면 한동안 새 데이터가 없음, None이면 아직 판단 전."""
    if latest is None:
        live = '<span><i class="ao-dot off"></i>데이터 대기 중</span>'
        clock = ""
    else:
        if receiving:
            live = '<span><i class="ao-dot"></i>실시간 수신 중</span>'
        elif receiving is None:
            live = '<span><i class="ao-dot off"></i>수신 확인 중</span>'
        else:
            live = '<span><i class="ao-dot off"></i>수신 멈춤 (새 데이터 없음)</span>'
        clock = f'<span>데이터 시각 <b>{latest:%Y-%m-%d %H:%M}</b> UTC</span>'
    return (f'<div class="ao ao-top"><div class="name">MicroSS 서비스 모니터링</div>'
            f'<div class="right">{live}<span>최근 {int(window)}분</span><span>{escape(backend)}</span>{clock}</div></div>')


def current_state(detected):
    """서비스별 최신 시점의 행과, 지금 경보 상태인 서비스 목록."""
    latest = detected["time"].max()
    last = detected.sort_values("time").groupby("service").tail(1).set_index("service").sort_index()
    alarms = [s for s, row in last.iterrows() if bool(row["pred"]) and row["time"] == latest]
    return last, alarms


def summary(detected, events, criteria, open_count=None):
    last, alarms = current_state(detected)
    items = [("경보 상태", f'<div class="v{" alarm" if alarms else ""}">{len(alarms)}</div>'),
             ("정상", f'<div class="v">{len(last) - len(alarms)}</div>'),
             ("처리할 경보" if open_count is not None else "탐지된 이상 구간", f'<div class="v">{len(events) if open_count is None else open_count}</div>'),
             ("탐지 기준", f'<div style="font-weight:700;padding-top:6px">{escape(criteria)}</div>')]
    body = '<div class="ao-kv">' + "".join(f'<div><div class="k">{k}</div>{v}</div>' for k, v in items) + "</div>"
    return container("요약", body)


def _sparkline(values, upper):
    values = [v for v in values if not pd.isna(v)]
    if len(values) < 2:
        return ""
    lo, hi = min(values + [upper]), max(values + [upper])
    span = (hi - lo) or 1.0
    y = lambda v: 22 - (v - lo) / span * 20
    points = " ".join(f"{i / (len(values) - 1) * 130:.1f},{y(v):.1f}" for i, v in enumerate(values))
    return (f'<svg class="spark" viewBox="0 0 130 24" preserveAspectRatio="none">'
            f'<line x1="0" x2="130" y1="{y(upper):.1f}" y2="{y(upper):.1f}" stroke="{ORANGE}" stroke-width="1" stroke-dasharray="3 3"/>'
            f'<polyline points="{points}" fill="none" stroke="{BLUE}" stroke-width="1.5"/></svg>')


def usage(value, upper, over, spark=""):
    """현재 값 + 막대(세로선이 상한) + 작은 추이."""
    if pd.isna(value):
        return "–"
    width = max(0.0, min(float(value), 1.0)) * 100
    limit = max(0.0, min(float(upper), 1.0)) * 100
    cls = " over" if over else ""
    return (f'<div class="ao-use"><div class="n{cls}">{pct(value)}</div>'
            f'<div class="ao-g{cls}" title="상한 {pct(upper)}"><div class="bar" style="width:{width:.1f}%"></div>'
            f'<div class="lim" style="left:{limit:.1f}%"></div></div>{spark}</div>')


def service_table(detected, metrics, selected=None, points=60, muted=(), compact=False):
    """서비스 목록 표: 상태와, 지표마다 현재 값·막대·최근 추이."""
    last, alarms = current_state(detected)
    head = "<tr><th>서비스</th><th>상태</th>" + "".join(f"<th>{METRIC_LABELS.get(m, m)} 사용률</th>" for m in metrics) + "</tr>"
    rows = []
    for service, row in last.iterrows():
        alarm = service in alarms
        state = status("na", "알림 끔") if service in muted else (status("alarm", "경보 상태") if alarm else status("ok", "정상"))
        cells = f'<td class="name">{escape(str(service))}</td><td>{state}</td>'
        history = detected[detected["service"] == service].sort_values("time")
        for m in metrics:
            over = bool(row[f"over_{m}"]) and alarm
            spark = _sparkline(list(history[m].tail(points)), float(row[f"upper_{m}"]))
            cells += f'<td>{usage(row[m], row[f"upper_{m}"], over, spark)}</td>'
        rows.append(f'<tr class="{"sel" if service == selected else ""}">{cells}</tr>')
    return container(f"서비스 ({len(last)})", f'<table class="ao-table">{head}{"".join(rows)}</table>',
                     "막대의 길이가 지금 사용률, 막대 위 세로선이 평소 범위 상한입니다. 세로선을 넘으면 경보 상태입니다.")


def metric_grid(detected, metric, window_minutes):
    """모든 서비스의 한 지표를 작은 그래프로 한꺼번에."""
    latest = detected["time"].max()
    recent = detected[detected["time"] >= latest - pd.Timedelta(minutes=window_minutes)]
    start = recent["time"].min()
    span = max((latest - start).total_seconds(), 1.0)
    tiles = []
    for service, group in recent.groupby("service"):
        group = group.sort_values("time")
        values = group[metric].astype(float)
        upper = float(group[f"upper_{metric}"].iloc[-1])
        lo, hi = min(values.min(), upper), max(values.max(), upper)
        pad = (hi - lo) * 0.12 or 0.01
        lo, hi = lo - pad, hi + pad
        x = lambda t: (t - start).total_seconds() / span * 200
        y = lambda v: 62 - (v - lo) / (hi - lo) * 60
        line = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in zip(group["time"], values))
        dots = "".join(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="2.6" fill="{RED}"/>'
                       for t, v, o in zip(group["time"], values, group[f"over_{metric}"]) if o)
        over_now = bool(group[f"over_{metric}"].iloc[-1])
        tiles.append(f'<div class="ao-mini"><div class="top"><div class="nm">{escape(str(service))}</div>'
                     f'<div class="val{" over" if over_now else ""}">{pct(values.iloc[-1])}</div></div>'
                     f'<svg viewBox="0 0 200 64" preserveAspectRatio="none">'
                     f'<line x1="0" x2="200" y1="{y(upper):.1f}" y2="{y(upper):.1f}" stroke="{ORANGE}" stroke-width="1" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/>'
                     f'<polyline points="{line}" fill="none" stroke="{BLUE}" stroke-width="1.6" vector-effect="non-scaling-stroke"/>{dots}</svg>'
                     f'<div class="ax"><span>{start:%H:%M}</span><span>상한 {pct(upper)}</span><span>{latest:%H:%M}</span></div></div>')
    label = METRIC_LABELS.get(metric, metric)
    return container(f"전체 서비스 {label} 사용률", f'<div class="ao-grid">{"".join(tiles)}</div>',
                     f"최근 {int(window_minutes)}분입니다. 점선은 평소 범위 상한, 빨간 점은 상한을 넘은 시점입니다.")


def alarm_history(events, latest, gap_minutes, limit=8):
    """상태 변화 기록."""
    rows = []
    for _, e in events.iterrows():
        metric = METRIC_LABELS.get(e["peak_metric"], e["peak_metric"])
        recorded = f" 실제 장애 기록: {e['actual_type']}." if isinstance(e["actual_type"], str) else ""
        rows.append((e["start"], status("alarm", "경보 상태"), e["service"], f"{metric} {pct(e['peak_value'])} (상한 {pct(e['peak_upper'])}).{recorded}"))
        if latest - e["end"] > pd.Timedelta(minutes=gap_minutes):
            rows.append((e["end"] + pd.Timedelta(minutes=gap_minutes / 2), status("ok", "정상"), e["service"], f"{int(e['points'])}개 시점 뒤 평소 범위로 복귀."))
    if not rows:
        return container("상태 변화 기록", '<div class="ao-empty">아직 경보가 없습니다.</div>')
    rows.sort(key=lambda r: r[0], reverse=True)
    body = "".join(f'<tr><td class="mut">{t:%H:%M}</td><td>{state}</td><td class="wrap"><span class="name">{escape(str(service))}</span><br>'
                   f'<span class="mut">{escape(text)}</span></td></tr>' for t, state, service, text in rows[:limit])
    return container(f"상태 변화 기록 ({len(rows)})", f'<table class="ao-table"><tr><th>시각</th><th>상태</th><th>서비스와 내용</th></tr>{body}</table>')


def legend():
    return (f'<div class="ao ao-legend"><i style="width:18px;border-top:2px dashed {ORANGE}"></i>평소 범위 상한'
            f'<i style="width:9px;height:9px;border-radius:50%;background:{RED}"></i>탐지된 이상'
            f'<i style="width:16px;height:10px;background:{BAND}"></i>데이터에 기록된 실제 장애 구간</div>')


def score_summary(score, description):
    items = [("Precision", f"{score['Precision']:.3f}"), ("Recall", f"{score['Recall']:.3f}"),
             ("F1", f"{score['F1']:.3f}"), ("오탐 수", f"{score['오탐 수']:,}")]
    body = '<div class="ao-kv">' + "".join(f'<div><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in items) + "</div>"
    return container("현재 기준의 성능", body, description)


def alarm_timeline(recent, latest, window, step_minutes=1):
    """서비스마다 한 줄씩, 최근 구간에서 평소 범위를 넘은 시간을 빨간 띠로 표시."""
    if recent is None or len(recent) == 0:
        return container("서비스별 이상 발생 시각", '<div class="ao-empty">아직 들어온 데이터가 없습니다.</div>')
    end = pd.Timestamp(latest) + pd.Timedelta(minutes=step_minutes)
    start = pd.Timestamp(latest) - pd.Timedelta(minutes=window)
    span = (end - start).total_seconds()
    rows = []
    for service, group in recent.sort_values("time").groupby("service"):
        times = [pd.Timestamp(t) for t in group.loc[group["pred"].astype(bool), "time"]]
        bars, run_start, previous = [], None, None
        for t in times + [None]:
            if run_start is not None and (t is None or (t - previous).total_seconds() > step_minutes * 60 * 1.5):
                left = max(0.0, (run_start - start).total_seconds() / span * 100)
                width = max(0.5, (previous - run_start).total_seconds() / span * 100 + step_minutes * 60 / span * 100)
                bars.append(f'<span style="left:{left:.2f}%;width:{min(width, 100 - left):.2f}%" '
                            f'title="{run_start:%H:%M} ~ {previous + pd.Timedelta(minutes=step_minutes):%H:%M}"></span>')
                run_start = None
            if t is not None and run_start is None:
                run_start = t
            previous = t
        total = len(times) * step_minutes
        summary = f'<div class="sum over">이상 {total}분</div>' if total else '<div class="sum">정상</div>'
        rows.append(f'<div class="row"><div class="nm">{escape(str(service))}</div><div class="track">{"".join(bars)}</div>{summary}</div>')
    middle = start + (end - start) / 2
    axis = f'<div class="axis"><span>{start:%H:%M}</span><span>{middle:%H:%M}</span><span>{pd.Timestamp(latest):%H:%M}</span></div>'
    key = ('<div class="key"><span><i style="background:' + RED + '"></i>평소 범위를 넘은 시간</span>'
           '<span><i style="background:#EEF1F4"></i>정상</span></div>')
    return container("서비스별 이상 발생 시각", f'<div class="ao-tl">{"".join(rows)}{axis}{key}</div>',
                     f"최근 {window}분 동안 어느 서비스가 언제 평소 범위를 넘었는지 보여줍니다. 왼쪽이 과거, 오른쪽 끝이 지금입니다.")


def confusion_table(score):
    body = (f'<table class="ao-table"><tr><th></th><th class="num">이상으로 판단</th><th class="num">정상으로 판단</th></tr>'
            f'<tr><td>실제 장애</td><td class="num">{score["정탐 수"]:,}</td><td class="num">{score["미탐 수"]:,}</td></tr>'
            f'<tr><td>실제 정상</td><td class="num">{score["오탐 수"]:,}</td><td class="num">{score["정상 판정 수"]:,}</td></tr></table>')
    return container("혼동 행렬", body)


def k_table(comparison, k, footnote=""):
    """두 방식을 K별로 나란히. 지금 고른 K의 줄을 강조."""
    names = list(dict.fromkeys(comparison["방식"]))
    head1 = '<tr><th rowspan="2">K</th>' + "".join(f'<th class="grp" colspan="4">{escape(n)}</th>' for n in names) + "</tr>"
    head2 = "<tr>" + "".join('<th class="num sep">Precision</th><th class="num">Recall</th><th class="num">F1</th><th class="num">오탐 수</th>' for _ in names) + "</tr>"
    body = []
    for value in sorted(comparison["K"].unique()):
        cells = ""
        for n in names:
            row = comparison[(comparison["방식"] == n) & (comparison["K"] == value)].iloc[0]
            cells += (f'<td class="num sep">{row["Precision"]:.3f}</td><td class="num">{row["Recall"]:.3f}</td>'
                      f'<td class="num">{row["F1"]:.3f}</td><td class="num">{int(row["오탐 수"]):,}</td>')
        body.append(f'<tr class="{"pick" if value == k else ""}"><td>{value:g}</td>{cells}</tr>')
    return container("방식과 K값 비교", f'<table class="ao-table">{head1}{head2}{"".join(body)}</table>', footnote)


def facts(event, context, title="분석 대상", description="AI에 주는 수치입니다.", extra_rows=()):
    rows = [("서비스", escape(str(event["service"])))]
    if extra_rows:
        rows += [(escape(str(k)), escape(str(v))) for k, v in extra_rows]
    else:
        rows.append(("구간", f'{pd.Timestamp(event["start"]):%Y-%m-%d %H:%M} ~ {pd.Timestamp(event["end"]):%H:%M} ({int(event["points"])}개 시점)'))
    for line in context["metric_lines"]:
        name, rest = line.split(":", 1)
        state = status("alarm", "기준 초과") if "기준 초과" in rest else status("ok", "기준 이내")
        rows.append((escape(name), f'{escape(rest.rsplit("(", 1)[0].strip())} {state}'))
    actual = event.get("actual_type")
    rows.append(("장애 기록", escape(actual) if isinstance(actual, str) else '<span style="color:%s">이 구간에는 기록된 장애가 없습니다</span>' % MUTED))
    body = "".join(f'<div class="ao-row"><div class="k">{k}</div><div>{v}</div></div>' for k, v in rows)
    return container(title, body, description)


def log_table(logs, description=""):
    if len(logs) == 0:
        return container("입력 로그 (0)", '<div class="ao-empty">이 시간대에 수집된 로그가 없습니다.</div>', description)
    rows = []
    for row in logs.itertuples():
        repeat = f' <span class="mut">(같은 유형 {row.count}건)</span>' if row.count > 1 else ""
        rows.append(f'<tr><td><b>{row.log_id}</b></td><td class="mut">{pd.Timestamp(row.time):%H:%M:%S}</td><td>{escape(str(row.service))}</td>'
                    f'<td>{escape(str(row.level))}</td><td class="wrap">{escape(str(row.content))}{repeat}</td></tr>')
    table = f'<table class="ao-table"><tr><th>ID</th><th>시각</th><th>서비스</th><th>수준</th><th>내용</th></tr>{"".join(rows)}</table>'
    return container(f"입력 로그 ({len(logs)})", table, description)


def _evidence(candidate):
    items = []
    for evidence in candidate.get("evidence", []) or []:
        source = f"로그 {evidence.get('log_id')}" if evidence.get("type") == "log" else "수치"
        items.append(f'<li><span class="src">{escape(str(source))}</span>: {escape(str(evidence.get("quote", "")))}</li>')
    return "<ul>" + "".join(items) + "</ul>" if items else '<div class="ao-note">제시된 근거가 없습니다.</div>'


def report(result):
    """원인 후보 → 판단 근거 → 확신도 → 권장 조치."""
    candidates = result.get("cause_candidates") or []
    out = ['<div class="ao-report">']
    if result.get("insufficient_evidence"):
        out.append('<div class="ao-flash">근거가 부족해 원인 판단을 보류했습니다.</div>')
    if result.get("summary"):
        out.append(f'<h3>요약</h3><div>{escape(str(result["summary"]))}</div>')
    for i, candidate in enumerate(candidates):
        title = "원인 후보" if i == 0 else f"다른 후보 {i}"
        out.append(f'<div class="{"" if i == 0 else "other"}"><h3>{title}</h3>'
                   f'<div class="cause">{escape(str(candidate.get("cause", "")))}</div>'
                   f'<h3>판단 근거</h3>{_evidence(candidate)}'
                   f'<h3>확신도</h3><div>{escape(str(candidate.get("confidence", "") or "–"))}</div></div>')
    actions = result.get("recommended_actions") or []
    if actions:
        out.append("<h3>권장 조치</h3><ul>" + "".join(f"<li>{escape(str(a))}</li>" for a in actions) + "</ul>")
    out.append("</div>")
    return container("원인 분석 레포트", "".join(out))


def checks(citations, comparison, consistency):
    """검증 결과: 인용, 정답 비교, 반복 일관성."""
    def line(kind, label, text):
        return f'<div class="ao-check">{status(kind, label)}<div class="txt">{text}</div></div>'
    rows = []
    if len(citations):
        ok = int(citations["원문과 일치"].sum())
        rows.append(line("ok" if ok == len(citations) else "alarm", "인용 검증", f"로그 인용 {len(citations)}건 중 {ok}건이 실제 입력 로그와 일치합니다."))
        for _, c in citations[~citations["원문과 일치"]].iterrows():
            rows.append(line("alarm", str(c["로그 ID"]), f'{escape(c["판정"])}: "{escape(str(c["인용문"])[:80])}"'))
    else:
        rows.append(line("na", "인용 검증", "AI가 인용한 로그가 없습니다."))
    if comparison:
        rows.append(line("ok" if comparison["일치"] else "alarm", "정답 비교",
                         f'실제 장애 유형은 {escape(comparison["실제 장애 유형"])}, AI의 1순위 분류는 {escape(comparison["AI 1순위 분류"])}입니다.'))
    else:
        rows.append(line("na", "정답 비교", "이 구간에는 기록된 장애 유형이 없어 비교하지 않았습니다."))
    if consistency is not None:
        rows.append(line("ok" if consistency["consistent"] else "alarm", "반복 일관성",
                         f'{len(consistency["categories"])}회 반복한 1순위 분류: {escape(", ".join(consistency["categories"]))}'))
    return container("검증", "".join(rows), "이 설명을 믿을 수 있는지 확인한 결과입니다.")


def page_title(title, subtitle=""):
    sub = f'<div class="ao-page-sub">{escape(subtitle)}</div>' if subtitle else ""
    return f'<div class="ao"><div class="ao-page">{escape(title)}</div>{sub}</div>'


def service_heading(service, state_html, subtitle=""):
    """서비스 상세 쪽의 머리말: 서비스 이름과 지금 상태."""
    sub = f'<div class="ao-page-sub">{escape(subtitle)}</div>' if subtitle else ""
    return f'<div class="ao"><div class="ao-svc"><div class="nm">{escape(str(service))}</div><div class="st">{state_html}</div></div>{sub}</div>'


def gauge_card(title, value, upper, center, over):
    """지표 하나의 지금 값을 크게: 숫자, 막대(세로선이 상한), 평소 수준."""
    if pd.isna(value):
        return container(title, '<div class="ao-empty">아직 값이 없습니다.</div>')
    width = max(0.0, min(float(value), 1.0)) * 100
    limit = max(0.0, min(float(upper), 1.0)) * 100
    cls = " over" if over else ""
    gap_text = f"상한보다 {pct(value - upper)}p 높습니다" if over else f"상한까지 {pct(upper - value)}p 남았습니다"
    body = (f'<div class="ao-big{cls}">{pct(value)}</div>'
            f'<div class="ao-g wide{cls}"><div class="bar" style="width:{width:.1f}%"></div><div class="lim" style="left:{limit:.1f}%"></div></div>'
            f'<div class="ao-note">평소 중심 {pct(center)}, 상한 {pct(upper)}. {gap_text.replace("%p", "%p")}</div>')
    return container(title, body)
