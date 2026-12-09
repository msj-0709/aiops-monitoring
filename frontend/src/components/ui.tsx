// 여러 화면이 같이 쓰는 작은 부품들
import type { ReactNode } from "react";
import { pct } from "../lib/format";

const ICONS: Record<string, ReactNode> = {
  alarm: <path d="M5.5 5.5l5 5M10.5 5.5l-5 5" />,
  ok: <path d="M5 8.2l2 2 4-4.2" />,
  na: <path d="M5 8h6" />,
};

/** 상태 표시: 아이콘과 글자를 함께 보여줌 */
export function Status({ kind, children }: { kind: "alarm" | "ok" | "na"; children: ReactNode }) {
  return (
    <span className={`st ${kind}`}>
      <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <circle cx="8" cy="8" r="6.5" />
        {ICONS[kind]}
      </svg>
      {children}
    </span>
  );
}

export function ServiceState({ state }: { state: "alarm" | "ok" | "muted" | "learning" | undefined }) {
  if (state === "muted") return <Status kind="na">알림 끔</Status>;
  if (state === "learning") return <Status kind="na">기준 학습 중</Status>;
  if (state === "alarm") return <Status kind="alarm">경보 상태</Status>;
  if (state === "ok") return <Status kind="ok">정상</Status>;
  return <Status kind="na">데이터 없음</Status>;
}

const INCIDENT_KIND = { 열림: "alarm", 확인함: "na", 해결됨: "ok" } as const;
export function IncidentState({ status }: { status: keyof typeof INCIDENT_KIND }) {
  return <Status kind={INCIDENT_KIND[status] ?? "na"}>{status}</Status>;
}

export function Panel({ title, description, action, children }: { title: ReactNode; description?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel">
      <div className="ph">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {action}
      </div>
      <div className="pb">{children}</div>
    </section>
  );
}

export function KeyValues({ items }: { items: { label: string; value: ReactNode; tone?: "alarm" | "text" }[] }) {
  return (
    <div className="kv">
      {items.map((item) => (
        <div key={item.label}>
          <div className="k">{item.label}</div>
          <div className={`v ${item.tone ?? ""}`}>{item.value}</div>
        </div>
      ))}
    </div>
  );
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header>
      <h1 className="page-title">{title}</h1>
      {children && <p className="page-sub">{children}</p>}
    </header>
  );
}

export function Flash({ kind = "info", children }: { kind?: "info" | "warn" | "error" | "ok"; children: ReactNode }) {
  return (
    <div className={`flash ${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function Loading({ text = "불러오는 중입니다" }: { text?: string }) {
  return (
    <div className="note">
      <span className="spin" />
      {text}
    </div>
  );
}

/** 불러오기 결과의 공통 처리: 처음 불러오는 중, 실패, 그다음에 내용 */
export function Loader<T>({ state, children }: { state: { data: T | null; error: string | null }; children: (data: T) => ReactNode }) {
  if (state.data === null) return state.error ? <Flash kind="error">{state.error}</Flash> : <Loading />;
  return (
    <>
      {state.error && <Flash kind="error">최신 값을 받지 못했습니다. 마지막으로 받은 값을 보여줍니다. ({state.error})</Flash>}
      {children(state.data)}
    </>
  );
}

export function Tabs<K extends string>({ tabs, value, onChange }: { tabs: [K, string][]; value: K; onChange: (key: K) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([key, label]) => (
        <button key={key} role="tab" aria-selected={key === value} className={key === value ? "on" : ""} onClick={() => onChange(key)}>
          {label}
        </button>
      ))}
    </div>
  );
}

export function Segmented<V extends string | number>({ options, value, onChange, label }: { options: [V, string][]; value: V; onChange: (value: V) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={String(key)} className={key === value ? "on" : ""} aria-pressed={key === value} onClick={() => onChange(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, hint, grow, children }: { label: string; hint?: string; grow?: boolean; children: ReactNode }) {
  return (
    <label className={`field ${grow ? "grow" : ""}`}>
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function Check({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (checked: boolean) => void; disabled?: boolean }) {
  return (
    <label className="check">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

/** 현재 값 + 막대(세로선이 상한) */
export function Usage({ value, upper, over, children }: { value: number | null; upper: number | null; over: boolean; children?: ReactNode }) {
  if (value === null) return <>–</>;
  const clamp = (v: number | null) => Math.max(0, Math.min(v ?? 0, 1)) * 100;
  return (
    <div className="use">
      <div className={`n ${over ? "over" : ""}`}>{pct(value)}</div>
      <div className={`gauge ${over ? "over" : ""}`} title={upper === null ? "평소 범위를 학습하는 중" : `상한 ${pct(upper)}`}>
        <div className="bar" style={{ width: `${clamp(value)}%` }} />
        {upper !== null && <div className="lim" style={{ left: `${clamp(upper)}%` }} />}
      </div>
      {children}
    </div>
  );
}

export function Legend() {
  return (
    <div className="legend">
      <span><i style={{ width: 18, borderTop: "2px dashed var(--orange)" }} />평소 범위 상한</span>
      <span><i style={{ width: 9, height: 9, borderRadius: "50%", background: "var(--red)" }} />탐지된 이상</span>
      <span><i style={{ width: 16, height: 10, background: "var(--band)" }} />데이터에 기록된 실제 장애 구간</span>
    </div>
  );
}
