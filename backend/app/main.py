"""서비스 모니터링 API 서버.

실행:  uvicorn backend.app.main:app --reload
API 문서: http://localhost:8000/docs
frontend/dist가 있으면 같은 주소에서 화면(React)도 함께 내보냅니다.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

import requests
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import alarms, ingest, monitoring, reports, settings
from .config import FRONTEND_DIST, get_settings
from .deps import get_container
from .services.alarms import AnalysisError, NotFound
from .services.monitoring import history

log = logging.getLogger(__name__)


async def notify_loop(interval):
    """새 경보를 주기적으로 확인해 알림 채널로 보냄."""
    while True:
        await asyncio.to_thread(get_container().notifications.notify_safely)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app):
    tasks = [asyncio.create_task(asyncio.to_thread(history))]  # 첫 요청이 느리지 않게 과거 데이터를 미리 읽음
    if get_container().notifications.configured:
        tasks.append(asyncio.create_task(notify_loop(get_settings().notify_interval)))
    yield
    for task in tasks:
        task.cancel()


def error(status):
    async def handler(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=status)
    return handler


async def store_error(request, exc):
    log.warning("저장소 요청 실패: %s", exc)
    return JSONResponse({"detail": "저장소에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요."}, status_code=502)


def create_app():
    env = get_settings()
    app = FastAPI(title="MicroSS 서비스 모니터링 API", version="2.0.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=2000)  # 시계열 응답은 압축하면 10분의 1 이하로 줄어듦
    if env.cors_origins:  # 화면을 다른 주소에서 띄울 때만 필요
        app.add_middleware(CORSMiddleware, allow_origins=list(env.cors_origins), allow_methods=["*"], allow_headers=["*"])
    for module in (monitoring, alarms, reports, settings, ingest):
        app.include_router(module.router, prefix="/api")
    app.add_exception_handler(NotFound, error(404))
    app.add_exception_handler(AnalysisError, error(400))
    app.add_exception_handler(ValueError, error(400))
    app.add_exception_handler(requests.RequestException, store_error)
    if FRONTEND_DIST.exists():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    return app


app = create_app()
