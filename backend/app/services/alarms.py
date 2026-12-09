"""경보 목록과 처리 상태, AI 원인 분석, 분석 레포트 이력."""
import pandas as pd

from ..core import explain as ex
from ..core import report_docx
from ..serialize import clean, series
from .monitoring import SHORT_LABELS, problem_id, problem_title, severity

INCIDENT_STATES = ["열림", "확인함", "해결됨"]


class NotFound(Exception):
    """요청한 경보나 레포트가 없음."""


class AnalysisError(Exception):
    """원인 분석을 실행할 수 없거나 AI 응답을 쓸 수 없음."""


def openai_llm(model, api_key):
    return lambda messages: ex.call_openai(messages, model, api_key)


class AlarmService:
    def __init__(self, store, settings, monitoring, env, llm_factory=openai_llm):
        self.store = store
        self.settings = settings
        self.monitoring = monitoring
        self.env = env
        self.llm_factory = llm_factory  # 시험할 때 가짜 응답으로 바꿀 수 있게 주입

    # -- 처리 상태 -----------------------------------------------------------
    def states(self):
        try:
            return self.store.get_state("incident")
        except Exception:
            return {}

    def _record(self, snap, event, states):
        saved = states.get(event["id"], {})
        d = snap.detection
        ongoing = snap.latest - pd.Timestamp(event["end"]) <= pd.Timedelta(minutes=d.gap_minutes)
        return {**event, "problem_id": problem_id(event), "title": problem_title(event), "severity": severity(event),
                "minutes": int(event["points"]) * d.minutes, "ongoing": bool(ongoing),
                "recovered": pd.Timestamp(event["end"]) + pd.Timedelta(minutes=d.minutes),
                "metric_label": SHORT_LABELS.get(event["peak_metric"], event["peak_metric"]),
                "status": saved.get("status", "열림"), "assignee": saved.get("assignee", ""), "note": saved.get("note", "")}

    def list(self, status=None):
        snap = self.monitoring.snapshot()
        if snap.empty or snap.events.empty:
            return {"items": [], "counts": {s: 0 for s in INCIDENT_STATES}, "total": 0}
        states = self.states()
        records = [self._record(snap, e.to_dict(), states) for _, e in snap.events.iterrows()]
        counts = {s: sum(r["status"] == s for r in records) for s in INCIDENT_STATES}
        items = [r for r in records if status in (None, "", "전체", r["status"])]
        return clean({"items": items, "counts": counts, "total": len(records)})

    def _find(self, alarm_id):
        snap = self.monitoring.snapshot()
        if not snap.empty and len(snap.events):
            match = snap.events[snap.events["id"] == alarm_id]
            if len(match):
                return snap, match.iloc[0].to_dict()
        raise NotFound(f"경보를 찾을 수 없습니다: {alarm_id}")

    def update(self, alarm_id, status, assignee, note):
        if status not in INCIDENT_STATES:
            raise ValueError(f"처리 상태는 {', '.join(INCIDENT_STATES)} 중 하나여야 합니다.")
        _, event = self._find(alarm_id)
        value = {"status": status, "assignee": (assignee or "").strip(), "note": (note or "").strip(),
                 "service": event["service"], "start": str(event["start"])}
        self.store.put_state("incident", alarm_id, value)
        return value

    # -- 경보 하나 -----------------------------------------------------------
    def _inputs(self, snap, event):
        """원인 분석에 쓰는 수치 요약과 로그."""
        d = snap.detection
        ai = self.settings.load()["ai"]
        pad_minutes = int(ai["pad_minutes"]) + d.minutes
        context = ex.build_context(event, snap.detected, list(d.metrics))
        pad = pd.Timedelta(minutes=pad_minutes)
        raw = self.store.fetch_logs(pd.Timestamp(event["start"]) - pad, pd.Timestamp(event["end"]) + pad)
        logs = ex.select_logs(raw, event["service"], event["start"], event["end"], pad_minutes=pad_minutes,
                              exclude_injection=bool(ai["exclude_injection"]))
        return context, logs, pad_minutes, ai

    def detail(self, alarm_id):
        snap, event = self._find(alarm_id)
        d = snap.detection
        record = self._record(snap, event, self.states())
        context, logs, pad_minutes, ai = self._inputs(snap, event)
        facts = []
        for line in context["metric_lines"]:
            name, rest = line.split(":", 1)
            facts.append({"label": name, "text": rest.rsplit("(", 1)[0].strip(), "over": "기준 초과" in rest})
        around = snap.detected[(snap.detected["service"] == event["service"])
                               & (snap.detected["time"] >= pd.Timestamp(event["start"]) - pd.Timedelta(minutes=60))
                               & (snap.detected["time"] <= pd.Timestamp(event["end"]) + pd.Timedelta(minutes=60))]
        earlier = self._reports_of(alarm_id)
        return clean({
            **record, "facts": facts, "metrics": list(d.metrics), "agg_minutes": d.minutes,
            "series": series(around.sort_values("time"), d.metrics),
            "logs": logs, "log_note": f"원인 분석에 쓰는 로그입니다. 경보 앞뒤 {pad_minutes}분을 봅니다."
                                      + (" 장애 주입 로그는 뺐습니다." if ai["exclude_injection"] else ""),
            "prompt": ex.build_messages(context, logs),
            "report": self._public(earlier[-1]) if earlier else None, "reports_total": len(earlier),
            "ai": {"ready": bool(self.env.openai_api_key), "model": self.model()}})

    def model(self):
        return self.env.openai_model or self.settings.load()["ai"]["model"]

    # -- AI 원인 분석 --------------------------------------------------------
    def analyze(self, alarm_id, api_key=None):
        key = api_key or self.env.openai_api_key
        if not key:
            raise AnalysisError("OpenAI API 키가 없습니다. 설정의 '알림과 AI'에서 키를 넣거나 서버 환경변수 OPENAI_API_KEY를 설정해 주세요.")
        snap, event = self._find(alarm_id)
        d = snap.detection
        record = self._record(snap, event, self.states())
        context, logs, _, ai = self._inputs(snap, event)
        model = self.model()
        result = ex.explain(context, logs, self.llm_factory(model, key), int(ai["repeats"]))
        if not result["reports"]:
            raise AnalysisError("AI 응답을 처리하지 못했습니다: " + " / ".join(result["errors"]))

        report = result["reports"][0]
        citations = ex.verify_citations(report, logs)
        comparison = ex.compare_with_actual(report, event.get("actual_type"))
        consistency = consistency_text = None
        if len(result["categories"]) > 1:
            consistency = {"consistent": bool(result["consistent"]), "categories": result["categories"]}
            consistency_text = ("일치" if result["consistent"] else "불일치") + f" (실행별 1순위 분류: {', '.join(result['categories'])})"
        handling = {"status": record["status"], "assignee": record["assignee"], "note": record["note"]}
        markdown = ex.report_to_markdown(context, report, logs, citations, comparison, consistency_text, d.criteria_text)
        payload = report_docx.make_payload(event, context, report, logs, citations, comparison, consistency_text, d.criteria_text,
                                           model, record["problem_id"], record["title"], record["severity"], d.minutes, handling)
        created = pd.Timestamp.now(tz="UTC")
        saved = {
            "key": f"{alarm_id}|{created:%Y%m%d%H%M%S}", "created": created.isoformat(), "event": alarm_id,
            "service": event["service"], "start": str(event["start"]), "model": model,
            "category": ex.top_category(report), "insufficient": bool(report.get("insufficient_evidence")),
            "cause": (report.get("cause_candidates") or [{}])[0].get("cause", ""),
            "markdown": markdown, "payload": payload,
            "view": clean({
                "report": report, "errors": result["errors"], "consistency": consistency,
                "citations": [{"log_id": c["로그 ID"], "quote": c["인용문"], "matched": bool(c["원문과 일치"]), "verdict": c["판정"]}
                              for _, c in citations.iterrows()],
                "comparison": {"matched": bool(comparison["일치"]), "actual": comparison["실제 장애 유형"],
                               "predicted": comparison["AI 1순위 분류"]} if comparison else None})}
        self.store.put_state("report", saved["key"], clean(saved))
        return self._public(saved)

    # -- 레포트 이력 ---------------------------------------------------------
    def _saved(self):
        reports = self.store.get_state("report")
        for key, value in reports.items():
            value.setdefault("key", key)
        return sorted(reports.values(), key=lambda r: r.get("created", ""))

    def _reports_of(self, alarm_id):
        try:
            return [r for r in self._saved() if r.get("event") == alarm_id]
        except Exception:
            return []

    @staticmethod
    def _public(saved):
        """화면에 보내는 레포트 (Word 보고서용 자료는 크기 때문에 뺌)."""
        return {**{k: v for k, v in saved.items() if k != "payload"}, "has_docx": bool(saved.get("payload"))}

    def reports(self, limit=20):
        saved = self._saved()[::-1]
        return {"total": len(saved), "items": [{k: v for k, v in self._public(r).items() if k not in ("markdown", "view")}
                                               for r in saved[:limit]]}

    def report(self, key):
        for saved in self._saved():
            if saved["key"] == key:
                return saved
        raise NotFound(f"레포트를 찾을 수 없습니다: {key}")

    def report_public(self, key):
        return self._public(self.report(key))

    def report_docx(self, key):
        """저장된 레포트를 Word 보고서로. (파일 이름, 내용) 반환."""
        saved = self.report(key)
        if not saved.get("payload"):
            raise NotFound("이 레포트는 Word 보고서용 자료 없이 저장되었습니다.")
        stamp = pd.Timestamp(saved["start"]).strftime("%Y%m%d_%H%M")
        return f"원인분석보고서_{saved['service']}_{stamp}.docx", report_docx.build_report_docx(saved["payload"])
