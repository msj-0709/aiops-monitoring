"""수집기(agent)가 보내는 메트릭과 로그를 받는 곳. 서버 환경변수 INGEST_TOKEN과 같은 토큰을 가진 요청만 받습니다."""
import hmac

import pandas as pd
from fastapi import APIRouter, Depends, Header, HTTPException

from ..schemas import LogBatch, MetricBatch
from .common import Container, container

router = APIRouter(prefix="/ingest", tags=["ingest"])


def check_token(c, authorization):
    if not c.env.ingest_token:
        raise HTTPException(status_code=503, detail="이 서버는 수집을 받도록 설정되어 있지 않습니다 (INGEST_TOKEN 없음).")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), c.env.ingest_token.encode()):
        raise HTTPException(status_code=401, detail="수집 토큰이 맞지 않습니다.")


def utc_naive(text):
    """수집기가 보낸 시각을 저장소 형식(UTC, 시간대 표시 없음)으로."""
    time = pd.Timestamp(text)
    if time.tzinfo is not None:
        time = time.tz_convert("UTC").tz_localize(None)
    return time.isoformat()


@router.post("/metrics")
def ingest_metrics(body: MetricBatch, authorization: str | None = Header(default=None), c: Container = Depends(container)):
    check_token(c, authorization)
    c.store.insert_metrics([{"time": utc_naive(r.time), "service": r.service, "cpu_usage": r.cpu_usage,
                             "memory_usage": r.memory_usage, "is_anomaly": None, "anomaly_type": None} for r in body.rows])
    return {"accepted": len(body.rows)}


@router.post("/logs")
def ingest_logs(body: LogBatch, authorization: str | None = Header(default=None), c: Container = Depends(container)):
    check_token(c, authorization)
    c.store.insert_logs([{"time": utc_naive(r.time), "service": r.service, "level": r.level, "content": r.content} for r in body.rows])
    return {"accepted": len(body.rows)}


@router.get("/status")
def ingest_status(c: Container = Depends(container)):
    """수집 설정 여부와, 수집기로 들어온 서버들의 평소 범위 학습 상태."""
    snap = c.monitoring.snapshot()
    learned = c.monitoring.learned()
    sources = []
    if not snap.empty:
        last = snap.detected.groupby("service")["time"].max()
        for service in sorted(set(learned) | set(snap.learning or {})):
            entry = learned.get(service, {})
            progress = (snap.learning or {}).get(service)
            sources.append({"service": service, "last_time": last[service].isoformat() if service in last.index else None,
                            "learning": progress, "learned_from": entry.get("from"), "learned_to": entry.get("to"),
                            "points": entry.get("points")})
    return {"enabled": bool(c.env.ingest_token), "learn_minutes": c.settings.load()["baseline"]["learn_minutes"], "sources": sources}


@router.post("/relearn/{service}")
def relearn(service: str, c: Container = Depends(container)):
    c.monitoring.relearn(service)
    return {"service": service, "relearning": True}
