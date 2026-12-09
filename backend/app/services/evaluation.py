"""탐지 기준의 성능 평가, 컬럼 매핑 점검, 올린 CSV로 해 보는 시험 탐지."""
import io
from functools import lru_cache

import pandas as pd

from ..core import detection as det
from ..serialize import clean, series
from .monitoring import apply_mapping, baseline, history, pct, prepared
from .settings import ALL_METRICS, DEFAULTS

MAPPING_ROLES = [("time", "시각"), ("service", "서비스"), ("cpu_usage", "CPU 사용률"), ("memory_usage", "메모리 사용률")]
SCORE_KEYS = {"Precision": "precision", "Recall": "recall", "F1": "f1", "오탐 수": "fp", "미탐 수": "fn", "정탐 수": "tp", "정상 판정 수": "tn"}


def score_dict(score):
    return {SCORE_KEYS[k]: v for k, v in score.items() if k in SCORE_KEYS}


@lru_cache(maxsize=4)
def k_table(minutes, metrics):
    train, test, _ = prepared(minutes, metrics)
    return det.k_comparison(train, test, list(metrics))


def parse_time(values):
    """문자열 시각 또는 숫자(초·밀리초) 시각을 datetime으로."""
    if pd.api.types.is_numeric_dtype(values):
        return pd.to_datetime(values, unit="ms" if values.dropna().abs().median() > 1e11 else "s", errors="coerce")
    return pd.to_datetime(values, errors="coerce")


def read_csv(text):
    try:
        raw = pd.read_csv(io.StringIO(text))
    except Exception as error:
        raise ValueError(f"파일을 읽지 못했습니다. 쉼표로 구분된 CSV인지 확인해 주세요: {error}")
    if len(raw.columns) < 2:
        raise ValueError("컬럼이 두 개 이상 있어야 합니다 (시각과 지표 값).")
    return raw


class EvaluationService:
    def __init__(self, store, settings):
        self.store = store
        self.settings = settings

    # -- 성능 평가 -----------------------------------------------------------
    def _evaluated(self, d):
        _, test, _ = prepared(d.minutes, d.metrics)
        center, spread = baseline(d.minutes, d.method, d.metrics)
        return test, det.detect(test, center, spread, d.k, list(d.metrics))

    def evaluate(self, d):
        """과거 데이터의 앞 70%로 기준을 정하고 뒤 30%에 적용한 성능."""
        _, _, cut_time = prepared(d.minutes, d.metrics)
        test, evaluated = self._evaluated(d)
        comparison = k_table(d.minutes, d.metrics)
        best = comparison.loc[comparison["F1"].idxmax()]
        anomaly_days = test[test["is_anomaly"] == 1].assign(day=lambda x: x["time"].dt.date).groupby("service")["day"].unique()
        all_days = sorted(test["time"].dt.date.unique())
        services = sorted(test["service"].unique())
        row = lambda r: {"method": r["방식"], "k": float(r["K"]), "precision": r["Precision"], "recall": r["Recall"], "f1": r["F1"], "fp": int(r["오탐 수"])}
        return clean({"score": score_dict(det.evaluate(test["is_anomaly"] == 1, evaluated["pred"])),
                      "cut_time": cut_time, "test_points": len(test),
                      "comparison": [row(r) for _, r in comparison.iterrows()], "best": row(best), "services": services,
                      "days": {s: sorted(anomaly_days[s]) if s in anomaly_days.index else all_days for s in services}})

    def day_series(self, d, service, day):
        _, evaluated = self._evaluated(d)
        one_day = evaluated[(evaluated["service"] == service) & (evaluated["time"].dt.date == pd.Timestamp(day).date())]
        return clean({"service": service, "day": day, "metrics": list(d.metrics), "minutes": d.minutes,
                      "series": series(one_day.sort_values("time"), d.metrics)})

    # -- 컬럼 매핑 -----------------------------------------------------------
    def mapping_sample(self):
        raw = self.store.fetch_metrics(limit=300)
        mapping = self.settings.load()["mapping"]
        if raw.empty:
            return {"has_data": False, "mapping": mapping, "defaults": DEFAULTS["mapping"]}
        return clean({"has_data": True, "mapping": mapping, "defaults": DEFAULTS["mapping"], "columns": list(raw.columns),
                      "sample_size": len(raw), "rows": raw.tail(4).astype(str).to_dict("records")})

    def mapping_check(self, chosen):
        """고른 컬럼이 역할에 맞게 읽히는지 점검하고, 매핑한 결과를 미리 보여줌."""
        raw = self.store.fetch_metrics(limit=300)
        if raw.empty:
            return {"has_data": False}
        scale = 100.0 if chosen.get("unit") == "percent" else 1.0
        rows = []
        for role, title in MAPPING_ROLES + [("label", "정답 라벨")]:
            column = chosen.get(role)
            if not column or column not in raw.columns:
                rows.append({"role": role, "title": title, "column": None, "example": "–", "kind": "na", "text": "쓰지 않음"})
                continue
            values = raw[column]
            example = ", ".join(str(v)[:19] for v in values.dropna().head(2)) or "–"
            if role == "time":
                ok = pd.to_datetime(values, errors="coerce").notna().mean()
                kind, text = ("ok", f"시각으로 읽음 ({ok:.0%})") if ok >= 0.99 else ("alarm", f"시각으로 읽히지 않는 값 {1 - ok:.0%}")
            elif role == "service":
                count = values.astype(str).nunique()
                kind, text = ("ok", f"서비스 {count}개") if count <= 200 else ("alarm", f"값이 {count}종류라 서비스 이름이 아닐 수 있음")
            elif role == "label":
                numbers = pd.to_numeric(values, errors="coerce")
                ok = numbers.notna().all() and numbers.isin([0, 1]).all()
                kind, text = ("ok", f"0/1로 읽음 (1이 {int((numbers > 0).sum())}행)") if ok else ("alarm", "0과 1이 아닌 값이 있음")
            else:
                numbers = pd.to_numeric(values, errors="coerce") / scale
                ok = numbers.notna().mean()
                if ok < 0.99:
                    kind, text = "alarm", f"숫자로 읽히지 않는 값 {1 - ok:.0%}"
                elif numbers.max() > 1.5:
                    kind, text = "alarm", f"값이 최대 {numbers.max():,.1f}. 단위를 퍼센트로 바꿔 보세요"
                else:
                    kind, text = "ok", f"{numbers.min():.1%} ~ {numbers.max():.1%}"
            rows.append({"role": role, "title": title, "column": column, "example": example, "kind": kind, "text": text})
        used = [chosen.get(role) for role, _ in MAPPING_ROLES]
        duplicated = sorted({c for c in used if c and used.count(c) > 1})
        preview, preview_error = [], None
        try:
            mapped = apply_mapping(raw, chosen, ALL_METRICS).tail(5)
            for r in mapped.to_dict("records"):
                item = {"time": str(r["time"]), "service": r["service"], "cpu_usage": pct(r["cpu_usage"]), "memory_usage": pct(r["memory_usage"])}
                if "is_anomaly" in r:
                    item["label"] = int(r["is_anomaly"])
                preview.append(item)
        except Exception as error:
            preview_error = f"이 매핑으로는 데이터를 읽을 수 없습니다: {error}"
        return clean({"has_data": True, "rows": rows, "problems": sum(r["kind"] == "alarm" for r in rows), "duplicated": duplicated,
                      "sample_size": len(raw), "preview": preview, "preview_error": preview_error})

    # -- 내 데이터로 시험 ----------------------------------------------------
    @staticmethod
    def sample_csv():
        """업로드 기능을 시험해 볼 예시 파일 (서비스 3개, 3일)."""
        df = history()
        part = df[(df["time"] >= "2021-08-27") & (df["time"] < "2021-08-30")
                  & df["service"].isin(["dbservice1", "redisservice1", "webservice2"])]
        part = part.rename(columns={"time": "timestamp", "cpu_usage": "cpu", "memory_usage": "mem", "is_anomaly": "label"})
        return part[["timestamp", "service", "cpu", "mem", "label"]].to_csv(index=False)

    @staticmethod
    def trial_inspect(text):
        """올린 CSV의 컬럼과, 역할별로 짐작한 컬럼."""
        raw = read_csv(text)
        columns = [str(c) for c in raw.columns]
        guess = lambda words: next((c for c in columns if any(w in c.lower() for w in words)), None)
        time_col = guess(["time", "date", "시각", "ts"]) or columns[0]
        service_col, label_col = guess(["service", "host", "name", "서비스"]), guess(["label", "anomaly", "정답"])
        numeric = [str(c) for c in raw.columns if pd.api.types.is_numeric_dtype(raw[c]) and str(c) not in (time_col, service_col, label_col)]
        return clean({"columns": columns, "numeric": numeric, "rows": len(raw),
                      "guess": {"time": time_col, "service": service_col, "label": label_col, "values": numeric[:2]}})

    def _trial(self, text, time_col, service_col, label_col, value_cols):
        d = self.settings.detection()
        raw = read_csv(text)
        raw.columns = [str(c) for c in raw.columns]
        missing = [c for c in [time_col, service_col, label_col, *value_cols] if c and c not in raw.columns]
        if missing:
            raise ValueError("파일에 없는 컬럼입니다: " + ", ".join(missing))
        if not value_cols:
            raise ValueError("숫자로 된 지표 컬럼을 하나 이상 골라 주세요.")
        data = pd.DataFrame({"time": parse_time(raw[time_col]), "service": raw[service_col].astype(str) if service_col else "전체"})
        for column in value_cols:
            data[column] = pd.to_numeric(raw[column], errors="coerce")
        if label_col:
            data["is_anomaly"] = (pd.to_numeric(raw[label_col], errors="coerce").fillna(0) > 0).astype(int)
        dropped = int(data["time"].isna().sum())
        data = data.dropna(subset=["time"])
        if len(data) < 20:
            raise ValueError("시각으로 읽을 수 있는 행이 너무 적습니다. 시각 컬럼을 다시 골라 주세요.")
        grouped = det.aggregate(data, d.minutes, value_cols)
        train, test, cut = det.split_by_time(grouped)
        center, spread = det.make_baseline(train, d.method, value_cols)
        detected = det.detect(test, center, spread, d.k, value_cols)
        events = det.to_events(detected, value_cols, d.gap_minutes)
        events = events[events["points"] >= d.min_points]
        return d, data, grouped, test, cut, detected, events, dropped

    def trial_run(self, text, time_col, service_col, label_col, value_cols, service=None):
        d, data, grouped, test, cut, detected, events, dropped = self._trial(text, time_col, service_col, label_col, value_cols)
        services = sorted(detected["service"].unique())
        shown = service if service in services else (services[0] if services else None)
        score = score_dict(det.evaluate(detected["is_anomaly"] == 1, detected["pred"])) if "is_anomaly" in detected.columns else None
        return clean({
            "summary": {"rows": len(data), "services": int(grouped["service"].nunique()), "test_points": len(test),
                        "events": len(events), "cut_time": cut, "dropped": dropped, "criteria": d.criteria_text},
            "score": score, "services": services, "service": shown, "metrics": value_cols, "minutes": d.minutes,
            "series": series(detected[detected["service"] == shown].sort_values("time"), value_cols) if shown else None,
            "events": events.head(100).to_dict("records"), "events_total": len(events)})

    def trial_csv(self, text, time_col, service_col, label_col, value_cols):
        detected = self._trial(text, time_col, service_col, label_col, value_cols)[5]
        return detected[["service", "time"] + value_cols + [f"upper_{c}" for c in value_cols] + ["pred"]].to_csv(index=False)
