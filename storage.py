"""스트림 저장소. 기본은 로컬 SQLite, Supabase 키가 있으면 Supabase(REST API) 사용.

- producer.py가 과거 데이터를 실제 시간차를 두고 넣고(insert), 웹앱이 주기적으로 조회(select)
- 두 저장소 모두 같은 테이블 구조: metric_stream, log_stream
"""
import os
import sqlite3
from pathlib import Path

import pandas as pd
import requests

METRIC_COLUMNS = ["time", "service", "cpu_usage", "memory_usage", "is_anomaly", "anomaly_type"]
LOG_COLUMNS = ["time", "service", "level", "content"]
DEFAULT_DB = str(Path(__file__).parent / "stream.db")


class SQLiteStore:
    name = "로컬 SQLite"

    def __init__(self, path=None):
        self.path = path or os.environ.get("STREAM_DB", DEFAULT_DB)
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")  # producer가 쓰는 동안에도 웹앱이 읽을 수 있게
            con.execute("""CREATE TABLE IF NOT EXISTS metric_stream (
                id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, service TEXT,
                cpu_usage REAL, memory_usage REAL, is_anomaly INTEGER, anomaly_type TEXT)""")
            con.execute("""CREATE TABLE IF NOT EXISTS log_stream (
                id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, service TEXT, level TEXT, content TEXT)""")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def _insert(self, table, columns, rows):
        if not rows:
            return
        sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
        with self._connect() as con:
            con.executemany(sql, [[row.get(c) for c in columns] for row in rows])

    def insert_metrics(self, rows):
        self._insert("metric_stream", METRIC_COLUMNS, rows)

    def insert_logs(self, rows):
        self._insert("log_stream", LOG_COLUMNS, rows)

    def fetch_metrics(self, limit=6000):
        with self._connect() as con:
            df = pd.read_sql_query("SELECT * FROM metric_stream ORDER BY id DESC LIMIT ?", con, params=(int(limit),))
        return df.iloc[::-1].reset_index(drop=True)

    def fetch_logs(self, start, end, limit=2000):
        with self._connect() as con:
            df = pd.read_sql_query("SELECT * FROM log_stream WHERE time >= ? AND time <= ? ORDER BY time LIMIT ?",
                                   con, params=(pd.Timestamp(start).isoformat(), pd.Timestamp(end).isoformat(), int(limit)))
        return df

    def count(self):
        with self._connect() as con:
            metrics = con.execute("SELECT COUNT(*) FROM metric_stream").fetchone()[0]
            logs = con.execute("SELECT COUNT(*) FROM log_stream").fetchone()[0]
        return metrics, logs

    def reset(self):
        with self._connect() as con:
            con.execute("DELETE FROM metric_stream")
            con.execute("DELETE FROM log_stream")


class SupabaseStore:
    name = "Supabase"
    PAGE = 1000  # Supabase REST API는 한 번에 최대 1000행

    def __init__(self, url, key):
        self.base = url.rstrip("/") + "/rest/v1"
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _request(self, method, table, params=None, json=None, extra_headers=None):
        headers = {**self.headers, **(extra_headers or {})}
        response = requests.request(method, f"{self.base}/{table}", params=params, json=json, headers=headers, timeout=30)
        if not response.ok:
            raise RuntimeError(f"Supabase {method} {table} 실패 ({response.status_code}): {response.text[:300]}")
        return response

    def _insert(self, table, columns, rows):
        for i in range(0, len(rows), 500):
            batch = [{c: row.get(c) for c in columns} for row in rows[i:i + 500]]
            self._request("POST", table, json=batch, extra_headers={"Prefer": "return=minimal"})

    def insert_metrics(self, rows):
        self._insert("metric_stream", METRIC_COLUMNS, rows)

    def insert_logs(self, rows):
        self._insert("log_stream", LOG_COLUMNS, rows)

    def _select(self, table, params, limit):
        rows = []
        while len(rows) < limit:
            page = self._request("GET", table, params={**params, "select": "*", "offset": len(rows),
                                                       "limit": min(self.PAGE, limit - len(rows))}).json()
            rows.extend(page)
            if len(page) < self.PAGE:
                break
        return rows

    def fetch_metrics(self, limit=6000):
        rows = self._select("metric_stream", {"order": "id.desc"}, limit)
        df = pd.DataFrame(rows, columns=["id"] + METRIC_COLUMNS)
        return df.iloc[::-1].reset_index(drop=True)

    def fetch_logs(self, start, end, limit=2000):
        params = {"and": f"(time.gte.{pd.Timestamp(start).isoformat()},time.lte.{pd.Timestamp(end).isoformat()})", "order": "time.asc"}
        return pd.DataFrame(self._select("log_stream", params, limit), columns=["id"] + LOG_COLUMNS)

    def _count(self, table):
        response = self._request("GET", table, params={"select": "id", "limit": 1}, extra_headers={"Prefer": "count=exact"})
        return int(response.headers.get("Content-Range", "*/0").split("/")[-1] or 0)

    def count(self):
        return self._count("metric_stream"), self._count("log_stream")

    def reset(self):
        self._request("DELETE", "metric_stream", params={"id": "gt.0"})
        self._request("DELETE", "log_stream", params={"id": "gt.0"})


def get_store(settings=None):
    """settings(예: st.secrets)나 환경변수에 SUPABASE_URL과 키가 있으면 Supabase, 없으면 SQLite."""
    def read(name):
        if settings is not None:
            try:
                if name in settings:
                    return settings[name]
            except Exception:
                pass
        return os.environ.get(name)

    url = read("SUPABASE_URL")
    key = read("SUPABASE_SERVICE_KEY") or read("SUPABASE_KEY")
    if url and key:
        return SupabaseStore(url, key)
    return SQLiteStore()
