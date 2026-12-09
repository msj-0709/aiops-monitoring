"""새 경보를 Slack 웹훅과 이메일로 보냄. 화면이 열려 있지 않아도 서버가 주기적으로 확인합니다."""
import logging

import pandas as pd

from ..core import notify
from .monitoring import SHORT_LABELS

log = logging.getLogger(__name__)
RECENT_MINUTES = 15  # 서버를 처음 켰을 때 지난 경보가 한꺼번에 나가지 않도록, 최근에 시작한 것만 전송


def _results(raw):
    return [{"channel": r["채널"], "result": r["결과"], "ok": bool(r["성공"])} for r in raw]


class NotificationService:
    def __init__(self, store, settings, monitoring, env):
        self.store = store
        self.settings = settings
        self.monitoring = monitoring
        self.env = env

    @property
    def configured(self):
        return bool(self.env.slack_webhook_url or self.env.email_config)

    def status(self):
        try:
            sent = self.store.get_state("notified")
        except Exception:
            sent = {}
        recent = [{"service": v.get("service", ""), "start": v.get("start", ""), "results": v.get("results", [])}
                  for v in list(sent.values())[::-1][:6]]
        return {"channels": [{"name": "Slack 웹훅", "configured": bool(self.env.slack_webhook_url)},
                             {"name": "이메일", "configured": bool(self.env.email_config)}],
                "enabled": bool(self.settings.load()["notify"]["enabled"]), "sent": recent, "sent_total": len(sent)}

    def send_test(self):
        if not self.configured:
            raise ValueError("설정된 알림 채널이 없습니다.")
        return _results(notify.send_alert("[시험] 서비스 모니터링에서 보낸 시험 알림입니다.", self.env.slack_webhook_url,
                                          self.env.email_config, subject="[시험] 서비스 모니터링 알림"))

    def notify_new(self):
        """아직 알리지 않은 새 경보를 채널마다 한 번씩 보냄. 보낸 건수를 돌려줌."""
        if not self.configured or not self.settings.load()["notify"]["enabled"]:
            return 0
        snap = self.monitoring.snapshot()
        if snap.empty or snap.events.empty:
            return 0
        notified = self.store.get_state("notified")
        sent = 0
        for _, event in snap.events.iterrows():
            if event["id"] in notified or snap.latest - event["start"] > pd.Timedelta(minutes=RECENT_MINUTES):
                continue
            label = SHORT_LABELS.get(event["peak_metric"], event["peak_metric"])
            text = notify.alert_text(event, snap.detection.criteria_text, label, self.env.app_url)
            results = _results(notify.send_alert(text, self.env.slack_webhook_url, self.env.email_config))
            self.store.put_state("notified", event["id"], {"service": event["service"], "start": str(event["start"]), "results": results})
            sent += 1
        return sent

    def notify_safely(self):
        try:
            return self.notify_new()
        except Exception:
            log.exception("새 경보 알림을 보내지 못했습니다")
            return 0
