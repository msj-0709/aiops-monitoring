"""서비스 계층 시험. 임시 SQLite에 과거 데이터 150분을 넣고 화면에 쓰는 값들을 확인합니다.

실행:  pytest backend/tests
"""
import json

import pytest

from backend.app.deps import build_container
from backend.app.services.alarms import AnalysisError, NotFound
from backend.app.services.settings import Detection
from backend.app.storage import SQLiteStore
from producer import replay

FAKE_REPORT = json.dumps({
    "summary": "메모리 사용률이 평소 범위를 넘었습니다.", "insufficient_evidence": False,
    "cause_candidates": [{"cause": "메모리를 많이 쓰는 프로그램 실행", "category": "memory", "confidence": "높음",
                          "evidence": [{"type": "log", "log_id": "L999", "quote": "없는 로그"}]}],
    "recommended_actions": ["실행 주체 확인"]}, ensure_ascii=False)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    store = SQLiteStore(str(tmp_path_factory.mktemp("db") / "stream.db"))
    replay(store, minutes=150, speed=0, report=lambda line: None)
    return build_container(store, llm_factory=lambda model, key: (lambda messages: FAKE_REPORT))


def as_json(value):
    return json.loads(json.dumps(value, allow_nan=False))  # NaN이 섞이면 여기서 실패


def test_overview(app):
    data = as_json(app.monitoring.overview(app.alarms.states()))
    assert data["has_data"] and len(data["services"]) == 10
    assert data["summary"]["alarm"] + data["summary"]["ok"] == 10


def test_alarm_flow(app):
    alarms = as_json(app.alarms.list())
    assert alarms["total"] >= 1 and alarms["counts"]["열림"] == alarms["total"]
    target = next(a for a in alarms["items"] if a["service"] == "webservice2")
    detail = as_json(app.alarms.detail(target["id"]))
    assert detail["actual_type"] == "memory_anomalies" and detail["logs"] and detail["series"]["label_runs"]
    app.alarms.update(target["id"], "확인함", " 문서정 ", "확인")
    assert app.alarms.detail(target["id"])["assignee"] == "문서정"
    with pytest.raises(ValueError):
        app.alarms.update(target["id"], "없는 상태", "", "")
    with pytest.raises(NotFound):
        app.alarms.detail("없는|경보")


def test_analysis_and_word_report(app):
    target = next(a for a in app.alarms.list()["items"] if a["service"] == "webservice2")
    with pytest.raises(AnalysisError):
        app.alarms.analyze(target["id"])  # 키가 없으면 실행하지 않음
    saved = as_json(app.alarms.analyze(target["id"], api_key="test"))
    assert saved["view"]["comparison"]["matched"] is True
    assert saved["view"]["citations"][0]["verdict"] == "없는 로그 인용"  # 지어낸 인용을 잡아냄
    assert app.alarms.reports()["total"] == 1
    name, content = app.alarms.report_docx(saved["key"])
    assert name.endswith(".docx") and content[:2] == b"PK"


def test_evaluation_matches_notebook(app):
    result = as_json(app.evaluation.evaluate(Detection("std", 3.0, ("cpu_usage", "memory_usage"), 1, 2)))
    assert (result["score"]["precision"], result["score"]["recall"], result["score"]["f1"], result["score"]["fp"]) == (0.777, 0.579, 0.664, 638)
    assert result["best"]["k"] == 3.0


def test_period_logs_settings(app):
    assert as_json(app.period.summary())["summary"]["events"] > 0
    assert as_json(app.monitoring.logs(180, ["WARNING"], [], "memory"))["total"] > 0
    assert app.settings.save("detection", {"k": 3.5})["k"] == 3.5
    assert app.settings.detection().k == 3.5
    app.settings.save("detection", {"k": 3.0})


def test_trial_and_mapping(app):
    csv = app.evaluation.sample_csv()
    guess = app.evaluation.trial_inspect(csv)["guess"]
    result = as_json(app.evaluation.trial_run(csv, guess["time"], guess["service"], guess["label"], guess["values"]))
    assert result["summary"]["events"] > 0 and result["score"]["f1"] > 0.5
    check = app.evaluation.mapping_check(app.settings.load()["mapping"])
    assert check["problems"] == 0
    with pytest.raises(ValueError):
        app.evaluation.trial_inspect("한 줄뿐")


def test_new_server_learns_its_own_baseline(tmp_path):
    """과거 데이터에 없는 서버: 학습 시간 전에는 탐지하지 않고, 지나면 그 서버의 값으로 기준을 정해 탐지."""
    import pandas as pd
    store = SQLiteStore(str(tmp_path / "stream.db"))
    app = build_container(store)
    start = pd.Timestamp("2026-12-09 10:00")
    row = lambda i, memory: {"time": (start + pd.Timedelta(minutes=i)).isoformat(), "service": "new-host",
                             "cpu_usage": 0.10 + (i % 5) * 0.01, "memory_usage": memory + (i % 3) * 0.01}
    store.insert_metrics([row(i, 0.40) for i in range(40)])
    snap = app.monitoring.snapshot()
    assert snap.learning == {"new-host": {"have": 39, "need": 60}} and snap.events.empty
    assert as_json(app.monitoring.overview({}))["summary"]["learning"] == 1

    store.insert_metrics([row(i, 0.40) for i in range(40, 70)] + [row(i, 0.80) for i in range(70, 74)])
    app.monitoring._snapshots.clear()
    snap = app.monitoring.snapshot()
    assert not snap.learning and len(snap.events) == 1
    assert snap.events.iloc[0]["peak_metric"] == "memory_usage"
    assert "new-host" in app.monitoring.services() and "std" in app.monitoring.learned()["new-host"]

    app.monitoring.relearn("new-host")
    assert "new-host" in app.monitoring.snapshot().learning  # 다시 학습을 시작하면 그동안은 탐지하지 않음
