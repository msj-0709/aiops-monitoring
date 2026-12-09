#!/usr/bin/env python3
"""리눅스 서버용 수집기. 1분마다 CPU·메모리 사용률을 재고, 지정한 로그 파일에 새로 쌓인 줄을 모니터링 서버로 보냅니다.

파이썬 3.8 이상이면 추가 설치 없이 동작합니다 (표준 라이브러리만 사용, /proc을 직접 읽음).

실행 예:
  export AIOPS_SERVER=https://<모니터링 서버 주소>
  export AIOPS_TOKEN=<서버의 INGEST_TOKEN과 같은 값>
  python3 aiops_agent.py --log /var/log/syslog --log /var/log/nginx/error.log

한 번만 재서 보내고 끝내려면 --once, 보내지 않고 화면에만 찍으려면 --dry-run 을 붙입니다.
"""
import argparse
import datetime as dt
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request

MAX_LINE = 2000          # 로그 한 줄에서 보낼 최대 글자 수
MAX_LINES_PER_TICK = 500  # 한 주기에 보낼 최대 로그 줄 수 (로그가 폭주해도 서버와 네트워크를 지키기 위함)
MAX_BUFFER = 1440        # 서버에 못 보낸 메트릭을 보관할 최대 개수 (1분 주기면 하루치)
ERROR_WORDS = re.compile(r"\b(error|err|crit|critical|fatal|panic|fail|failed|failure|exception|traceback|oom|killed)\b", re.I)
WARNING_WORDS = re.compile(r"\b(warn|warning|timeout|timed out|retry|refused|denied|deprecated)\b", re.I)


def now():
    """UTC 시각 (서버는 모든 시각을 UTC로 다룹니다)."""
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0, tzinfo=None).isoformat()


def read_cpu():
    """/proc/stat의 첫 줄에서 (쉬고 있던 시간, 전체 시간)."""
    with open("/proc/stat", encoding="ascii") as f:
        parts = [int(v) for v in f.readline().split()[1:]]
    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)  # idle + iowait
    return idle, sum(parts[:8])


def cpu_usage(before, after):
    """두 시점 사이에 CPU가 일한 비율 (0 ~ 1, 모든 코어 평균)."""
    total = after[1] - before[1]
    return 0.0 if total <= 0 else max(0.0, min(1.0, 1 - (after[0] - before[0]) / total))


def memory_usage():
    """사용 중인 메모리 비율 (0 ~ 1). 캐시처럼 바로 비울 수 있는 메모리는 사용량에서 뺍니다."""
    info = {}
    with open("/proc/meminfo", encoding="ascii") as f:
        for line in f:
            key, _, rest = line.partition(":")
            info[key] = int(rest.split()[0])
    available = info.get("MemAvailable", info.get("MemFree", 0) + info.get("Buffers", 0) + info.get("Cached", 0))
    return max(0.0, min(1.0, 1 - available / info["MemTotal"]))


def level_of(line):
    if ERROR_WORDS.search(line):
        return "ERROR"
    return "WARNING" if WARNING_WORDS.search(line) else "INFO"


class LogTail:
    """로그 파일에 새로 추가된 줄만 읽음. 파일이 교체(logrotate)되면 새 파일의 처음부터 읽습니다."""

    def __init__(self, path):
        self.path = path
        self.inode = None
        self.offset = 0
        try:
            stat = os.stat(path)
            self.inode, self.offset = stat.st_ino, stat.st_size  # 시작할 때 이미 있던 내용은 보내지 않음
        except OSError as error:
            print(f"[수집기] 로그 파일을 열 수 없습니다 ({path}): {error}. 파일이 생기면 읽기 시작합니다.", file=sys.stderr)

    def read_new(self):
        try:
            stat = os.stat(self.path)
        except OSError:
            return []
        if stat.st_ino != self.inode or stat.st_size < self.offset:
            self.inode, self.offset = stat.st_ino, 0
        if stat.st_size == self.offset:
            return []
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                data = f.read(4 * 1024 * 1024)
        except OSError as error:
            print(f"[수집기] 로그를 읽지 못했습니다 ({self.path}): {error}", file=sys.stderr)
            return []
        end = data.rfind(b"\n")
        if end < 0:
            return []  # 아직 줄이 끝나지 않음
        self.offset += end + 1
        lines = data[:end].decode("utf-8", errors="replace").splitlines()
        return [line.strip()[:MAX_LINE] for line in lines if line.strip()]


def post(server, token, path, rows, timeout=15):
    request = urllib.request.Request(
        server.rstrip("/") + "/api/ingest/" + path, data=json.dumps({"rows": rows}).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token, "User-Agent": "aiops-agent/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status


def main():
    parser = argparse.ArgumentParser(description="CPU·메모리 사용률과 로그를 모니터링 서버로 보내는 수집기")
    parser.add_argument("--server", default=os.environ.get("AIOPS_SERVER"), help="모니터링 서버 주소 (환경변수 AIOPS_SERVER)")
    parser.add_argument("--name", default=os.environ.get("AIOPS_NAME") or socket.gethostname(), help="화면에 보일 이 서버의 이름 (기본값: 호스트 이름)")
    parser.add_argument("--interval", type=int, default=60, help="재는 주기(초). 기본 60")
    parser.add_argument("--log", action="append", default=[], help="지켜볼 로그 파일. 여러 번 쓸 수 있음")
    parser.add_argument("--once", action="store_true", help="한 번만 재서 보내고 끝냄")
    parser.add_argument("--dry-run", action="store_true", help="보내지 않고 화면에만 출력")
    args = parser.parse_args()
    token = os.environ.get("AIOPS_TOKEN")  # 명령줄에 적으면 ps에 보이므로 환경변수로만 받음
    if not args.dry_run and not (args.server and token):
        raise SystemExit("AIOPS_SERVER(또는 --server)와 AIOPS_TOKEN 환경변수가 필요합니다. 먼저 --dry-run 으로 시험해 볼 수 있습니다.")

    tails = [LogTail(path) for path in args.log]
    metrics, logs = [], []
    print(f"[수집기] '{args.name}' 시작. 주기 {args.interval}초, 로그 파일 {len(tails)}개.", flush=True)
    before = read_cpu()
    time.sleep(1 if args.once else args.interval)
    while True:
        tick = time.time()
        after = read_cpu()
        stamp = now()
        metrics.append({"time": stamp, "service": args.name, "cpu_usage": round(cpu_usage(before, after), 4), "memory_usage": round(memory_usage(), 4)})
        before = after
        for tail in tails:
            lines = tail.read_new()
            if len(lines) > MAX_LINES_PER_TICK:
                skipped = len(lines) - MAX_LINES_PER_TICK
                lines = lines[:MAX_LINES_PER_TICK] + [f"[수집기] 로그가 많아 {skipped}줄을 건너뛰었습니다 ({tail.path})"]
            logs.extend({"time": stamp, "service": args.name, "level": level_of(line), "content": line} for line in lines)
        metrics, logs = metrics[-MAX_BUFFER:], logs[-5000:]

        if args.dry_run:
            print(json.dumps(metrics[-1], ensure_ascii=False), f"| 로그 {len(logs)}줄", flush=True)
            for row in logs[:5]:
                print("   ", row["level"], row["content"][:120])
            metrics, logs = [], []
        else:
            try:
                post(args.server, token, "metrics", metrics)
                sent_logs = len(logs)
                for i in range(0, len(logs), 1000):
                    post(args.server, token, "logs", logs[i:i + 1000])
                print(f"[수집기] {stamp} 전송: CPU {metrics[-1]['cpu_usage']:.1%}, 메모리 {metrics[-1]['memory_usage']:.1%}, 로그 {sent_logs}줄"
                      + (f" (밀린 메트릭 {len(metrics) - 1}건 포함)" if len(metrics) > 1 else ""), flush=True)
                metrics, logs = [], []
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", errors="replace")[:200]
                print(f"[수집기] 서버가 받지 않았습니다 ({error.code}): {detail}", file=sys.stderr, flush=True)
                if error.code in (401, 422, 503):
                    metrics, logs = [], []  # 다시 보내도 같은 결과이므로 버림
            except Exception as error:  # 네트워크 문제: 다음 주기에 밀린 것과 함께 다시 보냄
                print(f"[수집기] 보내지 못했습니다. 다음 주기에 다시 시도합니다: {error}", file=sys.stderr, flush=True)
        if args.once:
            break
        time.sleep(max(1.0, args.interval - (time.time() - tick)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[수집기] 중지했습니다.")
