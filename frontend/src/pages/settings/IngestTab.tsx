// 설정 > 데이터 수집: 실제 리눅스 서버에 수집기를 설치해 붙이는 방법과, 들어온 서버의 평소 범위 학습 상태
import { useEffect, useState } from "react";
import { Field, Flash, Loader, Panel, Status } from "../../components/ui";
import { api } from "../../lib/api";
import { fmt } from "../../lib/format";
import { useAction, useLoad } from "../../lib/hooks";
import type { SettingsData } from "../../lib/types";

export function IngestTab({ data, onSaved }: { data: SettingsData; onSaved: () => void }) {
  const status = useLoad(api.ingestStatus, [], 10000);
  const [minutes, setMinutes] = useState(data.config.baseline.learn_minutes);
  useEffect(() => setMinutes(data.config.baseline.learn_minutes), [data.config.baseline.learn_minutes]);
  const save = useAction(async () => {
    await api.saveSettings("baseline", { learn_minutes: minutes });
    status.reload();
    onSaved();
  });
  const relearn = useAction(async (service: string) => {
    await api.relearn(service);
    status.reload();
  });
  const server = window.location.origin;

  return (
    <Loader state={status}>
      {(info) => (
        <div className="stack">
          <div className="note">
            리눅스 서버에 수집기를 설치하면 1분마다 CPU·메모리 사용률과 새로 쌓인 로그를 이 서버로 보냅니다.
            처음 보는 서버는 일정 시간 동안 값을 지켜본 뒤 그 서버만의 평소 범위를 정하고, 그다음부터 탐지합니다.
          </div>
          {info.enabled
            ? <Flash kind="ok">수집을 받을 준비가 되어 있습니다. 수집기에는 서버의 INGEST_TOKEN과 같은 값을 넣습니다.</Flash>
            : <Flash kind="warn">이 서버에는 수집 토큰이 없어 수집기의 데이터를 받지 않습니다. 서버 환경변수 INGEST_TOKEN에 추측하기 어려운 긴 값을 넣고 다시 시작하세요.</Flash>}

          <Panel title={`수집기로 들어온 서버 (${info.sources.length})`} description="과거 데이터(GAIA)에 없던 이름으로 들어온 서버입니다.">
            {info.sources.length ? (
              <div className="scroll-x">
                <table className="t">
                  <thead><tr><th>서버</th><th>마지막 수신(UTC)</th><th>평소 범위</th><th>학습에 쓴 구간</th><th></th></tr></thead>
                  <tbody>
                    {info.sources.map((s) => (
                      <tr key={s.service}>
                        <td>{s.service}</td>
                        <td>{fmt(s.last_time, "MM-DD HH:mm")}</td>
                        <td>{s.learning ? <Status kind="na">학습 중 ({s.learning.have}분 / {s.learning.need}분)</Status> : <Status kind="ok">학습 완료</Status>}</td>
                        <td>{s.learned_from ? `${fmt(s.learned_from, "MM-DD HH:mm")} ~ ${fmt(s.learned_to, "HH:mm")} (${s.points}개 시점)` : "–"}</td>
                        <td className="num">
                          <button className="btn" disabled={relearn.busy || !!s.learning} onClick={() => relearn.run(`${s.service}의 평소 범위를 지금부터 다시 학습합니다.`, s.service)}>다시 학습</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="empty">아직 수집기로 들어온 서버가 없습니다.</div>}
            {relearn.done && <Flash kind="ok">{relearn.done}</Flash>}
            {relearn.error && <Flash kind="error">{relearn.error}</Flash>}
          </Panel>

          <div className="row">
            <Field label="새 서버의 평소 범위를 학습하는 시간(분)" hint="이 시간 동안은 탐지하지 않습니다. 실제 운영에서는 하루(1440) 이상을 권장합니다">
              <input type="number" min={5} max={10080} step={5} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} />
            </Field>
            <button className="btn primary" disabled={save.busy || minutes === data.config.baseline.learn_minutes} onClick={() => save.run("저장했습니다.")}>저장</button>
          </div>
          {save.done && <Flash kind="ok">{save.done}</Flash>}
          {save.error && <Flash kind="error">저장하지 못했습니다: {save.error}</Flash>}

          <Panel title="수집기 설치 방법" description="파이썬 3.8 이상이 있는 리눅스 서버에서 실행합니다. 추가로 설치할 것은 없습니다.">
            <p>1. 저장소의 <code>agent/aiops_agent.py</code> 파일 하나를 서버에 복사합니다.</p>
            <p>2. 보내지 않고 값만 찍어 보며 확인합니다.</p>
            <pre className="code">python3 aiops_agent.py --once --dry-run --log /var/log/syslog</pre>
            <p>3. 서버 주소와 토큰을 환경변수로 넣고 실행합니다. 토큰은 명령줄에 적지 않습니다.</p>
            <pre className="code">{`export AIOPS_SERVER=${server}\nexport AIOPS_TOKEN=(서버의 INGEST_TOKEN과 같은 값)\npython3 aiops_agent.py --log /var/log/syslog`}</pre>
            <p>계속 켜 두려면 <code>agent/aiops-agent.service</code>를 참고해 systemd에 등록합니다. 과거 데이터 시연(producer)과 실제 수집을 같은 저장소에 섞으면 시각이 달라 화면이 어긋나므로, 바꿀 때는 <code>python producer.py --reset</code>처럼 저장소를 비우고 시작하세요.</p>
          </Panel>
        </div>
      )}
    </Loader>
  );
}
