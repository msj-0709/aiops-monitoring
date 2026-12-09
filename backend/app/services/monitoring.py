"""스트림을 읽어 탐지하고, 대시보드·서비스·로그 화면에 필요한 값을 만듭니다."""
import json
import zlib
from dataclasses import asdict, dataclass
from functools import lru_cache

import pandas as pd

from ..core import detection as det
from ..serialize import TTLCache, clean, series

METRIC_LABELS = {"cpu_usage": "CPU 사용률", "memory_usage": "메모리 사용률"}
SHORT_LABELS = {"cpu_usage": "CPU", "memory_usage": "메모리"}
ALL_COLUMNS = ["cpu_usage", "memory_usage"]


# ---------------------------------------------------------------------------
# 과거 데이터와 평소 범위 (값이 바뀌지 않으므로 프로세스 안에서 한 번만 계산)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def history():
    return det.load_history()


@lru_cache(maxsize=4)
def prepared(minutes, metrics):
    """집계 후 시간순으로 앞 70%(기준 설정) / 뒤 30%(평가) 분리."""
    return det.split_by_time(det.aggregate(history(), minutes, list(metrics)))


@lru_cache(maxsize=8)
def baseline(minutes, method, metrics):
    train, _, _ = prepared(minutes, metrics)
    return det.make_baseline(train, method, list(metrics))


# ---------------------------------------------------------------------------
# 경보(이상 구간)의 이름표
# ---------------------------------------------------------------------------
def event_id(event):
    return f"{event['service']}|{pd.Timestamp(event['start']).isoformat()}"


def problem_id(event):
    """경보 번호 (서비스와 시작 시각에서 만든 고정 번호)."""
    return f"P-{zlib.crc32(event_id(event).encode()) % 100000:05d}"


def problem_title(event):
    return f"{event['service']} {SHORT_LABELS.get(event['peak_metric'], event['peak_metric'])} 사용률 급증"


def severity(event):
    """평소 범위에서 얼마나 벗어났는지로 나눈 심각도."""
    return "심각" if event["peak_z"] >= 5 else "주의"


def pct(value):
    return "–" if value is None or pd.isna(value) else f"{value * 100:.1f}%"


def apply_mapping(raw, mapping, metrics):
    """원본 표에 컬럼 매핑을 적용해 표준 형식(time, service, 지표, is_anomaly)으로 바꿈."""
    scale = 100.0 if mapping.get("unit") == "percent" else 1.0
    df = pd.DataFrame({"time": pd.to_datetime(raw[mapping["time"]], errors="coerce"),
                       "service": raw[mapping["service"]].astype(str)})
    for m in metrics:
        df[m] = pd.to_numeric(raw[mapping[m]], errors="coerce") / scale
    label = mapping.get("label")
    if label and label in raw.columns:
        df["is_anomaly"] = (pd.to_numeric(raw[label], errors="coerce").fillna(0) > 0).astype(int)
    if "anomaly_type" in raw.columns:
        df["anomaly_type"] = raw["anomaly_type"]
    return df


@dataclass
class Snapshot:
    """한 시점의 탐지 결과. 같은 요청 안의 모든 계산이 같은 데이터를 보도록 묶어 둡니다."""
    detected: pd.DataFrame
    events: pd.DataFrame
    detection: object
    center: pd.DataFrame
    spread: pd.DataFrame
    service_settings: dict
    learning: dict = None  # 평소 범위를 아직 학습 중인 서비스: {서비스: {"have": 분, "need": 분}}

    @property
    def empty(self):
        return self.detected.empty

    @property
    def latest(self):
        return self.detected["time"].max()

    @property
    def muted(self):
        return [s for s, v in self.service_settings.items() if v.get("muted")]

    def state_of(self, service, row):
        """서비스의 지금 상태: muted(알림 끔), alarm(경보 상태), ok(정상)."""
        if service in self.muted:
            return "muted"
        if service in (self.learning or {}):
            return "learning"
        return "alarm" if bool(row["pred"]) and row["time"] == self.latest else "ok"


class MonitoringService:
    def __init__(self, store, settings):
        self.store = store
        self.settings = settings
        self._snapshots = TTLCache(2)

    def services(self):
        """과거 데이터의 서비스와, 수집기로 새로 들어온 서버를 합친 목록."""
        d = self.settings.detection()
        known = set(baseline(d.minutes, d.method, d.metrics)[0].index)
        snap = self.snapshot()
        if not snap.empty:
            known |= set(snap.detected["service"].unique())
        return sorted(known)

    def learned(self):
        """새 서버에서 학습한 평소 범위: {서비스: {"std": {...}, "mad": {...}, "from", "to", "points"} 또는 {"pending": True, "since"}}"""
        try:
            return self.store.get_state("baseline")
        except Exception:
            return {}

    def relearn(self, service):
        """이 서버의 평소 범위를 지금부터 들어오는 값으로 다시 학습."""
        snap = self.snapshot()
        since = None if snap.empty else snap.latest.isoformat()
        self.store.put_state("baseline", service, {"pending": True, "since": since})
        self._snapshots.clear()

    def _with_learned(self, stream, d, center, spread):
        """과거 데이터에 없는 서비스의 평소 범위를 들어온 값에서 학습해 기준에 합침. (center, spread, 학습 중 목록) 반환."""
        need = int(self.settings.load()["baseline"]["learn_minutes"])
        saved = self.learned()
        metrics = list(d.metrics)
        learning, rows_center, rows_spread = {}, {}, {}
        for service in sorted(set(stream["service"].unique()) - set(center.index) | {s for s in saved if s in set(stream["service"])}):
            entry = saved.get(service) or {"pending": True, "since": None}
            if entry.get("pending"):
                data = stream[stream["service"] == service]
                if entry.get("since"):
                    data = data[data["time"] > pd.Timestamp(entry["since"])]
                have = 0 if data.empty else int((data["time"].max() - data["time"].min()).total_seconds() // 60)
                if have < need or len(data) < 5:
                    learning[service] = {"have": have, "need": need}
                    continue
                first = data[data["time"] <= data["time"].min() + pd.Timedelta(minutes=need)]
                entry = {"from": first["time"].min().isoformat(), "to": first["time"].max().isoformat(), "points": len(first)}
                for method in det.METHOD_NAMES:
                    c, s = det.make_baseline(first, method, ALL_COLUMNS)
                    entry[method] = {"center": {m: float(c[m].iloc[0]) for m in ALL_COLUMNS}, "spread": {m: float(s[m].iloc[0]) for m in ALL_COLUMNS}}
                try:
                    self.store.put_state("baseline", service, entry)
                except Exception:
                    pass  # 저장하지 못해도 이번 조회에서는 계산한 기준을 씀
            rows_center[service] = {m: entry[d.method]["center"][m] for m in metrics}
            rows_spread[service] = {m: entry[d.method]["spread"][m] for m in metrics}
        if rows_center:
            center = pd.concat([center.drop(index=list(rows_center), errors="ignore"), pd.DataFrame.from_dict(rows_center, orient="index")])
            spread = pd.concat([spread.drop(index=list(rows_spread), errors="ignore"), pd.DataFrame.from_dict(rows_spread, orient="index")])
        return center, spread, learning

    def snapshot(self, limit=8000):
        """저장소에서 최근 스트림을 읽어 매핑, 집계, 탐지까지 적용. 2초 동안은 같은 결과를 재사용."""
        d = self.settings.detection()
        mapping = self.settings.load()["mapping"]
        service_settings = self.settings.services()
        key = json.dumps([asdict(d), mapping, service_settings, limit, self.settings.load()["baseline"]], sort_keys=True, default=str)
        return self._snapshots.get(key, lambda: self._build(d, mapping, service_settings, limit))

    def _build(self, d, mapping, service_settings, limit):
        center, spread = baseline(d.minutes, d.method, d.metrics)
        metrics = list(d.metrics)
        raw = self.store.fetch_metrics(limit=limit)
        if raw.empty:
            return Snapshot(pd.DataFrame(), pd.DataFrame(), d, center, spread, service_settings)
        stream = det.aggregate(apply_mapping(raw, mapping, ALL_COLUMNS).dropna(subset=["time"]), d.minutes, ALL_COLUMNS)
        center, spread, learning = self._with_learned(stream, d, center, spread)
        k_by_service = {s: v["k"] for s, v in service_settings.items() if v.get("k")}
        muted = [s for s, v in service_settings.items() if v.get("muted")]
        detected = det.detect(stream, center, spread, d.k, metrics, k_by_service)
        detected.loc[detected["service"].isin(muted), "pred"] = False
        events = det.to_events(detected, metrics, d.gap_minutes)
        events = events[events["points"] >= d.min_points].reset_index(drop=True)
        events["id"] = [event_id(e) for _, e in events.iterrows()] if len(events) else []
        return Snapshot(detected, events, d, center, spread, service_settings, learning)

    # -- 대시보드 ------------------------------------------------------------
    def overview(self, incident_states):
        snap = self.snapshot()
        display = self.settings.load()["display"]
        base = {"store": self.store.name, "window": display["window"], "refresh": display["refresh"],
                "criteria": snap.detection.criteria_text, "metrics": list(snap.detection.metrics)}
        if snap.empty:
            return {**base, "has_data": False}
        d, detected, events, latest = snap.detection, snap.detected, snap.events, snap.latest
        recent = detected[detected["time"] >= latest - pd.Timedelta(minutes=display["window"])]
        last = detected.sort_values("time").groupby("service").tail(1).set_index("service").sort_index()

        rows = []
        for service, row in last.iterrows():
            state = snap.state_of(service, row)
            points = recent[recent["service"] == service].sort_values("time")
            rows.append({"name": service, "state": state,
                         "values": {m: {"value": row[m], "upper": row[f"upper_{m}"],
                                        "over": bool(row[f"over_{m}"]) and state == "alarm",
                                        "over_now": bool(row[f"over_{m}"])} for m in d.metrics},
                         "points": {"time": points["time"], **{m: points[m].round(4) for m in d.metrics},
                                    **{f"over_{m}": points[f"over_{m}"] for m in d.metrics}}})
        alarms = sum(r["state"] == "alarm" for r in rows)
        learning = sum(r["state"] == "learning" for r in rows)
        open_count = sum(incident_states.get(i, {}).get("status", "열림") == "열림" for i in events["id"]) if len(events) else 0
        over_count = recent.groupby("time")["pred"].sum()
        changes = self._state_changes(events, latest, d.gap_minutes)
        return clean({**base, "has_data": True, "latest": latest,
                      "summary": {"alarm": alarms, "ok": len(rows) - alarms - learning, "learning": learning, "open": open_count},
                      "trend": {"time": list(over_count.index), "count": over_count.astype(int).tolist()},
                      "changes": changes[:4], "changes_total": len(changes),
                      "services": rows,
                      "alarm_ids": [{"id": e["id"], "service": e["service"], "start": e["start"]} for _, e in events.head(20).iterrows()]})

    @staticmethod
    def _state_changes(events, latest, gap_minutes):
        """상태 변화 기록: 경보가 시작된 시점과 평소 범위로 돌아온 시점."""
        rows = []
        for _, e in events.iterrows():
            recorded = f" 실제 장애 기록: {e['actual_type']}." if isinstance(e["actual_type"], str) else ""
            metric = SHORT_LABELS.get(e["peak_metric"], e["peak_metric"])
            rows.append({"time": e["start"], "kind": "alarm", "service": e["service"],
                         "text": f"{metric} {pct(e['peak_value'])} (상한 {pct(e['peak_upper'])}).{recorded}"})
            if latest - e["end"] > pd.Timedelta(minutes=gap_minutes):
                rows.append({"time": e["end"] + pd.Timedelta(minutes=gap_minutes / 2), "kind": "ok", "service": e["service"],
                             "text": f"{int(e['points'])}개 시점 뒤 평소 범위로 복귀."})
        return sorted(rows, key=lambda r: r["time"], reverse=True)

    # -- 서비스 하나 ---------------------------------------------------------
    def service_detail(self, service, span, incident_states):
        snap = self.snapshot()
        d = snap.detection
        setting = snap.service_settings.get(service, {})
        own_k = setting.get("k") or d.k
        base = {"service": service, "metrics": list(d.metrics), "minutes": d.minutes,
                "criteria": f"{det.METHOD_NAMES[d.method]}, K={own_k:g}" + (" (이 서비스만 따로 정함)" if setting.get("k") else "")}
        mine = snap.detected[snap.detected["service"] == service].sort_values("time") if not snap.empty else snap.detected
        if mine.empty:
            return {**base, "has_data": False}
        latest = snap.latest
        last = mine.iloc[-1]
        gauges = [{"metric": m, "value": last[m], "upper": last[f"upper_{m}"],
                   "center": snap.center[m].get(service), "over": bool(last[f"over_{m}"])} for m in d.metrics]
        shown = mine[mine["time"] >= latest - pd.Timedelta(minutes=span)]
        own = snap.events[snap.events["service"] == service] if len(snap.events) else snap.events
        alarms = [{"id": e["id"], "start": e["start"], "minutes": int(e["points"]) * d.minutes,
                   "metric": e["peak_metric"], "peak_value": e["peak_value"],
                   "status": incident_states.get(e["id"], {}).get("status", "열림")} for _, e in own.head(8).iterrows()]
        try:
            logs = self.store.fetch_logs(latest - pd.Timedelta(minutes=span), latest + pd.Timedelta(minutes=1), limit=3000)
            logs = logs[logs["service"] == service].sort_values("time", ascending=False).head(8)
            log_rows = [{"time": pd.Timestamp(r.time), "level": r.level, "content": r.content} for r in logs.itertuples()]
        except Exception:
            log_rows = []
        return clean({**base, "has_data": True, "latest": latest, "state": snap.state_of(service, last), "gauges": gauges,
                      "learning": (snap.learning or {}).get(service),
                      "series": series(shown, d.metrics), "alarms": alarms, "alarms_total": len(own), "logs": log_rows})

    # -- 로그 ---------------------------------------------------------------
    def find_logs(self, minutes, levels, services, keyword):
        """조건에 맞는 로그 표 (최신 데이터 시각 기준 최근 minutes분)."""
        snap = self.snapshot()
        if snap.empty:
            return None, []
        latest = snap.latest
        found = self.store.fetch_logs(latest - pd.Timedelta(minutes=minutes), latest + pd.Timedelta(minutes=1), limit=5000)
        if levels:
            found = found[found["level"].isin(levels)]
        if services:
            found = found[found["service"].isin(services)]
        if keyword.strip():
            found = found[found["content"].astype(str).str.contains(keyword.strip(), case=False, regex=False)]
        return found, sorted(snap.detected["service"].unique())

    def logs(self, minutes, levels, services, keyword, limit=200):
        found, known = self.find_logs(minutes, levels, services, keyword)
        if found is None:
            return {"has_data": False}
        by_level = found["level"].value_counts()
        shown = found.sort_values("time", ascending=False).head(limit)
        rows = [{"time": pd.Timestamp(r.time), "service": r.service, "level": r.level, "content": r.content} for r in shown.itertuples()]
        return clean({"has_data": True, "total": len(found), "services": known,
                      "counts": {level: int(by_level.get(level, 0)) for level in ["ERROR", "WARNING", "INFO"]}, "rows": rows})
