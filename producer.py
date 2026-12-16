"""서비스 하나의 수집기. 그 서비스의 메트릭 기록과 로그 파일을 읽어, 실제 시간차를 두고 저장소로 보냅니다.

서비스마다 하나씩 따로 실행합니다. 서비스마다 로그 파일의 위치가 다르며, 위치는 services.toml에 적혀 있습니다.

  python setup_services.py                 # 처음 한 번: 서비스별 폴더와 services.toml 만들기
  python producer.py webservice2           # webservice2의 수집기 하나만 실행
  python producer.py dbservice1 --log D:/logs/db1/app.log     # 로그 위치를 직접 지정
  python run_all.py --reset                # 모든 서비스의 수집기를 각각 띄움 (서비스마다 프로세스 하나)
  python producer.py --reset               # 저장소를 비우고 재생 시계를 처음으로 되돌림 (수집기는 띄우지 않음)

여러 수집기가 따로 떠 있어도 같은 시점의 데이터를 보내도록, '재생 시계'(언제 시작했고 몇 배속인지)를
저장소에 적어 두고 함께 봅니다. 나중에 띄운 수집기는 그동안 쌓인 것을 먼저 보내고 합류합니다.

저장소: SUPABASE_URL과 SUPABASE_SERVICE_KEY가 환경변수나 .streamlit/secrets.toml에 있으면 Supabase,
없으면 로컬 SQLite(stream.db)를 사용합니다.
"""
import argparse
import os
import time
from pathlib import Path

import pandas as pd

from storage import get_store

ROOT = Path(__file__).parent
CONFIG = ROOT / "services.toml"
DEFAULT_START = "2021-08-29 18:30"  # 평가 기간 중 여러 서비스에서 장애가 이어지는 구간의 30분 전
DEFAULT_MINUTES = 240
DEFAULT_SPEED = 60.0


def read_toml(path):
    import tomllib  # 파이썬 3.11 이상
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


def load_secrets_file():
    """웹앱과 같은 설정을 쓰도록 .streamlit/secrets.toml이 있으면 환경변수로 읽어 둠."""
    path = ROOT / ".streamlit" / "secrets.toml"
    if not path.exists():
        return
    for key, value in read_toml(path).items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)


def service_paths(service, metrics_path=None, log_path=None):
    """이 서비스의 수집기가 읽을 메트릭 기록과 로그 파일의 위치 (명령줄 > services.toml)."""
    entry = {}
    if CONFIG.exists():
        services = read_toml(CONFIG)
        if service not in services and not (metrics_path and log_path):
            raise SystemExit(f"services.toml에 '{service}'가 없습니다. 있는 서비스: {', '.join(sorted(services))}")
        entry = services.get(service, {})
    elif not (metrics_path and log_path):
        raise SystemExit("services.toml이 없습니다. 먼저 python setup_services.py 를 실행하세요.")
    resolve = lambda p: Path(p) if Path(p).is_absolute() else ROOT / p
    return resolve(metrics_path or entry["metrics"]), resolve(log_path or entry["log"])


def read_log_file(path):
    """로그 파일('시각 | 수준 | 내용')을 읽어 (시각, 수준, 내용) 목록으로. 형식이 다른 줄은 건너뜀."""
    rows = []
    if not path.exists():
        print(f"로그 파일이 없습니다: {path} (메트릭만 보냅니다)")
        return rows
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\n").split(" | ", 2)
            if len(parts) != 3:
                continue
            try:
                rows.append((pd.Timestamp(parts[0]), parts[1].strip(), parts[2]))
            except ValueError:
                continue
    return rows


# ---------------------------------------------------------------------------
# 재생 시계: 따로 떠 있는 수집기들이 같은 데이터 시각을 보도록 저장소에 적어 둠
# ---------------------------------------------------------------------------
def new_clock(store, start, minutes, speed):
    clock = {"wall": time.time(), "start": pd.Timestamp(start).isoformat(), "minutes": int(minutes), "speed": float(speed)}
    store.put_state("replay", "clock", clock)
    return clock


def data_time(clock):
    """지금 이 순간에 해당하는 데이터 시각."""
    elapsed_minutes = (time.time() - clock["wall"]) * clock["speed"] / 60.0
    return pd.Timestamp(clock["start"]) + pd.Timedelta(minutes=elapsed_minutes)


def clock_end(clock):
    return pd.Timestamp(clock["start"]) + pd.Timedelta(minutes=clock["minutes"])


def join_clock(store, start, minutes, speed):
    """돌고 있는 재생 시계가 있으면 거기에 합류하고, 없거나 끝났으면 새로 시작."""
    clock = store.get_state("replay").get("clock")
    if clock and data_time(clock) < clock_end(clock):
        return clock, False
    return new_clock(store, start, minutes, speed), True


def already_sent_until(store, service, clock):
    """이 서비스가 이번 재생에서 이미 보낸 마지막 데이터 시각. 다시 띄웠을 때 같은 값을 두 번 보내지 않기 위함."""
    try:
        rows = store.fetch_metrics(limit=8000)
        mine = rows[rows["service"] == service]
        if len(mine) == 0:
            return None
        last = pd.to_datetime(mine["time"], utc=True).max().tz_convert(None)
        if pd.Timestamp(clock["start"]) <= last <= clock_end(clock):
            return last
    except Exception:
        pass
    return None


def run_service(store, service, metrics_path, log_path, clock, report=print):
    """재생 시계에 맞춰 이 서비스의 메트릭과 로그를 보냄. 보낸 (메트릭 행 수, 로그 줄 수)를 돌려줌."""
    metrics = pd.read_csv(metrics_path, parse_dates=["time"])
    end = clock_end(clock)
    sent_until = pd.Timestamp(clock["start"]) - pd.Timedelta(minutes=1)  # 늦게 띄워도 그동안 쌓인 것부터 따라잡음
    metrics = metrics[(metrics["time"] > sent_until) & (metrics["time"] < end)].sort_values("time")
    logs = [row for row in read_log_file(log_path) if sent_until < row[0] < end]
    report(f"[{service}] 메트릭 {metrics_path}, 로그 {log_path}")
    resumed = already_sent_until(store, service, clock)
    if resumed is not None:
        sent_until = max(sent_until, resumed)  # 멈췄다가 다시 띄운 경우: 이미 보낸 다음부터 이어서 보냄
        report(f"[{service}] {resumed:%H:%M}까지는 이미 보냈습니다. 그다음부터 이어서 보냅니다.")
    report(f"[{service}] 지금 데이터 시각은 {data_time(clock):%Y-%m-%d %H:%M}입니다. {end:%H:%M}까지 {clock['speed']:g}배속으로 보냅니다.")
    sent_metrics = sent_logs = 0
    while True:
        now = min(data_time(clock), end)
        due = metrics[(metrics["time"] > sent_until) & (metrics["time"] <= now)]
        due_logs = [row for row in logs if sent_until < row[0] <= now]
        if len(due):
            store.insert_metrics([{"time": r.time.isoformat(), "service": service, "cpu_usage": float(r.cpu_usage),
                                   "memory_usage": float(r.memory_usage), "is_anomaly": int(r.is_anomaly),
                                   "anomaly_type": r.anomaly_type if isinstance(r.anomaly_type, str) else None}
                                  for r in due.itertuples()])
            sent_metrics += len(due)
        if due_logs:
            store.insert_logs([{"time": t.isoformat(), "service": service, "level": level, "content": content}
                               for t, level, content in due_logs])
            sent_logs += len(due_logs)
        if len(due) or due_logs:
            last = due.iloc[-1] if len(due) else None
            fault = " | 장애 구간" if last is not None and int(last["is_anomaly"]) else ""
            usage = f" | CPU {last['cpu_usage']:.1%}, 메모리 {last['memory_usage']:.1%}" if last is not None else ""
            report(f"[{service}] {now:%H:%M}{usage}" + (f" | 로그 {len(due_logs)}줄" if due_logs else "") + fault)
        sent_until = now
        if now >= end:
            return sent_metrics, sent_logs
        time.sleep(max(0.2, 60.0 / clock["speed"]))


def main():
    parser = argparse.ArgumentParser(description="서비스 하나의 메트릭과 로그를 시간차를 두고 저장소에 전송")
    parser.add_argument("service", nargs="?", help="수집할 서비스 이름 (services.toml에 있는 이름)")
    parser.add_argument("--metrics", help="이 서비스의 메트릭 기록 파일 (기본: services.toml의 값)")
    parser.add_argument("--log", help="이 서비스의 로그 파일 (기본: services.toml의 값)")
    parser.add_argument("--reset", action="store_true", help="저장소를 비우고 재생 시계를 새로 시작")
    parser.add_argument("--start", default=DEFAULT_START, help="재생 시계를 새로 시작할 때의 데이터 시각 (UTC)")
    parser.add_argument("--minutes", type=int, default=DEFAULT_MINUTES, help="재생할 데이터 길이(분)")
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED, help="배속. 60이면 데이터 1분이 실제 1초")
    args = parser.parse_args()

    load_secrets_file()
    store = get_store()
    print(f"저장소: {store.name}")
    if args.reset:
        store.reset()
        clock = new_clock(store, args.start, args.minutes, args.speed)
        print(f"저장소를 비우고 재생 시계를 {args.start}부터 새로 시작했습니다.")
        if not args.service:
            return
    elif not args.service:
        raise SystemExit("수집할 서비스 이름을 적어 주세요. 예: python producer.py webservice2\n모든 서비스를 한꺼번에 띄우려면: python run_all.py --reset")
    else:
        clock, created = join_clock(store, args.start, args.minutes, args.speed)
        if created:
            print(f"돌고 있는 재생 시계가 없어 {args.start}부터 새로 시작합니다.")
    metrics_path, log_path = service_paths(args.service, args.metrics, args.log)
    try:
        sent = run_service(store, args.service, metrics_path, log_path, clock, report=lambda line: print(line, flush=True))
        print(f"[{args.service}] 전송 완료: 메트릭 {sent[0]}행, 로그 {sent[1]}줄")
    except KeyboardInterrupt:
        print(f"[{args.service}] 중지했습니다.")


if __name__ == "__main__":
    main()
