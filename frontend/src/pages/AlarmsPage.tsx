// 경보: 목록에서 하나를 고르면 그래프, 처리, 원인 분석, 로그를 한 화면에서
import { useEffect, useState } from "react";
import { MetricChart } from "../components/charts";
import { ReportView } from "../components/ReportView";
import { Field, Flash, IncidentState, Legend, Loader, Loading, PageTitle, Panel, Status, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { go, href, useAction, useLoad } from "../lib/hooks";
import type { AlarmDetail, IncidentStatus, Meta, SavedReport } from "../lib/types";

// 서버에 키가 없을 때 직접 넣은 OpenAI 키. 이 탭이 열려 있는 동안만 기억하고 어디에도 저장하지 않습니다.
let typedKey = "";

function Handling({ alarm, meta, onSaved }: { alarm: AlarmDetail; meta: Meta; onSaved: () => void }) {
  const [form, setForm] = useState({ status: alarm.status, assignee: alarm.assignee, note: alarm.note });
  useEffect(() => setForm({ status: alarm.status, assignee: alarm.assignee, note: alarm.note }), [alarm.id, alarm.status, alarm.assignee, alarm.note]);
  const save = useAction(async (next: typeof form) => {
    await api.updateAlarm(alarm.id, next);
    onSaved();
  });
  const quick = (status: IncidentStatus) => save.run(`${status}으로 표시했습니다.`, { status, assignee: alarm.assignee, note: alarm.note });
  return (
    <div className="stack">
      <div className="row">
        <button className="btn" disabled={save.busy || alarm.status !== "열림"} onClick={() => quick("확인함")}>확인함으로 표시</button>
        <button className="btn" disabled={save.busy || alarm.status === "해결됨"} onClick={() => quick("해결됨")}>해결됨으로 표시</button>
      </div>
      <div className="row">
        <Field label="처리 상태">
          <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as IncidentStatus })}>
            {meta.incident_states.map((s) => <option key={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="담당자" grow>
          <input type="text" value={form.assignee} onChange={(e) => setForm({ ...form, assignee: e.target.value })} />
        </Field>
      </div>
      <Field label="메모">
        <textarea value={form.note} placeholder="확인한 내용이나 조치한 내용을 적어 두세요" onChange={(e) => setForm({ ...form, note: e.target.value })} />
      </Field>
      <div className="row">
        <button className="btn primary" disabled={save.busy} onClick={() => save.run("저장했습니다.", form)}>저장</button>
      </div>
      {save.done && <Flash kind="ok">{save.done}</Flash>}
      {save.error && <Flash kind="error">저장하지 못했습니다: {save.error}</Flash>}
    </div>
  );
}

function Cause({ alarm, onSaved }: { alarm: AlarmDetail; onSaved: () => void }) {
  const [fresh, setFresh] = useState<SavedReport | null>(null);
  const [key, setKey] = useState(typedKey);
  useEffect(() => setFresh(null), [alarm.id]);
  const analyze = useAction(async () => {
    typedKey = key;
    setFresh(await api.analyze(alarm.id, alarm.ai.ready ? undefined : key));
    onSaved();
  });
  const report = fresh ?? alarm.report;
  const canRun = alarm.ai.ready || key.trim().length > 0;
  return (
    <div className="stack">
      <div className="row">
        {!alarm.ai.ready && (
          <Field label="OpenAI API 키" hint="서버에 키가 설정되어 있지 않습니다. 여기 넣은 키는 이번 분석에만 쓰고 저장하지 않습니다." grow>
            <input type="password" value={key} autoComplete="off" onChange={(e) => setKey(e.target.value)} />
          </Field>
        )}
        <button className="btn primary" disabled={analyze.busy || !canRun} onClick={() => analyze.run(null)}>
          {report ? "다시 분석하기" : "AI로 원인 분석하기"}
        </button>
      </div>
      {analyze.busy && <Loading text={`수치와 로그 ${alarm.logs.length}건을 분석하는 중입니다 (모델 ${alarm.ai.model})`} />}
      {analyze.error && <Flash kind="error">{analyze.error}</Flash>}
      {report ? (
        <>
          {!fresh && alarm.reports_total > 1 && <div className="note">이 경보로 만든 레포트가 {alarm.reports_total}건 있습니다. 가장 최근 것을 보여줍니다.</div>}
          <ReportView saved={report} />
        </>
      ) : !analyze.busy && (
        <div className="note">
          버튼을 누르면 이 경보의 수치와 같은 시간대의 로그 {alarm.logs.length}건만 근거로 원인 후보, 판단 근거, 확신도, 권장 조치를 작성하고,
          인용한 로그가 실제로 있는지 검증합니다. 만든 레포트는 리포트 메뉴에 저장됩니다.
        </div>
      )}
    </div>
  );
}

function InputLogs({ alarm }: { alarm: AlarmDetail }) {
  return (
    <div className="stack">
      <Panel title={`입력 로그 (${alarm.logs.length})`} description={alarm.log_note}>
        {alarm.logs.length ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>ID</th><th>시각</th><th>서비스</th><th>수준</th><th>내용</th></tr></thead>
              <tbody>
                {alarm.logs.map((log) => (
                  <tr key={log.log_id}>
                    <td><b>{log.log_id}</b></td>
                    <td className="mut">{fmt(log.time, "HH:mm:ss")}</td>
                    <td>{log.service}</td>
                    <td>{log.level}</td>
                    <td className="wrap">{log.content}{(log.count ?? 1) > 1 && <span className="mut"> (같은 유형 {log.count}건)</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">이 시간대에 수집된 로그가 없습니다.</div>}
      </Panel>
      <details>
        <summary>AI에 보내는 프롬프트 전체 보기</summary>
        {alarm.prompt.map((message, i) => (
          <div key={i}>
            <div className="note">{message.role}</div>
            <pre className="code">{message.content}</pre>
          </div>
        ))}
      </details>
    </div>
  );
}

type TabKey = "handle" | "cause" | "logs";

function Detail({ id, meta, onChanged }: { id: string; meta: Meta; onChanged: () => void }) {
  const state = useLoad(() => api.alarm(id), [id]);
  const [tab, setTab] = useState<TabKey>("handle");
  const changed = () => {
    state.reload();
    onChanged();
  };
  return (
    <Loader state={state}>
      {(alarm) => alarm.id !== id ? <Loading /> : (
        <div className="stack">
          <Panel title={`${alarm.problem_id}  ${alarm.title}`} description={`${alarm.status}, 심각도 ${alarm.severity}, 담당자 ${alarm.assignee || "없음"}`}>
            <div className="facts">
              <div className="fr"><div className="k">서비스</div><div><a href={href("services", alarm.service)}>{alarm.service}</a></div></div>
              <div className="fr"><div className="k">탐지</div><div>{fmt(alarm.start)}</div></div>
              <div className="fr"><div className="k">정상 복귀</div><div>{alarm.ongoing ? "아직 기준을 넘고 있습니다" : fmt(alarm.recovered, "HH:mm")}</div></div>
              <div className="fr"><div className="k">지속</div><div>{alarm.minutes}분</div></div>
              {alarm.facts.map((fact) => (
                <div className="fr" key={fact.label}>
                  <div className="k">{fact.label}</div>
                  <div>{fact.text} {fact.over ? <Status kind="alarm">기준 초과</Status> : <Status kind="ok">기준 이내</Status>}</div>
                </div>
              ))}
              <div className="fr"><div className="k">장애 기록</div><div>{alarm.actual_type ?? <span className="mut" style={{ color: "var(--muted)" }}>이 구간에는 기록된 장애가 없습니다</span>}</div></div>
            </div>
          </Panel>
          <Panel title="경보 앞뒤 1시간">
            {alarm.metrics.map((m) => (
              <div key={m}>
                <div className="note">{meta.metric_labels[m] ?? m}</div>
                <MetricChart series={alarm.series} metric={m} label={meta.metric_labels[m] ?? m} aggMinutes={alarm.agg_minutes} height={180} />
              </div>
            ))}
            <Legend />
          </Panel>
          <section className="panel">
            <div className="pb" style={{ paddingTop: 6 }}>
              <Tabs<TabKey> tabs={[["handle", "처리"], ["cause", "원인 분석"], ["logs", `관련 로그 (${alarm.logs.length})`]]} value={tab} onChange={setTab} />
              {tab === "handle" && <Handling alarm={alarm} meta={meta} onSaved={changed} />}
              {tab === "cause" && <Cause alarm={alarm} onSaved={changed} />}
              {tab === "logs" && <InputLogs alarm={alarm} />}
            </div>
          </section>
        </div>
      )}
    </Loader>
  );
}

export function AlarmsPage({ meta, selected }: { meta: Meta; selected?: string }) {
  const [filter, setFilter] = useState("");
  const list = useLoad(() => api.alarms(), [], 10000);
  return (
    <>
      <PageTitle title="경보">목록에서 경보를 고르면 오른쪽에서 그래프 확인, 처리, 원인 분석을 한 번에 할 수 있습니다.</PageTitle>
      <Loader state={list}>
        {(data) => {
          if (!data.total) return <Flash>처리할 경보가 아직 없습니다. 데이터가 들어와 이상이 탐지되면 여기에 쌓입니다.</Flash>;
          const items = data.items.filter((a) => !filter || a.status === filter);
          const current = items.find((a) => a.id === selected) ?? items[0];
          return (
            <div className="cols c25">
              <div>
                <Field label="상태">
                  <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                    <option value="">전체 ({data.total})</option>
                    {meta.incident_states.map((s) => <option key={s} value={s}>{s} ({data.counts[s]})</option>)}
                  </select>
                </Field>
                <div className="alarm-list">
                  {items.map((alarm) => (
                    <button key={alarm.id} className={`alarm-item ${current && alarm.id === current.id ? "on" : ""}`}
                            aria-current={current && alarm.id === current.id} onClick={() => go("alarms", alarm.id)}>
                      <div className="l1"><span>{alarm.service}</span><span>{fmt(alarm.start, "HH:mm")}</span></div>
                      <div className="l2"><span>{alarm.problem_id} · {alarm.metric_label} · {alarm.severity}</span><IncidentState status={alarm.status} /></div>
                    </button>
                  ))}
                  {!items.length && <div className="empty">이 상태의 경보가 없습니다.</div>}
                </div>
              </div>
              <div>{current && <Detail id={current.id} meta={meta} onChanged={list.reload} />}</div>
            </div>
          );
        }}
      </Loader>
    </>
  );
}
