// 설정 > 알림과 AI
import { useEffect, useState } from "react";
import { Check, Field, Flash, Loader, Panel, Status } from "../../components/ui";
import { api } from "../../lib/api";
import { fmt } from "../../lib/format";
import { useAction, useLoad } from "../../lib/hooks";
import type { AIConfig, SettingsData } from "../../lib/types";

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function NotifyAITab({ data, onSaved }: { data: SettingsData; onSaved: () => void }) {
  const notifications = useLoad(api.notifications, []);
  const [results, setResults] = useState<{ channel: string; result: string; ok: boolean }[]>([]);
  const test = useAction(async () => setResults((await api.notifyTest()).results));
  const toggle = useAction(async (enabled: boolean) => {
    await api.saveSettings("notify", { enabled });
    notifications.reload();
    onSaved();
  });
  const [ai, setAi] = useState<AIConfig>(data.config.ai);
  useEffect(() => setAi(data.config.ai), [JSON.stringify(data.config.ai)]);
  const saveAi = useAction(async () => {
    await api.saveSettings("ai", ai);
    onSaved();
  });

  return (
    <div className="cols c2">
      <Loader state={notifications}>
        {(info) => {
          const configured = info.channels.some((c) => c.configured);
          return (
            <div className="stack">
              <Panel title="알림 채널" description="새 경보가 생기면 설정된 채널로 한 번씩 보냅니다. 주소와 비밀번호는 서버 환경변수에 넣습니다 (README 참고).">
                <table className="t">
                  <thead><tr><th>채널</th><th>상태</th></tr></thead>
                  <tbody>
                    {info.channels.map((c) => (
                      <tr key={c.name}><td>{c.name}</td><td>{c.configured ? <Status kind="ok">설정됨</Status> : <Status kind="na">설정 안 됨</Status>}</td></tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
              <div className="row">
                <Check label="새 경보를 알림 채널로 보내기" checked={info.enabled} disabled={toggle.busy} onChange={(on) => toggle.run(null, on)} />
                <button className="btn" disabled={!configured || test.busy} onClick={() => test.run(null)}>시험 알림 보내기</button>
              </div>
              {test.error && <Flash kind="error">{test.error}</Flash>}
              {results.map((r) => <Flash key={r.channel} kind={r.ok ? "ok" : "error"}>{r.channel}: {r.result}</Flash>)}
              <Panel title={`보낸 알림 (${info.sent_total})`}>
                {info.sent.length ? (
                  <table className="t">
                    <thead><tr><th>경보 시작</th><th>서비스</th><th>결과</th></tr></thead>
                    <tbody>
                      {info.sent.map((s, i) => (
                        <tr key={i}><td>{fmt(s.start, "MM-DD HH:mm")}</td><td>{s.service}</td><td className="wrap">{s.results.map((r) => `${r.channel} ${r.result}`).join(", ") || "–"}</td></tr>
                      ))}
                    </tbody>
                  </table>
                ) : <div className="empty">아직 보낸 알림이 없습니다.</div>}
              </Panel>
            </div>
          );
        }}
      </Loader>
      <Panel title="AI 원인 분석" description="경보에서 'AI로 원인 분석하기'를 누를 때 쓰는 설정입니다.">
        <div className="stack">
          <Field label="OpenAI 모델" hint={data.ai.model_locked ? `서버 환경변수 OPENAI_MODEL의 값(${data.ai.model})을 씁니다` : undefined}>
            <input type="text" value={ai.model} disabled={data.ai.model_locked} onChange={(e) => setAi({ ...ai, model: e.target.value })} />
          </Field>
          {data.ai.key_configured
            ? <Status kind="ok">OpenAI API 키가 서버에 설정되어 있습니다</Status>
            : <Status kind="na">OpenAI API 키가 서버에 없습니다. 경보의 원인 분석 탭에서 직접 넣거나 환경변수 OPENAI_API_KEY를 설정하세요</Status>}
          <Field label={`경보 앞뒤로 볼 로그 범위: ${ai.pad_minutes}분`}>
            <input type="range" min={0} max={30} step={5} value={ai.pad_minutes} onChange={(e) => setAi({ ...ai, pad_minutes: Number(e.target.value) })} />
          </Field>
          <Field label={`반복 분석 횟수: ${ai.repeats}회`} hint="2 이상이면 같은 경보를 여러 번 분석해 답이 같은지 확인합니다">
            <input type="range" min={1} max={3} value={ai.repeats} onChange={(e) => setAi({ ...ai, repeats: Number(e.target.value) })} />
          </Field>
          <Check label="장애 주입 로그 빼고 분석" checked={ai.exclude_injection} onChange={(on) => setAi({ ...ai, exclude_injection: on })} />
          <div className="note">[memory_anomalies]처럼 원인이 그대로 적힌 로그를 AI에 주지 않습니다. 근거가 없을 때 판단을 보류하는지 확인할 수 있습니다.</div>
          <div><button className="btn primary" disabled={saveAi.busy || same(ai, data.config.ai) || !ai.model.trim()} onClick={() => saveAi.run("AI 분석 설정을 저장했습니다.")}>저장</button></div>
          {saveAi.done && <Flash kind="ok">{saveAi.done}</Flash>}
          {saveAi.error && <Flash kind="error">저장하지 못했습니다: {saveAi.error}</Flash>}
        </div>
      </Panel>
    </div>
  );
}
