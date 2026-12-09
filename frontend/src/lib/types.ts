// 서버(API)가 돌려주는 값의 형식

export type Metric = string;
export type StateKind = "alarm" | "ok" | "muted" | "learning";
/** 평소 범위를 학습하는 중인 서버의 진행 상황 (분) */
export interface Learning { have: number; need: number }
export type IncidentStatus = "열림" | "확인함" | "해결됨";

/** 그래프용 시계열: 컬럼 단위 배열. 지표마다 값, upper_지표, over_지표가 들어 있음 */
export interface Series {
  time: string[];
  label_runs: [string, string][];
  [column: string]: unknown;
}

export interface Meta {
  services: string[];
  metric_labels: Record<string, string>;
  short_labels: Record<string, string>;
  method_names: Record<string, string>;
  incident_states: IncidentStatus[];
  store: string;
  display: { refresh: number; window: number };
}

export interface MetricNow { value: number | null; upper: number | null; over: boolean; over_now: boolean }
export interface ServiceRow {
  name: string;
  state: StateKind;
  values: Record<Metric, MetricNow>;
  points: { time: string[]; [column: string]: unknown };
}
export interface Change { time: string; kind: "alarm" | "ok"; service: string; text: string }
export interface Overview {
  has_data: boolean; store: string; window: number; refresh: number; criteria: string; metrics: Metric[];
  latest?: string;
  summary?: { alarm: number; ok: number; learning: number; open: number };
  trend?: { time: string[]; count: number[] };
  changes?: Change[]; changes_total?: number;
  services?: ServiceRow[];
  alarm_ids?: { id: string; service: string; start: string }[];
}

export interface Gauge { metric: Metric; value: number | null; upper: number | null; center: number | null; over: boolean }
export interface LogRow { time: string; service?: string; level: string; content: string; log_id?: string; count?: number }
export interface ServiceDetail {
  has_data: boolean; service: string; metrics: Metric[]; minutes: number; criteria: string;
  latest?: string; state?: StateKind; gauges?: Gauge[]; series?: Series; learning?: Learning | null;
  alarms?: { id: string; start: string; minutes: number; metric: Metric; peak_value: number; status: IncidentStatus }[];
  alarms_total?: number; logs?: LogRow[];
}

export interface Alarm {
  id: string; problem_id: string; title: string; severity: string; service: string;
  start: string; end: string; recovered: string; points: number; minutes: number; ongoing: boolean;
  peak_metric: Metric; metric_label: string; peak_value: number; peak_upper: number; peak_z: number;
  actual_type: string | null; status: IncidentStatus; assignee: string; note: string;
}
export interface AlarmList { items: Alarm[]; counts: Record<IncidentStatus, number>; total: number }

export interface Evidence { type: string; log_id?: string; quote?: string }
export interface Candidate { cause: string; category?: string; evidence?: Evidence[]; confidence?: string }
export interface ReportBody {
  summary?: string; insufficient_evidence?: boolean; cause_candidates?: Candidate[]; recommended_actions?: string[];
}
export interface ReportView {
  report: ReportBody; errors: string[];
  citations: { log_id: string; quote: string; matched: boolean; verdict: string }[];
  comparison: { matched: boolean; actual: string; predicted: string } | null;
  consistency: { consistent: boolean; categories: string[] } | null;
}
export interface SavedReport {
  key: string; created: string; event: string; service: string; start: string; model: string;
  category: string; insufficient: boolean; cause: string; has_docx: boolean;
  markdown?: string; view?: ReportView;
}
export interface AlarmDetail extends Alarm {
  facts: { label: string; text: string; over: boolean }[];
  metrics: Metric[]; agg_minutes: number; series: Series; logs: LogRow[]; log_note: string;
  prompt: { role: string; content: string }[];
  report: SavedReport | null; reports_total: number;
  ai: { ready: boolean; model: string };
}

export interface Logs {
  has_data: boolean; total?: number; services?: string[]; counts?: Record<string, number>; rows?: LogRow[];
}

export interface PeriodReport {
  first_day: string; last_day: string; from: string; to: string; criteria: string; empty: boolean;
  summary?: { events: number; minutes: number; matched: number; matched_ratio: number; busiest: string; busiest_count: number };
  daily?: { day: string; recorded: number; unrecorded: number }[];
  services?: { service: string; events: number; minutes: number; mean_minutes: number; matched: number; peak: number }[];
}

export interface Detection { method: string; k: number; metrics: Metric[]; minutes: number; min_points: number }
export interface Mapping {
  time: string | null; service: string | null; cpu_usage: string | null; memory_usage: string | null;
  label: string | null; unit: string;
}
export interface AIConfig { model: string; exclude_injection: boolean; pad_minutes: number; repeats: number }
export interface Config {
  detection: Detection; display: { refresh: number; window: number }; ai: AIConfig; mapping: Mapping; notify: { enabled: boolean }; baseline: { learn_minutes: number };
}
export interface ServiceSetting { k: number | null; muted: boolean }
export interface SettingsData {
  config: Config; defaults: Config; service_settings: Record<string, ServiceSetting>; services: string[];
  store: { name: string; metric_rows: number | null; log_rows: number | null };
  ai: { key_configured: boolean; model_locked: boolean; model: string };
}

export interface Score { precision: number; recall: number; f1: number; fp: number; fn: number; tp: number; tn: number }
export interface KRow { method: string; k: number; precision: number; recall: number; f1: number; fp: number }
export interface Evaluation {
  score: Score; cut_time: string; test_points: number; comparison: KRow[]; best: KRow;
  services: string[]; days: Record<string, string[]>;
}
export interface DaySeries { service: string; day: string; metrics: Metric[]; minutes: number; series: Series }

export interface MappingSample {
  has_data: boolean; mapping: Mapping; defaults: Mapping; columns?: string[]; sample_size?: number; rows?: Record<string, string>[];
}
export interface MappingCheck {
  has_data: boolean; problems?: number; duplicated?: string[]; sample_size?: number; preview_error?: string | null;
  rows?: { role: string; title: string; column: string | null; example: string; kind: "ok" | "alarm" | "na"; text: string }[];
  preview?: { time: string; service: string; cpu_usage: string; memory_usage: string; label?: number }[];
}
export interface Notifications {
  channels: { name: string; configured: boolean }[]; enabled: boolean; sent_total: number;
  sent: { service: string; start: string; results: { channel: string; result: string; ok: boolean }[] }[];
}

export interface IngestStatus {
  enabled: boolean; learn_minutes: number;
  sources: { service: string; last_time: string | null; learning: Learning | null; learned_from: string | null; learned_to: string | null; points: number | null }[];
}

export interface TrialInspect {
  columns: string[]; numeric: string[]; rows: number;
  guess: { time: string; service: string | null; label: string | null; values: string[] };
}
export interface TrialRequest { csv: string; time: string; service: string | null; label: string | null; values: string[]; show_service?: string | null }
export interface TrialResult {
  summary: { rows: number; services: number; test_points: number; events: number; cut_time: string; dropped: number; criteria: string };
  score: Score | null; services: string[]; service: string | null; metrics: string[]; minutes: number; series: Series | null;
  events: { service: string; start: string; end: string; points: number; peak_metric: string; peak_value: number; peak_upper: number }[];
  events_total: number;
}
