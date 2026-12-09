"""대시보드, 서비스, 로그."""
from fastapi import APIRouter, Depends

from ..core import detection as det
from ..services.alarms import INCIDENT_STATES
from ..services.monitoring import METRIC_LABELS, SHORT_LABELS
from .common import Container, container, csv_file, split

router = APIRouter(tags=["monitoring"])


@router.get("/health")
def health(c: Container = Depends(container)):
    return {"status": "ok", "store": c.store.name}


@router.get("/meta")
def meta(c: Container = Depends(container)):
    """화면을 그리는 데 필요한 고정 정보."""
    return {"services": c.monitoring.services(), "metric_labels": METRIC_LABELS, "short_labels": SHORT_LABELS,
            "method_names": det.METHOD_NAMES, "incident_states": INCIDENT_STATES, "store": c.store.name,
            "display": c.settings.load()["display"]}


@router.get("/overview")
def overview(c: Container = Depends(container)):
    return c.monitoring.overview(c.alarms.states())


@router.get("/services/{name}")
def service_detail(name: str, minutes: int = 180, c: Container = Depends(container)):
    return c.monitoring.service_detail(name, max(10, min(minutes, 1440)), c.alarms.states())


@router.get("/logs")
def logs(minutes: int = 180, levels: str = "", services: str = "", q: str = "", c: Container = Depends(container)):
    return c.monitoring.logs(minutes, split(levels), split(services), q)


@router.get("/logs/export")
def logs_export(minutes: int = 180, levels: str = "", services: str = "", q: str = "", c: Container = Depends(container)):
    found, _ = c.monitoring.find_logs(minutes, split(levels), split(services), q)
    return csv_file(found.to_csv(index=False) if found is not None else "", "logs.csv")
