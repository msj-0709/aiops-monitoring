"""서비스마다 수집기(producer.py)를 하나씩, 서로 다른 프로세스로 띄움.

  python run_all.py --reset                          # 저장소를 비우고 모든 서비스의 수집기를 시작
  python run_all.py --only webservice1,webservice2   # 일부 서비스만
  python run_all.py --reset --speed 20               # 더 천천히

수집기는 서로 독립적입니다. 하나가 죽어도 나머지는 계속 보내고, 대시보드에서는 그 서비스의 값만 멈춥니다.
Ctrl+C를 누르면 모두 멈춥니다.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

from producer import (CONFIG, DEFAULT_MINUTES, DEFAULT_SPEED, DEFAULT_START, join_clock, load_secrets_file, new_clock,
                      read_toml)
from storage import get_store

ROOT = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser(description="서비스마다 수집기를 하나씩 실행")
    parser.add_argument("--only", default="", help="쉼표로 구분한 서비스 목록 (비우면 services.toml의 전체)")
    parser.add_argument("--reset", action="store_true", help="시작 전에 저장소를 비우고 재생 시계를 새로 시작")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED)
    args = parser.parse_args()
    if not CONFIG.exists():
        raise SystemExit("services.toml이 없습니다. 먼저 python setup_services.py 를 실행하세요.")
    services = sorted(read_toml(CONFIG))
    if args.only:
        wanted = [s.strip() for s in args.only.split(",") if s.strip()]
        unknown = [s for s in wanted if s not in services]
        if unknown:
            raise SystemExit(f"services.toml에 없는 서비스입니다: {', '.join(unknown)}")
        services = wanted

    load_secrets_file()
    store = get_store()
    print(f"저장소: {store.name}")
    if args.reset:
        store.reset()
        new_clock(store, args.start, args.minutes, args.speed)  # 모든 수집기가 같이 볼 재생 시계
        print("저장소를 비우고 재생 시계를 새로 시작했습니다.")
    else:
        # 다른 컴퓨터에서 이미 돌고 있는 재생 시계가 있으면 거기에 합류 (없거나 끝났으면 새로 시작)
        _, created = join_clock(store, args.start, args.minutes, args.speed)
        print("재생 시계를 새로 시작했습니다." if created else "이미 돌고 있는 재생 시계에 합류합니다.")
    print(f"수집기 {len(services)}개를 띄웁니다: {', '.join(services)}")
    children = {name: subprocess.Popen([sys.executable, str(ROOT / "producer.py"), name], cwd=ROOT) for name in services}
    try:
        while any(child.poll() is None for child in children.values()):
            time.sleep(1)
        failed = [name for name, child in children.items() if child.returncode]
        print("모든 수집기가 끝났습니다." + (f" 오류로 끝난 수집기: {', '.join(failed)}" if failed else ""))
    except KeyboardInterrupt:
        for child in children.values():
            child.terminate()
        print("모든 수집기를 멈췄습니다.")


if __name__ == "__main__":
    main()
