-- Supabase 대시보드의 SQL Editor에 붙여 넣고 한 번 실행합니다.

create table if not exists metric_stream (
  id bigint generated always as identity primary key,
  time timestamp not null,
  service text not null,
  cpu_usage double precision,
  memory_usage double precision,
  is_anomaly integer,
  anomaly_type text
);

create table if not exists log_stream (
  id bigint generated always as identity primary key,
  time timestamp not null,
  service text,
  level text,
  content text
);

create index if not exists log_stream_time_idx on log_stream (time);

-- 웹앱(anon 키)은 읽기만 허용합니다. producer는 service_role 키를 써서 이 규칙과 관계없이 쓸 수 있습니다.
alter table metric_stream enable row level security;
alter table log_stream enable row level security;

create policy "anon can read metric_stream" on metric_stream for select to anon using (true);
create policy "anon can read log_stream" on log_stream for select to anon using (true);
