"""API가 받는 요청 본문의 형식과 허용 범위."""
from typing import Literal

from pydantic import BaseModel, Field


class AlarmUpdate(BaseModel):
    status: Literal["열림", "확인함", "해결됨"]
    assignee: str = ""
    note: str = ""


class AnalysisRequest(BaseModel):
    # 서버에 키가 없을 때 이 요청에만 쓰는 키. 저장하지 않습니다.
    api_key: str | None = None


class DetectionSettings(BaseModel):
    method: Literal["std", "mad"] = "std"
    k: float = Field(default=3.0, ge=1.0, le=8.0)
    metrics: list[Literal["cpu_usage", "memory_usage"]] = ["cpu_usage", "memory_usage"]
    minutes: Literal[1, 5, 10] = 1
    min_points: int = Field(default=2, ge=1, le=5)


class DisplaySettings(BaseModel):
    refresh: int = Field(default=2, ge=1, le=60)
    window: int = Field(default=180, ge=30, le=1440)


class AISettings(BaseModel):
    model: str = Field(min_length=1, max_length=80)
    exclude_injection: bool = False
    pad_minutes: int = Field(default=10, ge=0, le=60)
    repeats: int = Field(default=1, ge=1, le=3)


class MappingSettings(BaseModel):
    time: str | None = None
    service: str | None = None
    cpu_usage: str | None = None
    memory_usage: str | None = None
    label: str | None = None
    unit: Literal["ratio", "percent"] = "ratio"


class NotifySettings(BaseModel):
    enabled: bool = True


class BaselineSettings(BaseModel):
    learn_minutes: int = Field(default=60, ge=5, le=10080)


class MetricRow(BaseModel):
    time: str = Field(min_length=10, max_length=40)
    service: str = Field(min_length=1, max_length=100)
    cpu_usage: float = Field(ge=0.0, le=1.0)
    memory_usage: float = Field(ge=0.0, le=1.0)


class LogRow(BaseModel):
    time: str = Field(min_length=10, max_length=40)
    service: str = Field(min_length=1, max_length=100)
    level: Literal["INFO", "WARNING", "ERROR"] = "INFO"
    content: str = Field(max_length=4000)


class MetricBatch(BaseModel):
    rows: list[MetricRow] = Field(max_length=2000)


class LogBatch(BaseModel):
    rows: list[LogRow] = Field(max_length=2000)


class ServiceSetting(BaseModel):
    k: float | None = Field(default=None, ge=1.0, le=8.0)
    muted: bool = False


class DayRequest(BaseModel):
    detection: DetectionSettings
    service: str
    day: str


class CsvText(BaseModel):
    csv: str


class TrialRequest(BaseModel):
    csv: str
    time: str
    service: str | None = None
    label: str | None = None
    values: list[str] = []
    show_service: str | None = None
