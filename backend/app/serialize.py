"""pandas·numpy 값을 JSON으로 보낼 수 있는 기본 자료형으로 바꿈 (NaN은 null, 시각은 ISO 문자열)."""
import datetime as dt
import math
import threading
import time

import numpy as np
import pandas as pd


def clean(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [clean(v) for v in value]
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return clean(float(value))
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, np.ndarray):
        return [clean(v) for v in value.tolist()]
    if isinstance(value, pd.Series):
        return [clean(v) for v in value.tolist()]
    if isinstance(value, pd.DataFrame):
        return [clean(r) for r in value.to_dict("records")]
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def series(df, metrics, extra=()):
    """그래프용 시계열을 컬럼 단위 배열로 (행 단위보다 전송량이 작음)."""
    out = {"time": clean(df["time"])}
    for m in metrics:
        for column in (m, f"upper_{m}", f"over_{m}"):
            if column in df.columns:
                out[column] = clean(df[column])
    for column in extra:
        if column in df.columns:
            out[column] = clean(df[column])
    out["label_runs"] = label_runs(df)
    return out


def label_runs(df):
    """정답 라벨(is_anomaly=1)이 이어지는 구간의 [시작, 끝] 목록."""
    if "is_anomaly" not in df.columns or df.empty:
        return []
    flagged = df["is_anomaly"] == 1
    block = (flagged != flagged.shift()).cumsum()
    return [[clean(g["time"].min()), clean(g["time"].max())] for _, g in df[flagged].groupby(block[flagged])]


class TTLCache:
    """짧은 시간 동안 계산 결과를 재사용. 여러 화면이 동시에 조회해도 저장소는 한 번만 읽습니다."""

    def __init__(self, seconds):
        self.seconds = seconds
        self._items = {}
        self._lock = threading.Lock()

    def get(self, key, factory):
        with self._lock:
            hit = self._items.get(key)
            if hit and time.monotonic() - hit[0] < self.seconds:
                return hit[1]
            value = factory()
            self._items = {key: (time.monotonic(), value)}  # 가장 최근 키 하나만 보관
            return value

    def clear(self):
        with self._lock:
            self._items = {}
