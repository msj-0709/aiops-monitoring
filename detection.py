"""통계 기반 이상 탐지 로직 (노트북과 동일한 규칙).

- 서비스별로 '평소 범위'의 위쪽 기준(중심값 + K×퍼진 정도)을 정하고, 그 기준을 넘으면 이상으로 판단
- 방식: 'std' = 평균 + K×표준편차, 'mad' = 중앙값 + K×보정 MAD(MAD×1.4826)
"""
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
METHOD_NAMES = {"std": "평균 ± K·표준편차", "mad": "중앙값 ± K·보정 MAD"}
MAD_SCALE = 1.4826


def load_history():
    """전처리된 과거 메트릭 (서비스·1분 단위 CPU/메모리 + 정답 라벨)."""
    df = pd.read_csv(DATA_DIR / "metrics.csv.gz", parse_dates=["time"])
    return df


def load_logs():
    """전처리된 로그 (시각은 메트릭과 같은 UTC 기준)."""
    df = pd.read_csv(DATA_DIR / "logs.csv.gz", parse_dates=["time", "anomaly_start", "anomaly_end"])
    return df


def load_business_logs():
    """업무 로그 (GAIA MicroSS business 로그 중 시연 구간만 담아 둔 것, 시각은 UTC). 파일이 없으면 빈 표."""
    path = DATA_DIR / "business_logs.csv.gz"
    if not path.exists():
        return pd.DataFrame(columns=["service", "time", "level", "content"])
    return pd.read_csv(path, parse_dates=["time"])


def aggregate(df, minutes, metrics):
    """집계 단위(분)로 묶어 지표는 평균, 정답 라벨은 최댓값으로 집계."""
    out = df.copy()
    out["time"] = pd.to_datetime(out["time"]).dt.floor(f"{int(minutes)}min")
    agg = {m: "mean" for m in metrics}
    if "is_anomaly" in out.columns:
        agg["is_anomaly"] = "max"
    if "anomaly_type" in out.columns:
        agg["anomaly_type"] = "first"  # 묶음 안에서 비어 있지 않은 첫 값
    out = out.groupby(["service", "time"], as_index=False).agg(agg)
    return out.sort_values(["service", "time"]).reset_index(drop=True)


def split_by_time(df, ratio=0.7):
    """시간 순서로 앞 ratio는 기준 설정용, 나머지는 평가용."""
    cut_time = df["time"].quantile(ratio)
    return df[df["time"] <= cut_time], df[df["time"] > cut_time], cut_time


def make_baseline(train, method, metrics):
    """서비스별 중심값(center)과 퍼진 정도(spread)."""
    grouped = train.groupby("service")[metrics]
    if method == "std":
        center, spread = grouped.mean(), grouped.std()
    else:
        center = grouped.median()
        spread = grouped.agg(lambda x: MAD_SCALE * (x - x.median()).abs().median())
    # 퍼진 정도가 0이면 기준이 중심값과 같아지므로 아주 작은 값으로 대체
    spread = spread.fillna(0).clip(lower=1e-9)
    return center, spread


def mix_baseline(center, spread, overrides):
    """일부 서비스만 다른 방식의 기준을 쓰도록 합침. overrides: {서비스: (center, spread)}"""
    center, spread = center.copy(), spread.copy()
    for service, (other_center, other_spread) in overrides.items():
        if service in center.index and service in other_center.index:
            center.loc[service] = other_center.loc[service]
            spread.loc[service] = other_spread.loc[service]
    return center, spread


def detect(df, center, spread, k, metrics, k_by_service=None):
    """지표별로 기준을 넘는지 판단. over_<지표>, upper_<지표>, z_<지표>, pred 컬럼 추가.

    k_by_service에 {서비스: K}를 주면 그 서비스만 다른 K를 씁니다.
    """
    out = df.copy()
    k_values = np.full(len(out), float(k))
    if k_by_service:
        k_values = out["service"].map(k_by_service).astype(float).fillna(float(k)).to_numpy()
    pred = np.zeros(len(out), dtype=bool)
    for m in metrics:
        c = out["service"].map(center[m]).to_numpy(dtype=float)
        s = out["service"].map(spread[m]).to_numpy(dtype=float)
        values = out[m].to_numpy(dtype=float)
        out[f"upper_{m}"] = c + k_values * s
        out[f"z_{m}"] = (values - c) / s
        over = values > c + k_values * s  # 기준이 없는 서비스(NaN)는 False
        out[f"over_{m}"] = over
        pred |= over
    out["pred"] = pred
    return out


def evaluate(actual, pred):
    actual = np.asarray(actual).astype(bool)
    pred = np.asarray(pred).astype(bool)
    tp = int((pred & actual).sum())
    fp = int((pred & ~actual).sum())
    fn = int((~pred & actual).sum())
    tn = int((~pred & ~actual).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"Precision": round(precision, 3), "Recall": round(recall, 3), "F1": round(f1, 3),
            "오탐 수": fp, "미탐 수": fn, "정탐 수": tp, "정상 판정 수": tn}


def per_service(test, center, spread, k, metrics, k_by_service=None, labels=None, methods=None):
    """서비스별 탐지 기준(평소 값, 상한)과 그 서비스만 따로 본 성능. methods: {서비스: 방식 이름}"""
    labels = labels or {}
    k_by_service = k_by_service or {}
    methods = methods or {}
    detected = detect(test, center, spread, k, metrics, k_by_service)
    rows = []
    for service, group in detected.groupby("service"):
        own_k = float(k_by_service.get(service) or k)
        row = {"서비스": service}
        if methods:
            row["방식"] = methods.get(service, "")
        row["K"] = f"{own_k:g}" + (" (따로 지정)" if k_by_service.get(service) else "")
        for m in metrics:
            name = labels.get(m, m)
            c, s = float(center[m].get(service, float("nan"))), float(spread[m].get(service, float("nan")))
            row[f"{name} 평소"] = "" if c != c else f"{c:.1%}"
            row[f"{name} 상한"] = "" if c != c else f"{c + own_k * s:.1%}"
        score = evaluate(group["is_anomaly"] == 1, group["pred"])
        row.update({"실제 장애 시점": f"{int((group['is_anomaly'] == 1).sum()):,}", "Precision": f"{score['Precision']:.3f}",
                    "Recall": f"{score['Recall']:.3f}", "F1": f"{score['F1']:.3f}", "오탐 수": f"{score['오탐 수']:,}"})
        rows.append(row)
    return pd.DataFrame(rows)


def k_comparison(train, test, metrics, ks=(2, 2.5, 3, 3.5, 4)):
    """두 방식 × 여러 K의 성능 비교 표."""
    rows = []
    actual = test["is_anomaly"] == 1
    for method, name in METHOD_NAMES.items():
        center, spread = make_baseline(train, method, metrics)
        for k in ks:
            result = evaluate(actual, detect(test, center, spread, k, metrics)["pred"])
            rows.append({"방식": name, "K": k, **{key: result[key] for key in ["Precision", "Recall", "F1", "오탐 수", "미탐 수", "정탐 수"]}})
    return pd.DataFrame(rows)


def to_events(detected, metrics, gap_minutes):
    """이상으로 판단된 연속 구간을 서비스별 '이벤트'로 묶음."""
    columns = ["service", "start", "end", "points", "peak_metric", "peak_value", "peak_upper", "peak_z", "actual_type"]
    hits = detected[detected["pred"]].sort_values(["service", "time"])
    events = []
    for service, group in hits.groupby("service"):
        new_event = group["time"].diff() > pd.Timedelta(minutes=gap_minutes)
        for _, block in group.groupby(new_event.cumsum()):
            best = (None, -np.inf, None, None)
            for m in metrics:
                idx = block[f"z_{m}"].idxmax()
                if block.loc[idx, f"over_{m}"] and block.loc[idx, f"z_{m}"] > best[1]:
                    best = (m, float(block.loc[idx, f"z_{m}"]), float(block.loc[idx, m]), float(block.loc[idx, f"upper_{m}"]))
            actual_type = None
            if "anomaly_type" in block.columns and block["anomaly_type"].notna().any():
                actual_type = block["anomaly_type"].dropna().iloc[0]
            events.append({"service": service, "start": block["time"].min(), "end": block["time"].max(),
                           "points": len(block), "peak_metric": best[0], "peak_value": best[2],
                           "peak_upper": best[3], "peak_z": best[1], "actual_type": actual_type})
    out = pd.DataFrame(events, columns=columns)
    return out.sort_values("start", ascending=False).reset_index(drop=True)
