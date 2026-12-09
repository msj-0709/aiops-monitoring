"""과거 데이터를 실제 시간차를 두고 저장소에 흘려보내는 프로그램 (실시간 수집을 대신함).

실행 예:
  python producer.py --reset                 # 2021-08-29 18:30부터 60배속
  python producer.py --reset --speed 20      # 더 천천히

Supabase를 쓰려면 프로젝트 루트의 .env에 SUPABASE_URL과 SUPABASE_SERVICE_KEY를 넣습니다. 없으면 로컬 SQLite를 씁니다.
"""
import argparse
import time

import pandas as pd

from backend.app.config import load_env_file
from backend.app.core.detection import load_history, load_logs
from backend.app.storage import get_store

DEFAULT_START = "2021-08-29 18:30"  # 평가 기간 중 여러 서비스에서 장애가 이어지는 구간의 30분 전


def replay(store, start=DEFAULT_START, minutes=240, speed=60, services=(), report=print):
    """start부터 minutes분의 데이터를 speed배속으로 전송. speed가 0이면 기다리지 않고 한꺼번에 넣습니다."""
    start = pd.Timestamp(start)
    end = start + pd.Timedelta(minutes=minutes)
    metrics, logs = load_history(), load_logs()
    metrics = metrics[(metrics["time"] >= start) & (metrics["time"] < end)]
    logs = logs[(logs["time"] >= start) & (logs["time"] < end)]
    if services:
        metrics = metrics[metrics["service"].isin(services)]
        logs = logs[logs["service"].isin(services)]
    if metrics.empty:
        raise SystemExit("해당 구간에 메트릭 데이터가 없습니다. --start 값을 확인하세요.")
    logs = logs.assign(minute=logs["time"].dt.floor("min"))
    logs_by_minute = {minute: group for minute, group in logs.groupby("minute")}
    interval = 60.0 / speed if speed else 0.0
    sent_metrics = sent_logs = 0
    for minute, group in metrics.groupby("time"):
        tick = time.time()
        rows = [{"time": minute.isoformat(), "service": r.service, "cpu_usage": float(r.cpu_usage),
                 "memory_usage": float(r.memory_usage), "is_anomaly": int(r.is_anomaly),
                 "anomaly_type": r.anomaly_type if isinstance(r.anomaly_type, str) else None}
                for r in group.itertuples()]
        store.insert_metrics(rows)
        sent_metrics += len(rows)
        if minute in logs_by_minute:
            log_rows = [{"time": r.time.isoformat(), "service": r.service, "level": r.level, "content": r.content}
                        for r in logs_by_minute[minute].itertuples()]
            store.insert_logs(log_rows)
            sent_logs += len(log_rows)
        anomalies = sum(row["is_anomaly"] for row in rows)
        report(f"[전송] 데이터 시각 {minute} | 메트릭 {len(rows)}행" + (f" | 장애 구간 {anomalies}개 서비스" if anomalies else ""))
        time.sleep(max(0.0, interval - (time.time() - tick)))
    return sent_metrics, sent_logs


def main():
    parser = argparse.ArgumentParser(description="과거 데이터를 시간차를 두고 저장소에 전송")
    parser.add_argument("--start", default=DEFAULT_START, help="재생을 시작할 데이터 시각 (UTC)")
    parser.add_argument("--minutes", type=int, default=240, help="재생할 데이터 길이(분)")
    parser.add_argument("--speed", type=float, default=60, help="배속. 60이면 데이터 1분이 실제 1초")
    parser.add_argument("--services", default="", help="쉼표로 구분한 서비스 목록 (비우면 전체)")
    parser.add_argument("--reset", action="store_true", help="시작 전에 저장소의 기존 스트림 삭제")
    args = parser.parse_args()

    load_env_file()
    store = get_store()
    print(f"저장소: {store.name}")
    if args.reset:
        store.reset()
        print("기존 스트림을 비웠습니다.")
    print(f"{args.start}부터 {args.minutes}분 구간을 {args.speed:g}배속으로 전송합니다. Ctrl+C로 중지.")
    try:
        sent = replay(store, args.start, args.minutes, args.speed, [s.strip() for s in args.services.split(",") if s.strip()],
                      report=lambda line: print(line, flush=True))
        print(f"전송 완료: 메트릭 {sent[0]}행, 로그 {sent[1]}행")
    except KeyboardInterrupt:
        print("중지했습니다.")


if __name__ == "__main__":
    main()
