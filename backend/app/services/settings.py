"""화면에서 바꾸는 설정 (탐지 기준, 화면, AI, 컬럼 매핑, 알림, 서비스별 기준). 저장소의 app_state에 보관합니다."""
from dataclasses import dataclass

from ..core import detection as det
from ..serialize import TTLCache

ALL_METRICS = ["cpu_usage", "memory_usage"]
DEFAULTS = {
    "detection": {"method": "std", "k": 3.0, "metrics": ALL_METRICS, "minutes": 1, "min_points": 2},
    "display": {"refresh": 2, "window": 180},
    "ai": {"model": "gpt-6.2-sol", "exclude_injection": False, "pad_minutes": 10, "repeats": 1},
    "mapping": {"time": "time", "service": "service", "cpu_usage": "cpu_usage", "memory_usage": "memory_usage",
                "label": "is_anomaly", "unit": "ratio"},
    "notify": {"enabled": True},
    # 과거 데이터에 없는 새 서버는 처음 learn_minutes분의 값으로 평소 범위를 정함
    "baseline": {"learn_minutes": 60},
}


@dataclass(frozen=True)
class Detection:
    """탐지 기준. 값이 같으면 같은 객체로 취급되어 계산 결과를 재사용할 수 있습니다."""
    method: str
    k: float
    metrics: tuple
    minutes: int
    min_points: int

    @property
    def gap_minutes(self):
        return 2 * self.minutes

    @property
    def criteria_text(self):
        return f"{det.METHOD_NAMES[self.method]}, K={self.k:g}, 집계 {self.minutes}분"

    @classmethod
    def from_dict(cls, value):
        metrics = tuple(m for m in value.get("metrics") or [] if m in ALL_METRICS) or tuple(ALL_METRICS)
        method = value.get("method") if value.get("method") in det.METHOD_NAMES else "std"
        return cls(method, float(value.get("k", 3.0)), metrics, int(value.get("minutes", 1)), int(value.get("min_points", 2)))


class SettingsService:
    def __init__(self, store):
        self.store = store
        self._cache = TTLCache(3)

    def load(self):
        """저장된 설정 (없는 항목은 기본값)."""
        def read():
            try:
                saved = self.store.get_state("config")
            except Exception:
                saved = {}
            return {name: {**default, **(saved.get(name) or {})} for name, default in DEFAULTS.items()}
        return self._cache.get("config", read)

    def save(self, section, value):
        if section not in DEFAULTS:
            raise KeyError(section)
        merged = {**self.load()[section], **{k: v for k, v in value.items() if k in DEFAULTS[section]}}
        self.store.put_state("config", section, merged)
        self._cache.clear()
        return merged

    def reset(self, section):
        self.store.put_state("config", section, DEFAULTS[section])
        self._cache.clear()
        return DEFAULTS[section]

    def detection(self):
        return Detection.from_dict(self.load()["detection"])

    def services(self):
        """서비스별 기준: {서비스: {"k": 숫자 또는 None, "muted": bool}}"""
        try:
            return self.store.get_state("service_setting")
        except Exception:
            return {}

    def save_service(self, name, k, muted):
        value = {"k": float(k) if k else None, "muted": bool(muted)}
        self.store.put_state("service_setting", name, value)
        return value
