"""과거 데이터를 실제 시간차를 두고 저장소에 흘려보내는 프로세스.

웹앱과 별도로 실행합니다. 웹앱은 저장소를 주기적으로 조회해서 새로 들어온 데이터에 반응합니다.

  python producer.py --reset                 # 기본: 2021-08-29 18:30부터 60배속(데이터 1분 = 실제 1초)
  python producer.py --speed 20 --minutes 120
  python producer.py --start "2021-08-19 10:30" --reset

저장소: SUPABASE_URL과 SUPABASE_SERVICE_KEY가 환경변수나 .streamlit/secrets.toml에 있으면 Supabase,
없으면 로컬 SQLite(stream.db)를 사용합니다.
"""
import argparse
import os
import time
from pathlib import Path

import pandas as pd

from detection import load_history, load_logs
from storage import get_store

DEFAULT_START = "2021-08-29 18:30"  # 평가 기간 중 여러 서비스에서 장애가 이어지는 구간의 30분 전


def load_secrets_file():
    """웹앱과 같은 설정을 쓰도록 .streamlit/secrets.toml이 있으면 환경변수로 읽어 둠."""
    path = Path(__file__).parent / ".streamlit" / "secrets.toml"
    if not path.exists():
        return
    try:
        import tomllib
    except ModuleNotFoundError:  # 파이썬 3.10 이하
        return
    for key, value in tomllib.loads(path.read_text(encoding="utf-8")).items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)


def main():
    parser = argparse.ArgumentParser(description="과거 데이터를 시간차를 두고 저장소에 전송")
    parser.add_argument("--start", default=DEFAULT_START, help="재생을 시작할 데이터 시각 (UTC)")
    parser.add_argument("--minutes", type=int, default=240, help="재생할 데이터 길이(분)")
    parser.add_argument("--speed", type=float, default=60, help="배속. 60이면 데이터 1분이 실제 1초")
    parser.add_argument("--services", default="", help="쉼표로 구분한 서비스 목록 (비우면 전체)")
    parser.add_argument("--reset", action="store_true", help="시작 전에 저장소의 기존 스트림 삭제")
    args = parser.parse_args()

    load_secrets_file()
    store = get_store()
    print(f"저장소: {store.name}")
    if args.reset:
        store.reset()
        print("기존 스트림을 비웠습니다.")

    start = pd.Timestamp(args.start)
    end = start + pd.Timedelta(minutes=args.minutes)
    metrics = load_history()
    logs = load_logs()
    metrics = metrics[(metrics["time"] >= start) & (metrics["time"] < end)]
    logs = logs[(logs["time"] >= start) & (logs["time"] < end)]
    if args.services:
        wanted = [s.strip() for s in args.services.split(",") if s.strip()]
        metrics = metrics[metrics["service"].isin(wanted)]
        logs = logs[logs["service"].isin(wanted)]
    if metrics.empty:
        raise SystemExit("해당 구간에 메트릭 데이터가 없습니다. --start 값을 확인하세요.")

    logs = logs.assign(minute=logs["time"].dt.floor("min"))
    logs_by_minute = {minute: group for minute, group in logs.groupby("minute")}
    interval = 60.0 / args.speed
    print(f"{start} ~ {end} 구간을 {args.speed:g}배속으로 전송합니다 (데이터 1분마다 실제 {interval:.2f}초 대기). Ctrl+C로 중지.")

    sent_metrics = sent_logs = 0
    try:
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
            print(f"[전송] 데이터 시각 {minute} | 메트릭 {len(rows)}행"
                  + (f" | 장애 구간 {anomalies}개 서비스" if anomalies else ""), flush=True)
            time.sleep(max(0.0, interval - (time.time() - tick)))
    except KeyboardInterrupt:
        print("중지했습니다.")
    print(f"전송 완료: 메트릭 {sent_metrics}행, 로그 {sent_logs}행")


if __name__ == "__main__":
    main()
