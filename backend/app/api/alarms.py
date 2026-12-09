"""경보 처리와 AI 원인 분석."""
from fastapi import APIRouter, Depends

from ..schemas import AlarmUpdate, AnalysisRequest
from .common import Container, container

router = APIRouter(prefix="/alarms", tags=["alarms"])


@router.get("")
def list_alarms(status: str = "", c: Container = Depends(container)):
    return c.alarms.list(status)


@router.get("/{alarm_id}")
def alarm_detail(alarm_id: str, c: Container = Depends(container)):
    return c.alarms.detail(alarm_id)


@router.put("/{alarm_id}")
def update_alarm(alarm_id: str, body: AlarmUpdate, c: Container = Depends(container)):
    return c.alarms.update(alarm_id, body.status, body.assignee, body.note)


@router.post("/{alarm_id}/analysis")
def analyze_alarm(alarm_id: str, body: AnalysisRequest, c: Container = Depends(container)):
    """수치와 로그를 근거로 원인 분석 레포트를 만들고 이력에 저장."""
    return c.alarms.analyze(alarm_id, body.api_key)
