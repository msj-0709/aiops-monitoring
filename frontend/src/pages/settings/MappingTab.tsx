// 설정 > 컬럼 매핑: 원본 데이터의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 정함
import { useEffect, useState } from "react";
import { Field, Flash, Loader, Panel, Status } from "../../components/ui";
import { api } from "../../lib/api";
import { useAction, useLoad } from "../../lib/hooks";
import type { Mapping } from "../../lib/types";

const ROLES: [keyof Mapping, string, boolean][] = [
  ["time", "시각", false], ["service", "서비스", false], ["label", "정답 라벨 (없으면 비움)", true],
  ["cpu_usage", "CPU 사용률", false], ["memory_usage", "메모리 사용률", false],
];
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function MappingTab({ onSaved }: { onSaved: () => void }) {
  const sample = useLoad(api.mappingSample, []);
  const [chosen, setChosen] = useState<Mapping | null>(null);
  useEffect(() => {
    if (sample.data) setChosen(sample.data.mapping);
  }, [sample.data]);
  const check = useLoad(() => (chosen ? api.mappingCheck(chosen) : Promise.resolve(null)), [JSON.stringify(chosen)]);
  const save = useAction(async (reset: boolean) => {
    if (reset) await api.resetMapping();
    else if (chosen) await api.saveSettings("mapping", chosen);
    sample.reload();
    onSaved();
  });

  return (
    <Loader state={sample}>
      {(data) => {
        if (!data.has_data || !data.columns || !chosen) {
          return <Flash>아직 들어온 데이터가 없습니다. producer.py가 데이터를 넣기 시작하면 원본 컬럼이 여기에 나타납니다.</Flash>;
        }
        const result = check.data;
        const duplicated = result?.duplicated ?? [];
        return (
          <div className="stack">
            <div className="note">들어오는 원본 데이터의 어떤 컬럼을 시각, 서비스, 지표로 쓸지 정합니다. 저장하면 대시보드와 경보에 바로 적용됩니다.</div>
            <Panel title={`원본 데이터 (컬럼 ${data.columns.length}개)`} description="가장 최근에 들어온 4행을 받은 그대로 보여줍니다.">
              <div className="scroll-x">
                <table className="t">
                  <thead><tr>{data.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>{data.rows!.map((row, i) => <tr key={i}>{data.columns!.map((c) => <td key={c}>{row[c]}</td>)}</tr>)}</tbody>
                </table>
              </div>
            </Panel>
            <div className="row">
              {ROLES.map(([role, title, optional]) => (
                <Field key={role} label={title}>
                  <select value={chosen[role] ?? ""} onChange={(e) => setChosen({ ...chosen, [role]: e.target.value || null })}>
                    {optional && <option value="">(없음)</option>}
                    {data.columns!.map((c) => <option key={c}>{c}</option>)}
                  </select>
                </Field>
              ))}
              <Field label="지표 값의 단위">
                <select value={chosen.unit} onChange={(e) => setChosen({ ...chosen, unit: e.target.value })}>
                  <option value="ratio">비율 (0 ~ 1)</option>
                  <option value="percent">퍼센트 (0 ~ 100)</option>
                </select>
              </Field>
            </div>
            {duplicated.length > 0 && <Flash kind="warn">같은 컬럼을 두 역할에 골랐습니다: {duplicated.join(", ")}</Flash>}
            {result?.rows && (
              <Panel title="매핑 점검" description={`최근 ${result.sample_size}행으로 각 컬럼이 역할에 맞게 읽히는지 확인했습니다.`}>
                <table className="t">
                  <thead><tr><th>역할</th><th>고른 컬럼</th><th>예시 값</th><th>점검</th></tr></thead>
                  <tbody>
                    {result.rows.map((row) => (
                      <tr key={row.role}><td>{row.title}</td><td>{row.column ?? "(없음)"}</td><td>{row.example}</td><td className="wrap"><Status kind={row.kind}>{row.text}</Status></td></tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            )}
            {result?.preview_error && <Flash kind="error">{result.preview_error}</Flash>}
            {result?.preview && result.preview.length > 0 && (
              <details>
                <summary>매핑 결과 미리보기</summary>
                <table className="t">
                  <thead><tr><th>시각</th><th>서비스</th><th className="num">CPU 사용률</th><th className="num">메모리 사용률</th><th className="num">정답 라벨</th></tr></thead>
                  <tbody>
                    {result.preview.map((row, i) => (
                      <tr key={i}><td>{row.time}</td><td>{row.service}</td><td className="num">{row.cpu_usage}</td><td className="num">{row.memory_usage}</td><td className="num">{row.label ?? "–"}</td></tr>
                    ))}
                  </tbody>
                </table>
              </details>
            )}
            <div className="row">
              <button className="btn primary" disabled={save.busy || duplicated.length > 0 || same(chosen, data.mapping)} onClick={() => save.run("컬럼 매핑을 저장했습니다.", false)}>저장</button>
              <button className="btn" disabled={save.busy || same(data.mapping, data.defaults)} onClick={() => save.run("기본값으로 되돌렸습니다.", true)}>기본값으로 되돌리기</button>
            </div>
            {save.done && <Flash kind="ok">{save.done}{result?.problems ? ` 점검에서 확인이 필요한 항목이 ${result.problems}개 있습니다.` : ""}</Flash>}
            {save.error && <Flash kind="error">저장하지 못했습니다: {save.error}</Flash>}
          </div>
        );
      }}
    </Loader>
  );
}
