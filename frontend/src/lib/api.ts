// 서버 API 호출을 한곳에 모음. 화면 코드는 주소나 fetch를 직접 다루지 않습니다.
import type * as T from "./types";

declare const __API_BASE__: string; // 빌드할 때 정해짐 (기본값 "/api")
const BASE = __API_BASE__;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "서버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.");
  }
  if (!response.ok) {
    let detail = `요청을 처리하지 못했습니다 (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail)) detail = "입력값을 확인해 주세요: " + data.detail.map((d: { loc?: string[]; msg?: string }) => `${(d.loc || []).slice(-1)[0]} ${d.msg}`).join(", ");
    } catch {
      /* 본문이 JSON이 아니면 기본 문구를 씀 */
    }
    throw new ApiError(response.status, detail);
  }
  return response;
}

const get = async <R>(path: string): Promise<R> => (await send("GET", path)).json();
const post = async <R>(path: string, body: unknown = {}): Promise<R> => (await send("POST", path, body)).json();
const put = async <R>(path: string, body: unknown): Promise<R> => (await send("PUT", path, body)).json();
const id = encodeURIComponent;

function query(params: Record<string, string | number | undefined>): string {
  const pairs = Object.entries(params).filter(([, v]) => v !== undefined && v !== "");
  return pairs.length ? "?" + pairs.map(([k, v]) => `${k}=${id(String(v))}`).join("&") : "";
}

/** 파일로 내려받기. 파일 이름은 서버가 정해 준 것을 씁니다. */
export async function download(path: string, fallbackName: string, body?: unknown): Promise<void> {
  const response = await send(body === undefined ? "GET" : "POST", path, body);
  const header = response.headers.get("Content-Disposition") || "";
  const match = /filename\*=UTF-8''([^;]+)/i.exec(header);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = match ? decodeURIComponent(match[1]) : fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export interface LogQuery { minutes: number; levels: string; services: string; q: string }

export const api = {
  meta: () => get<T.Meta>("/meta"),
  overview: () => get<T.Overview>("/overview"),
  service: (name: string, minutes: number) => get<T.ServiceDetail>(`/services/${id(name)}${query({ minutes })}`),
  logs: (q: LogQuery) => get<T.Logs>("/logs" + query({ ...q })),
  logsExport: (q: LogQuery) => download("/logs/export" + query({ ...q }), "logs.csv"),

  alarms: (status = "") => get<T.AlarmList>("/alarms" + query({ status })),
  alarm: (alarmId: string) => get<T.AlarmDetail>(`/alarms/${id(alarmId)}`),
  updateAlarm: (alarmId: string, body: { status: string; assignee: string; note: string }) => put(`/alarms/${id(alarmId)}`, body),
  analyze: (alarmId: string, apiKey?: string) => post<T.SavedReport>(`/alarms/${id(alarmId)}/analysis`, { api_key: apiKey || null }),

  reports: () => get<{ total: number; items: T.SavedReport[] }>("/reports"),
  report: (key: string) => get<T.SavedReport>(`/reports/${id(key)}`),
  reportDocx: (key: string) => download(`/reports/${id(key)}/docx`, "원인분석보고서.docx"),
  period: (from?: string, to?: string) => get<T.PeriodReport>("/reports/period" + query({ date_from: from, date_to: to })),
  periodExport: (from?: string, to?: string) => download("/reports/period/export" + query({ date_from: from, date_to: to }), "anomaly_events.csv"),

  settings: () => get<T.SettingsData>("/settings"),
  saveSettings: <K extends keyof T.Config>(section: K, value: T.Config[K]) => put<T.Config[K]>(`/settings/${section}`, value),
  resetMapping: () => post<T.Mapping>("/settings/mapping/reset"),
  saveService: (name: string, value: T.ServiceSetting) => put<T.ServiceSetting>(`/settings/services/${id(name)}`, value),
  evaluate: (detection: T.Detection) => post<T.Evaluation>("/evaluation", detection),
  evaluationDay: (detection: T.Detection, service: string, day: string) => post<T.DaySeries>("/evaluation/day", { detection, service, day }),
  mappingSample: () => get<T.MappingSample>("/mapping/sample"),
  mappingCheck: (mapping: T.Mapping) => post<T.MappingCheck>("/mapping/check", mapping),
  notifications: () => get<T.Notifications>("/notifications"),
  notifyTest: () => post<{ results: { channel: string; result: string; ok: boolean }[] }>("/notifications/test"),
  ingestStatus: () => get<T.IngestStatus>("/ingest/status"),
  relearn: (service: string) => post(`/ingest/relearn/${id(service)}`),
  trialSample: () => download("/trial/sample", "sample_metrics.csv"),
  trialInspect: (csv: string) => post<T.TrialInspect>("/trial/inspect", { csv }),
  trialRun: (request: T.TrialRequest) => post<T.TrialResult>("/trial/run", request),
  trialExport: (request: T.TrialRequest) => download("/trial/export", "detection_result.csv", request),
};
