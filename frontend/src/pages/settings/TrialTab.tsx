// 설정 > 내 데이터로 시험: 올린 CSV에 같은 탐지 방식을 적용해 봄
import { useState } from "react";
import { MetricChart } from "../../components/charts";
import { Check, Field, Flash, KeyValues, Legend, Loading, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { errorText, fmt, num, sig } from "../../lib/format";
import { useAction, useLoad } from "../../lib/hooks";
import type { TrialInspect, TrialRequest } from "../../lib/types";

export function TrialTab() {
  const [csv, setCsv] = useState<string | null>(null);
  const [info, setInfo] = useState<TrialInspect | null>(null);
  const [choice, setChoice] = useState<Omit<TrialRequest, "csv"> | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const sample = useAction(api.trialSample);

  const onFile = async (file: File | undefined) => {
    setFileError(null);
    setInfo(null);
    setChoice(null);
    setCsv(null);
    if (!file) return;
    try {
      const text = await file.text();
      const inspected = await api.trialInspect(text);
      setCsv(text);
      setInfo(inspected);
      setChoice({ time: inspected.guess.time, service: inspected.guess.service, label: inspected.guess.label, values: inspected.guess.values, show_service: null });
    } catch (error) {
      setFileError(errorText(error));
    }
  };

  const request: TrialRequest | null = csv && choice && choice.values.length ? { csv, ...choice } : null;
  const result = useLoad(() => (request ? api.trialRun(request) : Promise.resolve(null)), [csv?.length, JSON.stringify(choice)]);
  const save = useAction(async () => {
    if (request) await api.trialExport(request);
  });
  const numeric = info ? info.numeric.filter((c) => c !== choice?.time && c !== choice?.service && c !== choice?.label) : [];

  return (
    <div className="stack">
      <div className="note">시각과 지표 값이 들어 있는 CSV를 올리면 같은 방식으로 탐지해 봅니다. 시간순으로 앞 70%로 평소 범위를 정하고 뒤 30%에 적용합니다. 올린 파일은 서버에 저장하지 않습니다.</div>
      <div className="row">
        <Field label="CSV 파일" grow><input type="file" accept=".csv,text/csv" onChange={(e) => onFile(e.target.files?.[0])} /></Field>
        <button className="btn" disabled={sample.busy} onClick={() => sample.run(null)}>예시 CSV 받기</button>
      </div>
      {fileError && <Flash kind="error">{fileError}</Flash>}
      {info && choice && (
        <>
          <div className="row">
            <Field label="시각 컬럼">
              <select value={choice.time} onChange={(e) => setChoice({ ...choice, time: e.target.value })}>{info.columns.map((c) => <option key={c}>{c}</option>)}</select>
            </Field>
            <Field label="서비스 컬럼">
              <select value={choice.service ?? ""} onChange={(e) => setChoice({ ...choice, service: e.target.value || null, show_service: null })}>
                <option value="">(없음, 전체를 한 서비스로)</option>
                {info.columns.map((c) => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <Field label="정답 라벨 컬럼 (0/1)">
              <select value={choice.label ?? ""} onChange={(e) => setChoice({ ...choice, label: e.target.value || null })}>
                <option value="">(없음)</option>
                {info.columns.map((c) => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <div className="field">
              <span>지표 컬럼</span>
              <div className="row" style={{ gap: 14, padding: "6px 0" }}>
                {numeric.map((c) => (
                  <Check key={c} label={c} checked={choice.values.includes(c)}
                         onChange={(on) => setChoice({ ...choice, values: on ? [...choice.values, c] : choice.values.filter((v) => v !== c) })} />
                ))}
              </div>
            </div>
          </div>
          {!choice.values.length && <Flash kind="warn">숫자로 된 지표 컬럼을 하나 이상 골라 주세요.</Flash>}
        </>
      )}
      {request && result.loading && !result.data && <Loading text="탐지하는 중입니다" />}
      {request && result.error && <Flash kind="error">{result.error}</Flash>}
      {request && result.data && (() => {
        const data = result.data;
        return (
          <>
            <Panel title="탐지 결과" description={`${fmt(data.summary.cut_time)}까지로 평소 범위를 정하고 그 뒤에 적용했습니다. 기준: ${data.summary.criteria}.`
              + (data.summary.dropped ? ` 시각을 읽지 못한 ${num(data.summary.dropped)}행은 뺐습니다.` : "")}
                   action={<button className="btn" disabled={save.busy} onClick={() => save.run(null)}>탐지 결과 CSV로 저장</button>}>
              <KeyValues items={[
                { label: "읽은 행", value: num(data.summary.rows) }, { label: "서비스", value: num(data.summary.services) },
                { label: "적용 구간의 시점", value: num(data.summary.test_points) }, { label: "탐지된 이상 구간", value: num(data.summary.events) },
              ]} />
            </Panel>
            {data.score && (
              <Panel title="현재 기준의 성능" description="올린 파일의 정답 라벨과 비교한 성능입니다.">
                <KeyValues items={[
                  { label: "Precision", value: data.score.precision.toFixed(3) }, { label: "Recall", value: data.score.recall.toFixed(3) },
                  { label: "F1", value: data.score.f1.toFixed(3) }, { label: "오탐 수", value: num(data.score.fp) },
                ]} />
              </Panel>
            )}
            {data.series && data.service && (
              <Panel title={data.service} action={data.services.length > 1 && (
                <select aria-label="그래프로 볼 서비스" value={data.service} onChange={(e) => setChoice({ ...choice!, show_service: e.target.value })}>
                  {data.services.map((s) => <option key={s}>{s}</option>)}
                </select>
              )}>
                {data.metrics.map((m) => (
                  <div key={m}>
                    <div className="note">{m}</div>
                    <MetricChart series={data.series!} metric={m} label={m} percent={false} aggMinutes={data.minutes} height={180} />
                  </div>
                ))}
                <Legend />
              </Panel>
            )}
            <Panel title={`탐지된 이상 구간 (${num(data.events_total)})`} description="최근 순으로 100건까지 보여줍니다.">
              {data.events.length ? (
                <div className="scroll-x">
                  <table className="t">
                    <thead><tr><th>서비스</th><th>시작</th><th>끝</th><th className="num">시점 수</th><th>지표</th><th className="num">최댓값</th><th className="num">상한</th></tr></thead>
                    <tbody>
                      {data.events.map((e, i) => (
                        <tr key={i}><td>{e.service}</td><td>{fmt(e.start)}</td><td>{fmt(e.end, "HH:mm")}</td><td className="num">{e.points}</td><td>{e.peak_metric}</td><td className="num">{sig(e.peak_value)}</td><td className="num">{sig(e.peak_upper)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="empty">탐지된 이상 구간이 없습니다.</div>}
            </Panel>
          </>
        );
      })()}
    </div>
  );
}
