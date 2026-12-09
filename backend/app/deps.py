"""서비스 객체를 한 번만 만들어 요청마다 주입합니다 (시험할 때는 이 조립만 바꾸면 됩니다)."""
from dataclasses import dataclass
from functools import lru_cache

from .config import Settings, get_settings
from .services.alarms import AlarmService
from .services.evaluation import EvaluationService
from .services.monitoring import MonitoringService
from .services.notifications import NotificationService
from .services.reports import PeriodReportService
from .services.settings import SettingsService
from .storage import get_store


@dataclass
class Container:
    env: Settings
    store: object
    settings: SettingsService
    monitoring: MonitoringService
    alarms: AlarmService
    period: PeriodReportService
    evaluation: EvaluationService
    notifications: NotificationService


def build_container(store=None, env=None, **overrides):
    env = env or get_settings()
    store = store or get_store()
    settings = SettingsService(store)
    monitoring = MonitoringService(store, settings)
    return Container(env=env, store=store, settings=settings, monitoring=monitoring,
                     alarms=AlarmService(store, settings, monitoring, env, **overrides),
                     period=PeriodReportService(settings), evaluation=EvaluationService(store, settings),
                     notifications=NotificationService(store, settings, monitoring, env))


@lru_cache
def get_container():
    return build_container()
