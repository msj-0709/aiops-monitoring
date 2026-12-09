"""기간 요약: 과거 데이터의 평가 기간(뒤 30%)에서 탐지된 이상 구간을 날짜와 서비스별로 정리."""
from functools import lru_cache

import pandas as pd

from ..core import detection as det
from ..serialize import clean
from .monitoring import baseline, prepared


@lru_cache(maxsize=4)
def period_events(d):
    """평가 기간 전체에서 탐지된 이상 구간."""
    _, test, _ = prepared(d.minutes, d.metrics)
    center, spread = baseline(d.minutes, d.method, d.metrics)
    detected = det.detect(test, center, spread, d.k, list(d.metrics))
    events = det.to_events(detected, list(d.metrics), d.gap_minutes)
    return events[events["points"] >= d.min_points].reset_index(drop=True)


class PeriodReportService:
    def __init__(self, settings):
        self.settings = settings

    def _range(self, day_from, day_to):
        d = self.settings.detection()
        _, test, _ = prepared(d.minutes, d.metrics)
        first_day, last_day = test["time"].min().date(), test["time"].max().date()
        start = pd.Timestamp(day_from).date() if day_from else first_day
        end = pd.Timestamp(day_to).date() if day_to else last_day
        events = period_events(d)
        in_range = events[(events["start"].dt.date >= start) & (events["start"].dt.date <= end)].copy()
        in_range["minutes"] = in_range["points"] * d.minutes
        in_range["recorded"] = in_range["actual_type"].notna()
        return d, first_day, last_day, start, end, in_range

    def summary(self, day_from=None, day_to=None):
        d, first_day, last_day, start, end, events = self._range(day_from, day_to)
        base = {"first_day": first_day, "last_day": last_day, "from": start, "to": end, "criteria": d.criteria_text}
        if events.empty:
            return clean({**base, "empty": True})
        busiest = events["service"].value_counts()
        matched = int(events["recorded"].sum())
        daily = events.assign(day=events["start"].dt.date).groupby(["day", "recorded"]).size().unstack(fill_value=0)
        per_service = events.groupby("service").agg(events=("service", "size"), minutes=("minutes", "sum"), mean_minutes=("minutes", "mean"),
                                                    matched=("recorded", "sum"), peak=("peak_value", "max")).reset_index()
        per_service = per_service.sort_values("events", ascending=False)
        return clean({**base, "empty": False,
                      "summary": {"events": len(events), "minutes": int(events["minutes"].sum()), "matched": matched,
                                  "matched_ratio": matched / len(events), "busiest": busiest.index[0], "busiest_count": int(busiest.iloc[0])},
                      "daily": [{"day": day, "recorded": int(row.get(True, 0)), "unrecorded": int(row.get(False, 0))} for day, row in daily.iterrows()],
                      "services": per_service.to_dict("records")})

    def csv(self, day_from=None, day_to=None):
        events = self._range(day_from, day_to)[5]
        return events.drop(columns=["recorded"]).rename(columns={"minutes": "duration_minutes"}).to_csv(index=False)
