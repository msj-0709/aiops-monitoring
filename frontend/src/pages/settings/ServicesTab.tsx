// 설정 > 서비스별 기준: 서비스마다 K를 따로 정하거나 알림을 끔
import { useEffect, useState } from "react";
import { Check, Field, Flash, Panel, Status } from "../../components/ui";
import { api } from "../../lib/api";
import { useAction } from "../../lib/hooks";
import type { SettingsData } from "../../lib/types";

export function ServicesTab({ data, onSaved }: { data: SettingsData; onSaved: () => void }) {
  const baseK = data.config.detection.k;
  const [target, setTarget] = useState(data.services[0]);
  const current = data.service_settings[target] ?? { k: null, muted: false };
  const [useDefault, setUseDefault] = useState(!current.k);
  const [k, setK] = useState(current.k ?? baseK);
  const [muted, setMuted] = useState(current.muted);
  useEffect(() => {
    setUseDefault(!current.k);
    setK(current.k ?? baseK);
    setMuted(!!current.muted);
  }, [target, current.k, current.muted, baseK]);
  const save = useAction(async () => {
    await api.saveService(target, { k: useDefault ? null : k, muted });
    onSaved();
  });
  return (
    <div className="cols c32">
      <Panel title="서비스별 기준" description="서비스마다 K를 따로 정하거나 알림을 끌 수 있습니다. 줄을 누르면 오른쪽에서 바꿉니다.">
        <table className="t">
          <thead><tr><th>서비스</th><th className="num">K</th><th>알림</th></tr></thead>
          <tbody>
            {data.services.map((s) => {
              const setting = data.service_settings[s];
              return (
                <tr key={s} className={`click ${s === target ? "pick" : ""}`} onClick={() => setTarget(s)}>
                  <td>{s}</td>
                  <td className="num">{setting?.k ? setting.k : `기본값 (${baseK})`}</td>
                  <td>{setting?.muted ? <Status kind="na">끔</Status> : <Status kind="ok">켬</Status>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>
      <Panel title={target}>
        <div className="stack">
          <Check label="기본 K를 그대로 사용" checked={useDefault} onChange={setUseDefault} />
          <Field label="이 서비스의 K">
            <input type="number" min={1} max={8} step={0.5} value={k} disabled={useDefault} onChange={(e) => setK(Number(e.target.value))} />
          </Field>
          <Check label="이 서비스의 알림 끄기 (점검 중인 서비스처럼 경보를 받고 싶지 않을 때)" checked={muted} onChange={setMuted} />
          <div><button className="btn primary" disabled={save.busy} onClick={() => save.run(`${target}의 기준을 저장했습니다.`)}>저장</button></div>
          {save.done && <Flash kind="ok">{save.done}</Flash>}
          {save.error && <Flash kind="error">저장하지 못했습니다: {save.error}</Flash>}
        </div>
      </Panel>
    </div>
  );
}
