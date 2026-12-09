"""설정: 탐지 기준과 평가, 서비스별 기준, 컬럼 매핑, 알림과 AI, 내 데이터로 시험."""
from fastapi import APIRouter, Depends

from ..schemas import (AISettings, BaselineSettings, CsvText, DayRequest, DetectionSettings, DisplaySettings, MappingSettings,
                       NotifySettings, ServiceSetting, TrialRequest)
from ..services.settings import DEFAULTS
from .common import Container, container, csv_file, to_detection

router = APIRouter(tags=["settings"])


@router.get("/settings")
def get_settings(c: Container = Depends(container)):
    try:
        metric_rows, log_rows = c.store.count()
    except Exception:
        metric_rows = log_rows = None
    known = sorted(set(c.monitoring.services()) | set(c.settings.services()))
    return {"config": c.settings.load(), "defaults": DEFAULTS, "service_settings": c.settings.services(), "services": known,
            "store": {"name": c.store.name, "metric_rows": metric_rows, "log_rows": log_rows},
            "ai": {"key_configured": bool(c.env.openai_api_key), "model_locked": bool(c.env.openai_model), "model": c.alarms.model()}}


@router.put("/settings/detection")
def save_detection(body: DetectionSettings, c: Container = Depends(container)):
    return c.settings.save("detection", body.model_dump())


@router.put("/settings/display")
def save_display(body: DisplaySettings, c: Container = Depends(container)):
    return c.settings.save("display", body.model_dump())


@router.put("/settings/ai")
def save_ai(body: AISettings, c: Container = Depends(container)):
    return c.settings.save("ai", body.model_dump())


@router.put("/settings/notify")
def save_notify(body: NotifySettings, c: Container = Depends(container)):
    return c.settings.save("notify", body.model_dump())


@router.put("/settings/baseline")
def save_baseline(body: BaselineSettings, c: Container = Depends(container)):
    return c.settings.save("baseline", body.model_dump())


@router.put("/settings/mapping")
def save_mapping(body: MappingSettings, c: Container = Depends(container)):
    missing = [role for role in ("time", "service", "cpu_usage", "memory_usage") if not getattr(body, role)]
    if missing:
        raise ValueError("시각, 서비스, CPU 사용률, 메모리 사용률 컬럼은 반드시 골라야 합니다.")
    return c.settings.save("mapping", body.model_dump())


@router.post("/settings/mapping/reset")
def reset_mapping(c: Container = Depends(container)):
    return c.settings.reset("mapping")


@router.put("/settings/services/{name}")
def save_service(name: str, body: ServiceSetting, c: Container = Depends(container)):
    return c.settings.save_service(name, body.k, body.muted)


@router.post("/evaluation")
def evaluate(body: DetectionSettings, c: Container = Depends(container)):
    """저장하지 않은 기준으로도 성능을 미리 계산해 볼 수 있습니다."""
    return c.evaluation.evaluate(to_detection(body))


@router.post("/evaluation/day")
def evaluation_day(body: DayRequest, c: Container = Depends(container)):
    return c.evaluation.day_series(to_detection(body.detection), body.service, body.day)


@router.get("/mapping/sample")
def mapping_sample(c: Container = Depends(container)):
    return c.evaluation.mapping_sample()


@router.post("/mapping/check")
def mapping_check(body: MappingSettings, c: Container = Depends(container)):
    return c.evaluation.mapping_check(body.model_dump())


@router.get("/notifications")
def notifications(c: Container = Depends(container)):
    return c.notifications.status()


@router.post("/notifications/test")
def notifications_test(c: Container = Depends(container)):
    return {"results": c.notifications.send_test()}


@router.get("/trial/sample")
def trial_sample(c: Container = Depends(container)):
    return csv_file(c.evaluation.sample_csv(), "sample_metrics.csv")


@router.post("/trial/inspect")
def trial_inspect(body: CsvText, c: Container = Depends(container)):
    return c.evaluation.trial_inspect(body.csv)


@router.post("/trial/run")
def trial_run(body: TrialRequest, c: Container = Depends(container)):
    return c.evaluation.trial_run(body.csv, body.time, body.service, body.label, body.values, body.show_service)


@router.post("/trial/export")
def trial_export(body: TrialRequest, c: Container = Depends(container)):
    return csv_file(c.evaluation.trial_csv(body.csv, body.time, body.service, body.label, body.values), "detection_result.csv")
