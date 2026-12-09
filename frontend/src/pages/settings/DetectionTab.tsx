// 설정 > 탐지 기준: 값을 바꾸면 성능이 바로 다시 계산되고, 저장해야 적용됩니다
import { useEffect, useState } from "react";
import { ChartLegend, COLORS, LineChart, MetricChart } from "../../components/charts";
import { Check, Field, Flash, KeyValues, Legend, Loader, Panel, Segmented } from "../../components/ui";
import { api } from "../../lib/api";
import { fmt, num } from "../../lib/format";
import { useAction, useDebounced, useLoad } from "../../lib/hooks";
import type { Detection, Evaluation, Meta, SettingsData } from "../../lib/types";

const ALL_METRICS = ["cpu_usage", "memory_usage"];
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function DayChart({ detection, evaluation, meta }: { detection: Detection; evaluation: Evaluation; meta: Meta }) {
  const [service, setService] = useState(evaluation.services[0]);
  const days = evaluation.days[service] ?? [];
  const [day, setDay] = useState(days[0]);
  const shownDay = days.includes(day) ? day : days[0];
  const state = useLoad(() => api.evaluationDay(detection, service, shownDay), [JSON.stringify(detection), service, shownDay]);
  return (
    <div className="stack">
      <div className="row">
        <Field label="서비스">
          <select value={service} onChange={(e) => setService(e.target.value)}>{evaluation.services.map((s) => <option key={s}>{s}</option>)}</select>
        </Field>
        <Field label="실제 장애가 있었던 날">
          <select value={shownDay} onChange={(e) => setDay(e.target.value)}>{days.map((d) => <option key={d}>{d}</option>)}</select>
        </Field>
      </div>
      <Loader state={state}>
        {(data) => (
          <Panel title={`${data.service}, ${data.day}`}>
            {data.metrics.map((m) => (
              <div key={m}>
                <div className="note">{meta.metric_labels[m] ?? m}</div>
                <MetricChart series={data.series} metric={m} label={meta.metric_labels[m] ?? m} aggMinutes={data.minutes} height={180} />
              </div>
            ))}
            <Legend />
          </Panel>
        )}
      </Loader>
    </div>
  );
}

export function DetectionTab({ data, meta, onSaved }: { data: SettingsData; meta: Meta; onSaved: () => void }) {
  const saved = data.config.detection;
  const [form, setForm] = useState<Detection>(saved);
  const [display, setDisplay] = useState(data.config.display);
  useEffect(() => setForm(saved), [JSON.stringify(saved)]);
  const settled = useDebounced(form, 350);
  const evaluation = useLoad(() => api.evaluate(settled), [JSON.stringify(settled)]);
  const save = useAction(async () => {
    await api.saveSettings("detection", form);
    onSaved();
  });
  const saveDisplay = useAction(async () => {
    await api.saveSettings("display", display);
    onSaved();
  });
  const changed = !same(form, saved);
  const toggleMetric = (metric: string, on: boolean) => {
    const next = ALL_METRICS.filter((m) => (m === metric ? on : form.metrics.includes(m)));
    setForm({ ...form, metrics: next.length ? next : form.metrics });
  };

  return (
    <div className="stack">
      <div className="note">평소 범위를 어떻게 정할지 고릅니다. 값을 바꾸면 아래 성능이 바로 다시 계산되고, '저장'을 눌러야 대시보드와 경보에 적용됩니다.</div>
      <div className="row">
        <Field label="평소 범위를 정하는 방식">
          <Segmented label="평소 범위를 정하는 방식" options={Object.entries(meta.method_names) as [string, string][]} value={form.method} onChange={(method) => setForm({ ...form, method })} />
        </Field>
        <Field label={`계수 K: ${form.k}`} hint="위쪽 기준 = 중심값 + K × 퍼진 정도. 클수록 오탐은 줄고 미탐은 늘어납니다" grow>
          <input type="range" min={1.5} max={5} step={0.5} value={form.k} onChange={(e) => setForm({ ...form, k: Number(e.target.value) })} />
        </Field>
        <Field label="집계 단위">
          <select value={form.minutes} onChange={(e) => setForm({ ...form, minutes: Number(e.target.value) })}>
            {[1, 5, 10].map((m) => <option key={m} value={m}>{m}분</option>)}
          </select>
        </Field>
      </div>
      <div className="row">
        <div className="field">
          <span>사용할 지표</span>
          <div className="row" style={{ gap: 14, padding: "6px 0" }}>
            {ALL_METRICS.map((m) => <Check key={m} label={meta.metric_labels[m]} checked={form.metrics.includes(m)} onChange={(on) => toggleMetric(m, on)} />)}
          </div>
        </div>
        <Field label={`경보로 볼 최소 연속 시점 수: ${form.min_points}`} hint="기준을 한 번만 살짝 넘은 경우를 경보에서 뺍니다">
          <input type="range" min={1} max={5} step={1} value={form.min_points} onChange={(e) => setForm({ ...form, min_points: Number(e.target.value) })} />
        </Field>
        <button className="btn primary" disabled={!changed || save.busy} onClick={() => save.run("탐지 기준을 저장했습니다.")}>저장</button>
        {changed && <button className="btn" onClick={() => setForm(saved)}>되돌리기</button>}
      </div>
      {changed && <div className="note">바꾼 내용이 아직 저장되지 않았습니다. 아래 성능은 바꾼 값으로 계산한 것입니다.</div>}
      {save.done && !changed && <Flash kind="ok">{save.done}</Flash>}
      {save.error && <Flash kind="error">저장하지 못했습니다: {save.error}</Flash>}

      <Loader state={evaluation}>
        {(result) => {
          const names = [...new Set(result.comparison.map((r) => r.method))];
          const ks = [...new Set(result.comparison.map((r) => r.k))].sort((a, b) => a - b);
          const colors = [COLORS.blue, COLORS.orange];
          return (
            <>
              <Panel title="현재 기준의 성능" description={`앞 70%(${fmt(result.cut_time)}까지)로 기준을 정하고, 그 뒤 30%(${num(result.test_points)}개 시점)로 평가했습니다.`}>
                <KeyValues items={[
                  { label: "Precision", value: result.score.precision.toFixed(3) }, { label: "Recall", value: result.score.recall.toFixed(3) },
                  { label: "F1", value: result.score.f1.toFixed(3) }, { label: "오탐 수", value: num(result.score.fp) },
                ]} />
              </Panel>
              <details>
                <summary>자세한 평가 보기: 혼동 행렬, 방식과 K값 비교, 날짜별 그래프</summary>
                <div className="stack" style={{ marginTop: 10 }}>
                  <div className="cols c25">
                    <Panel title="혼동 행렬">
                      <table className="t">
                        <thead><tr><th></th><th className="num">이상으로 판단</th><th className="num">정상으로 판단</th></tr></thead>
                        <tbody>
                          <tr><td>실제 장애</td><td className="num">{num(result.score.tp)}</td><td className="num">{num(result.score.fn)}</td></tr>
                          <tr><td>실제 정상</td><td className="num">{num(result.score.fp)}</td><td className="num">{num(result.score.tn)}</td></tr>
                        </tbody>
                      </table>
                    </Panel>
                    <Panel title="방식과 K값 비교"
                           description={`F1이 가장 높은 기준은 ${result.best.method}, K=${result.best.k}입니다 (F1 ${result.best.f1.toFixed(3)}, 오탐 ${num(result.best.fp)}건).`}>
                      <div className="scroll-x">
                        <table className="t">
                          <thead>
                            <tr><th rowSpan={2}>K</th>{names.map((n) => <th key={n} className="grp" colSpan={4}>{n}</th>)}</tr>
                            <tr>{names.map((n) => [<th key={n + "p"} className="num sep">Precision</th>, <th key={n + "r"} className="num">Recall</th>, <th key={n + "f"} className="num">F1</th>, <th key={n + "x"} className="num">오탐 수</th>])}</tr>
                          </thead>
                          <tbody>
                            {ks.map((k) => (
                              <tr key={k} className={k === form.k ? "pick" : ""}>
                                <td>{k}</td>
                                {names.map((n) => {
                                  const row = result.comparison.find((r) => r.method === n && r.k === k)!;
                                  return [<td key={n + "p"} className="num sep">{row.precision.toFixed(3)}</td>, <td key={n + "r"} className="num">{row.recall.toFixed(3)}</td>,
                                          <td key={n + "f"} className="num">{row.f1.toFixed(3)}</td>, <td key={n + "x"} className="num">{num(row.fp)}</td>];
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Panel>
                  </div>
                  <Panel title="K값에 따른 F1" action={<ChartLegend items={names.map((name, i) => ({ name, color: colors[i % 2] }))} />}>
                    <LineChart label="K값에 따른 F1" xLabel="계수 K"
                               lines={names.map((name, i) => ({ name, color: colors[i % 2], points: result.comparison.filter((r) => r.method === name).map((r) => [r.k, r.f1] as [number, number]) }))} />
                  </Panel>
                  <DayChart detection={settled} evaluation={result} meta={meta} />
                </div>
              </details>
            </>
          );
        }}
      </Loader>

      <details>
        <summary>화면 새로고침과 그래프 구간</summary>
        <div className="row" style={{ marginTop: 8 }}>
          <Field label={`새로고침 주기: ${display.refresh}초`} grow>
            <input type="range" min={1} max={10} value={display.refresh} onChange={(e) => setDisplay({ ...display, refresh: Number(e.target.value) })} />
          </Field>
          <Field label={`대시보드 그래프에 보여줄 최근 구간: ${display.window}분`} grow>
            <input type="range" min={30} max={600} step={30} value={display.window} onChange={(e) => setDisplay({ ...display, window: Number(e.target.value) })} />
          </Field>
          <button className="btn" disabled={same(display, data.config.display) || saveDisplay.busy} onClick={() => saveDisplay.run(null)}>저장</button>
        </div>
        {saveDisplay.error && <Flash kind="error">저장하지 못했습니다: {saveDisplay.error}</Flash>}
      </details>
    </div>
  );
}
