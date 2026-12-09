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

-- 경보 처리 상태, 레포트 이력, 서비스별 기준, 알림 기록 (kind로 구분)
create table if not exists app_state (
  kind text not null,
  key text not null,
  value jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (kind, key)
);

alter table metric_stream enable row level security;
alter table log_stream enable row level security;
alter table app_state enable row level security;

-- 웹앱(anon 키)은 스트림을 읽기만 합니다. producer는 service_role 키를 써서 이 규칙과 관계없이 쓸 수 있습니다.
create policy "anon can read metric_stream" on metric_stream for select to anon using (true);
create policy "anon can read log_stream" on log_stream for select to anon using (true);

-- 웹앱이 경보 처리 내용, 레포트, 설정을 저장할 수 있도록 app_state는 읽기와 쓰기를 허용합니다.
-- 시연용 설정입니다: anon 키를 아는 사람은 누구나 이 표를 고칠 수 있습니다.
create policy "anon can read app_state" on app_state for select to anon using (true);
create policy "anon can insert app_state" on app_state for insert to anon with check (true);
create policy "anon can update app_state" on app_state for update to anon using (true) with check (true);
