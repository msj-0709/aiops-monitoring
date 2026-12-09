// 화면 전체 틀: 왼쪽 메뉴와, 주소(#/...)에 따라 바뀌는 본문
import { useCallback, useState } from "react";
import type { ReactNode } from "react";
import { Loader } from "./components/ui";
import { api } from "./lib/api";
import { href, useLoad, useRoute } from "./lib/hooks";
import { AlarmsPage } from "./pages/AlarmsPage";
import { Dashboard } from "./pages/Dashboard";
import { LogsPage } from "./pages/LogsPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ServicePage } from "./pages/ServicePage";
import { SettingsPage } from "./pages/SettingsPage";

const icon = (d: string) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
);
const MENU: [string, string, ReactNode][] = [
  ["", "대시보드", icon("M3 3h8v10H3zM13 3h8v6h-8zM13 11h8v10h-8zM3 15h8v6H3z")],
  ["services", "서비스", icon("M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01")],
  ["alarms", "경보", icon("M6 8a6 6 0 0112 0c0 7 3 9 3 9H3s3-2 3-9M10 21h4")],
  ["logs", "로그", icon("M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01")],
  ["reports", "리포트", icon("M4 20V10M10 20V4M16 20v-7M22 20H2")],
  ["settings", "설정", icon("M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4")],
];

export function App() {
  const route = useRoute();
  const page = route[0] ?? "";
  const meta = useLoad(api.meta, [], 60000); // 수집기로 새 서버가 들어오면 목록에 나타나도록 주기적으로 다시 읽음
  const alarms = useLoad(() => api.alarms(), [], 10000);
  const [toasts, setToasts] = useState<{ id: number; text: string }[]>([]);
  const toast = useCallback((text: string) => {
    const id = Date.now() + Math.random();
    setToasts((list) => [...list.slice(-3), { id, text }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 6000);
  }, []);
  const open = alarms.data?.counts["열림"] ?? 0;

  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">MicroSS 모니터링</div>
        <nav className="nav" aria-label="메뉴">
          {MENU.map(([key, label, glyph]) => (
            <a key={key} href={href(...(key ? [key] : []))} className={page === key ? "on" : ""} aria-current={page === key ? "page" : undefined}>
              {glyph}
              {label}
              {key === "alarms" && open > 0 && <span className="count" title="처리할 경보">{open}</span>}
            </a>
          ))}
        </nav>
      </aside>
      <main className="main">
        <div className="wrap">
          <Loader state={meta}>
            {(m) => (
              <>
                {page === "" && <Dashboard meta={m} onNewAlarm={toast} />}
                {page === "services" && <ServicePage meta={m} name={route[1]} range={route[2]} />}
                {page === "alarms" && <AlarmsPage meta={m} selected={route[1]} />}
                {page === "logs" && <LogsPage />}
                {page === "reports" && <ReportsPage tab={route[1]} selected={route[2]} />}
                {page === "settings" && <SettingsPage meta={m} tab={route[1]} onChanged={meta.reload} />}
                {!MENU.some(([key]) => key === page) && <p>없는 화면입니다. <a href={href()}>대시보드로 돌아가기</a></p>}
              </>
            )}
          </Loader>
        </div>
      </main>
      <div className="toasts" aria-live="polite">{toasts.map((t) => <div className="toast" key={t.id}>{t.text}</div>)}</div>
    </div>
  );
}
