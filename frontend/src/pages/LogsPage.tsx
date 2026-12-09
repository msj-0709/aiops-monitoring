// 로그: 구간, 수준, 서비스, 검색어로 찾기
import { useState } from "react";
import { Check, Field, Flash, Loader, PageTitle, Panel } from "../components/ui";
import { api } from "../lib/api";
import { fmt, num } from "../lib/format";
import { useAction, useDebounced, useLoad } from "../lib/hooks";

const LEVELS = ["ERROR", "WARNING", "INFO"];

export function LogsPage() {
  const [minutes, setMinutes] = useState(180);
  const [levels, setLevels] = useState<string[]>(LEVELS);
  const [service, setService] = useState("");
  const [keyword, setKeyword] = useState("");
  const query = useDebounced({ minutes, levels: levels.join(","), services: service, q: keyword }, 300);
  const state = useLoad(() => api.logs(query), [JSON.stringify(query)]);
  const save = useAction(() => api.logsExport(query));
  const toggle = (level: string, on: boolean) => setLevels(on ? [...levels, level] : levels.filter((l) => l !== level));

  return (
    <>
      <PageTitle title="로그">들어온 로그를 구간, 수준, 서비스, 검색어로 찾습니다.</PageTitle>
      <div className="stack">
        <div className="row">
          <Field label="구간">
            <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
              {[30, 60, 180, 360, 720].map((m) => <option key={m} value={m}>최근 {m}분</option>)}
            </select>
          </Field>
          <Field label="서비스">
            <select value={service} onChange={(e) => setService(e.target.value)}>
              <option value="">전체</option>
              {(state.data?.services ?? []).map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="검색어" grow>
            <input type="text" value={keyword} placeholder="예: memory, failed" onChange={(e) => setKeyword(e.target.value)} />
          </Field>
          <div className="field">
            <span>수준</span>
            <div className="row" style={{ gap: 14, padding: "6px 0" }}>
              {LEVELS.map((level) => <Check key={level} label={level} checked={levels.includes(level)} onChange={(on) => toggle(level, on)} />)}
            </div>
          </div>
        </div>
        <Loader state={state}>
          {(data) => {
            if (!data.has_data) return <Flash>아직 들어온 데이터가 없어 찾을 로그가 없습니다.</Flash>;
            const counts = data.counts ?? {};
            return (
              <Panel title={`로그 (${num(data.total)})`}
                     description={`ERROR ${counts.ERROR ?? 0}건, WARNING ${counts.WARNING ?? 0}건, INFO ${counts.INFO ?? 0}건. 최신 순으로 200건까지 보여줍니다.`}
                     action={<button className="btn" disabled={!data.total || save.busy} onClick={() => save.run(null)}>CSV로 저장</button>}>
                {save.error && <Flash kind="error">{save.error}</Flash>}
                {data.rows!.length ? (
                  <div className="scroll-x">
                    <table className="t">
                      <thead><tr><th>시각</th><th>서비스</th><th>수준</th><th>내용</th></tr></thead>
                      <tbody>
                        {data.rows!.map((log, i) => (
                          <tr key={i}>
                            <td className="mut">{fmt(log.time, "MM-DD HH:mm:ss")}</td><td>{log.service}</td><td>{log.level}</td><td className="wrap">{log.content}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : <div className="empty">조건에 맞는 로그가 없습니다.</div>}
              </Panel>
            );
          }}
        </Loader>
      </div>
    </>
  );
}
