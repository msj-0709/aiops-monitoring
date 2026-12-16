"""서비스마다 자기 폴더에 메트릭 기록과 로그 파일을 따로 만들어 둠 (처음 한 번만 실행).

실제 운영에서는 서비스마다 다른 서버·다른 경로에 로그가 쌓입니다. 그 구조를 그대로 흉내 내기 위해
하나로 합쳐져 있던 과거 데이터를 서비스별로 나눕니다.

  python setup_services.py
  python setup_services.py --business    업무 로그(시연 구간, 1분 단위로 묶은 것)도 로그 파일에 함께 넣음

만들어지는 것:
  services/<서비스>/metrics.csv   그 서비스의 1분 단위 CPU·메모리 기록
  services/<서비스>/app.log       그 서비스의 로그 파일 (한 줄에 "시각 | 수준 | 내용")
  services.toml                   서비스마다 수집기가 읽을 파일 위치. 경로를 바꾸면 다른 위치의 로그를 읽습니다
"""
from pathlib import Path

import sys

import pandas as pd

from detection import load_business_logs, load_history, load_logs

ROOT = Path(__file__).parent
SERVICES_DIR = ROOT / "services"
CONFIG = ROOT / "services.toml"


def main():
    metrics, logs = load_history(), load_logs()
    business = load_business_logs() if "--business" in sys.argv else pd.DataFrame()
    if len(business):  # 실행 로그에 업무 로그를 합쳐 한 로그 파일로 (업무 로그는 시연 구간만 들어 있음)
        logs = pd.concat([logs[["service", "time", "level", "content"]], business[["service", "time", "level", "content"]]], ignore_index=True)
        print(f"업무 로그 {len(business):,}줄을 함께 넣습니다.")
    lines = ["# 서비스마다 수집기(producer.py)가 읽을 파일 위치입니다. 서비스마다 경로가 달라도 됩니다.", ""]
    for service in sorted(metrics["service"].unique()):
        folder = SERVICES_DIR / service
        folder.mkdir(parents=True, exist_ok=True)
        own = metrics[metrics["service"] == service].sort_values("time")
        own[["time", "cpu_usage", "memory_usage", "is_anomaly", "anomaly_type"]].to_csv(folder / "metrics.csv", index=False)
        own_logs = logs[logs["service"] == service].sort_values("time")
        with open(folder / "app.log", "w", encoding="utf-8") as f:
            for row in own_logs.itertuples():
                content = str(row.content).replace("\n", " ")
                f.write(f"{row.time:%Y-%m-%d %H:%M:%S.%f} | {row.level} | {content}\n")
        lines += [f"[{service}]", f'metrics = "services/{service}/metrics.csv"', f'log = "services/{service}/app.log"', ""]
        print(f"{service}: 메트릭 {len(own):,}행, 로그 {len(own_logs):,}줄 → {folder}")
    CONFIG.write_text("\n".join(lines), encoding="utf-8")
    print(f"설정 파일을 만들었습니다: {CONFIG}")


if __name__ == "__main__":
    main()
