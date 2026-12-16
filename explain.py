"""생성형 AI 원인 설명: 프롬프트 구성, OpenAI 호출, 인용 검증, 레포트 작성."""
import json
import re

import pandas as pd

# 장애 원인이 그대로 적혀 있는 '장애 주입' 로그 (정답 누출 여부를 실험할 때 제외)
INJECTION_PATTERN = r"^\[(?:memory_anomalies|cpu_anomalies|normal memory freed label)\]"
CATEGORIES = ["memory", "cpu", "disk", "network", "application", "unknown"]
ACTUAL_TO_CATEGORY = {"memory_anomalies": "memory", "cpu_anomalies": "cpu"}
METRIC_LABELS = {"cpu_usage": "CPU 사용률", "memory_usage": "메모리 사용률"}

SYSTEM_PROMPT = """당신은 마이크로서비스 운영자를 돕는 장애 분석 보조자입니다. 아래 규칙을 반드시 지키세요.

1. 제공된 수치와 로그만 근거로 사용합니다. 제공되지 않은 사실은 추측해서 쓰지 않습니다.
2. 로그를 근거로 쓸 때는 로그 ID(예: L3)와 그 로그 원문의 일부를 글자 그대로 인용합니다.
3. 근거가 부족하면 원인을 단정하지 않습니다. insufficient_evidence를 true로 하고 확신도를 "낮음"으로 합니다.
4. 한국어로, 아래 JSON 하나만 출력합니다. JSON 밖에는 아무것도 쓰지 않습니다.

{
  "summary": "한두 문장 요약",
  "insufficient_evidence": true 또는 false,
  "cause_candidates": [
    {
      "cause": "원인 후보를 한 문장으로",
      "category": "memory | cpu | disk | network | application | unknown 중 하나",
      "evidence": [
        {"type": "metric", "quote": "근거가 된 수치를 그대로"},
        {"type": "log", "log_id": "L3", "quote": "로그 원문의 일부를 그대로"}
      ],
      "confidence": "높음 | 중간 | 낮음 중 하나"
    }
  ],
  "recommended_actions": ["운영자가 바로 할 수 있는 조치"]
}

cause_candidates는 가능성이 높은 순서로 최대 3개까지 씁니다."""


def select_logs(logs, service, start, end, pad_minutes=10, exclude_injection=False, max_logs=40):
    """이상 구간 앞뒤의 로그를 골라 L1, L2 ... ID를 붙임. 같은 문장이 반복되면 한 줄로 묶음."""
    columns = ["log_id", "time", "service", "level", "content", "count"]
    if logs is None or len(logs) == 0:
        return pd.DataFrame(columns=columns)
    logs = logs.copy()
    logs["time"] = pd.to_datetime(logs["time"])
    pad = pd.Timedelta(minutes=pad_minutes)
    window = logs[(logs["time"] >= pd.Timestamp(start) - pad) & (logs["time"] <= pd.Timestamp(end) + pad)].copy()
    if exclude_injection:
        window = window[~window["content"].astype(str).str.contains(INJECTION_PATTERN, regex=True)]
    if window.empty:
        return pd.DataFrame(columns=columns)
    # 요청마다 달라지는 값(추적 ID, 토큰, 주소, 숫자)만 다른 반복 로그는 한 줄로 묶고 횟수를 남김
    window["pattern"] = (window["content"].astype(str)
                         .str.replace(r"'[^']*'", "'<값>'", regex=True)
                         .str.replace(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\S*", "<id>", regex=True)
                         .str.replace(r"=\S+", "=<값>", regex=True)
                         .str.replace(r"\b[0-9A-Za-z+/_-]{16,}=*", "<id>", regex=True)
                         .str.replace(r"\d+", "#", regex=True))
    grouped = (window.sort_values("time").groupby(["service", "level", "pattern"], as_index=False)
               .agg(time=("time", "first"), content=("content", "first"), count=("content", "size")))
    grouped["content"] = grouped["content"].astype(str).str.slice(0, 300)
    # 이상이 난 서비스의 로그를 먼저, 그 안에서는 오류·경고를 먼저 골라 정상 로그가 많아도 밀려나지 않게 함
    grouped["is_target"] = grouped["service"] == service
    grouped["severity"] = grouped["level"].astype(str).str.upper().map({"ERROR": 0, "CRITICAL": 0, "WARNING": 1, "WARN": 1}).fillna(2)
    grouped = grouped.sort_values(["is_target", "severity", "time"], ascending=[False, True, True]).head(max_logs)
    grouped = grouped.sort_values(["is_target", "time"], ascending=[False, True]).reset_index(drop=True)
    grouped["log_id"] = ["L" + str(i + 1) for i in range(len(grouped))]
    return grouped[columns]


def build_context(event, detected, metrics):
    """이상 구간의 수치 요약 (프롬프트와 화면에 같이 사용)."""
    block = detected[(detected["service"] == event["service"]) &
                     (detected["time"] >= event["start"]) & (detected["time"] <= event["end"])]
    lines = []
    for m in metrics:
        if block.empty:
            continue
        peak = block.loc[block[m].idxmax()]
        upper = float(peak[f"upper_{m}"])
        z = float(peak[f"z_{m}"])
        state = "기준 초과" if bool(block[f"over_{m}"].any()) else "기준 이내"
        lines.append(f"{METRIC_LABELS.get(m, m)}: 구간 최댓값 {peak[m]:.4f}, 평소 범위 상한 {upper:.4f}, "
                     f"중심값과의 거리는 퍼진 정도의 {z:+.1f}배 ({state})")
    return {"service": event["service"], "start": str(event["start"]), "end": str(event["end"]),
            "points": int(event["points"]), "metric_lines": lines}


def build_messages(context, logs):
    if len(logs):
        log_lines = "\n".join(
            f"[{row.log_id}] {row.time} | {row.service} | {row.level} | "
            + (f"(같은 유형 {row.count}건) " if row.count > 1 else "") + str(row.content)
            for row in logs.itertuples())
    else:
        log_lines = "(이 시간대에 수집된 로그가 없습니다)"
    user = (f"## 탐지된 이상\n- 서비스: {context['service']}\n- 구간: {context['start']} ~ {context['end']} "
            f"(이상으로 판단된 시점 {context['points']}개)\n\n## 수치\n"
            + "\n".join(f"- {line}" for line in context["metric_lines"])
            + f"\n\n## 같은 시간대의 로그 (이상 구간 앞뒤 포함)\n{log_lines}\n\n위 자료만 근거로 원인을 분석해 JSON으로 답하세요.")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def call_openai(messages, model, api_key):
    from openai import OpenAI  # 키가 있을 때만 필요하므로 여기서 불러옴
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(model=model, messages=messages)
    return response.choices[0].message.content


def call_anthropic(messages, model, api_key):
    """Claude API 호출. 별도 라이브러리 없이 requests로 보냄."""
    import requests
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": model, "max_tokens": 2000, "system": system, "messages": turns}, timeout=90)
    if response.status_code != 200:
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            detail = response.text
        raise RuntimeError(f"Claude API 오류 {response.status_code}: {detail[:300]}")
    return "".join(block.get("text", "") for block in response.json().get("content", []) if block.get("type") == "text")


def parse_report(text):
    """모델 응답에서 JSON 부분만 꺼내 dict로 변환."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("응답에서 JSON을 찾지 못했습니다.")
    report = json.loads(text[start:end + 1])
    report.setdefault("cause_candidates", [])
    report.setdefault("recommended_actions", [])
    report.setdefault("insufficient_evidence", False)
    report.setdefault("summary", "")
    return report


def _normalize(text):
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def verify_citations(report, logs):
    """AI가 인용한 로그 ID가 실제 입력에 있는지, 인용문이 그 로그 원문에 들어 있는지 확인."""
    by_id = {row.log_id: str(row.content) for row in logs.itertuples()} if len(logs) else {}
    rows = []
    for candidate in report.get("cause_candidates", []):
        for evidence in candidate.get("evidence", []) or []:
            if evidence.get("type") != "log":
                continue
            log_id = str(evidence.get("log_id") or "").strip().strip("[]")
            quote = str(evidence.get("quote") or "")
            exists = log_id in by_id
            quote_found = exists and bool(quote.strip()) and _normalize(quote) in _normalize(by_id[log_id])
            rows.append({"로그 ID": log_id or "(없음)", "인용문": quote, "입력에 존재": exists,
                         "원문과 일치": bool(quote_found),
                         "판정": "확인됨" if quote_found else ("인용문 불일치" if exists else "없는 로그 인용")})
    return pd.DataFrame(rows, columns=["로그 ID", "인용문", "입력에 존재", "원문과 일치", "판정"])


def top_category(report):
    candidates = report.get("cause_candidates") or []
    if report.get("insufficient_evidence") or not candidates:
        return "unknown"
    category = str(candidates[0].get("category", "unknown")).strip().lower()
    return category if category in CATEGORIES else "unknown"


def compare_with_actual(report, actual_type):
    """데이터에 기록된 실제 장애 유형과 AI의 1순위 원인 분류를 비교."""
    if not actual_type or actual_type not in ACTUAL_TO_CATEGORY:
        return None
    expected = ACTUAL_TO_CATEGORY[actual_type]
    predicted = top_category(report)
    return {"실제 장애 유형": actual_type, "AI 1순위 분류": predicted, "일치": predicted == expected}


def explain(context, logs, llm, repeats=1):
    """llm(messages) -> 응답 문자열. 같은 사례를 repeats회 반복해 일관성도 확인."""
    messages = build_messages(context, logs)
    reports, errors = [], []
    for _ in range(repeats):
        try:
            reports.append(parse_report(llm(messages)))
        except Exception as error:  # 응답 형식 오류나 API 오류를 화면에 보여주기 위해 모음
            errors.append(f"{type(error).__name__}: {error}")
    categories = [top_category(r) for r in reports]
    return {"messages": messages, "reports": reports, "errors": errors, "categories": categories,
            "consistent": len(set(categories)) <= 1 if categories else None}


def report_to_markdown(context, report, logs, citations, comparison=None, consistency=None, settings=None):
    out = ["# 이상 원인 분석 레포트", "",
           f"- 서비스: {context['service']}", f"- 구간: {context['start']} ~ {context['end']}"]
    if settings:
        out.append(f"- 탐지 기준: {settings}")
    out += ["", "## 수치"] + [f"- {line}" for line in context["metric_lines"]]
    out += ["", "## 요약", report.get("summary") or "(없음)"]
    if report.get("insufficient_evidence"):
        out += ["", "> 근거가 부족해 원인 판단을 보류했습니다."]
    out += ["", "## 원인 후보"]
    for i, candidate in enumerate(report.get("cause_candidates", []), 1):
        out += [f"### {i}. {candidate.get('cause', '')}", f"- 확신도: {candidate.get('confidence', '')}", "- 판단 근거:"]
        for evidence in candidate.get("evidence", []) or []:
            source = f"로그 {evidence.get('log_id')}" if evidence.get("type") == "log" else "수치"
            out.append(f"  - ({source}) {evidence.get('quote', '')}")
    out += ["", "## 권장 조치"] + [f"- {action}" for action in report.get("recommended_actions", [])]
    out += ["", "## 검증"]
    if len(citations):
        ok = int(citations["원문과 일치"].sum())
        out.append(f"- 로그 인용 {len(citations)}건 중 {ok}건이 실제 입력 로그와 일치")
        out += [f"  - {row['로그 ID']}: {row['판정']}" for _, row in citations.iterrows()]
    else:
        out.append("- 로그 인용 없음")
    if comparison:
        out.append(f"- 실제 장애 유형 {comparison['실제 장애 유형']} / AI 1순위 분류 {comparison['AI 1순위 분류']} → "
                   + ("일치" if comparison["일치"] else "불일치"))
    if consistency:
        out.append(f"- 반복 일관성: {consistency}")
    out += ["", "## 입력 로그"]
    out += [f"- [{row.log_id}] {row.time} | {row.service} | {row.level} | {row.content}" for row in logs.itertuples()] or ["- (없음)"]
    return "\n".join(out) + "\n"
