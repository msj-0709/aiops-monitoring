"""기간 요약과 분석 레포트 이력."""
from fastapi import APIRouter, Depends

from .common import Container, attachment, container, csv_file

router = APIRouter(prefix="/reports", tags=["reports"])
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("")
def list_reports(c: Container = Depends(container)):
    return c.alarms.reports()


@router.get("/period")
def period(date_from: str = "", date_to: str = "", c: Container = Depends(container)):
    return c.period.summary(date_from or None, date_to or None)


@router.get("/period/export")
def period_export(date_from: str = "", date_to: str = "", c: Container = Depends(container)):
    return csv_file(c.period.csv(date_from or None, date_to or None), "anomaly_events.csv")


@router.get("/{key}")
def report(key: str, c: Container = Depends(container)):
    return c.alarms.report_public(key)


@router.get("/{key}/docx")
def report_docx(key: str, c: Container = Depends(container)):
    filename, content = c.alarms.report_docx(key)
    return attachment(content, filename, DOCX_MIME)
