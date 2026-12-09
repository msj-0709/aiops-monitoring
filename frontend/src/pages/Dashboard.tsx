// 대시보드: 전체 서비스의 지금 상태를 한눈에
import { useEffect, useRef, useState } from "react";
import { BarChart, COLORS, MiniChart, Sparkline } from "../components/charts";
import { Flash, KeyValues, Loader, Panel, ServiceState, Status, Usage } from "../components/ui";
import { api } from "../lib/api";
import { fmt, ms, pct } from "../lib/format";
import { go, href, useLoad } from "../lib/hooks";
import type { Meta, Overview } from "../lib/types";

export function TopBar({ data }: { data: Overview }) {
  return (
    <div className="topbar">
      <div className="name">MicroSS 서비스 모니터링</div>
      <div className="right">
        <span><i className={`dot ${data.has_data ? "" : "off"}`} />{data.has_data ? "실시간 수신 중" : "데이터 대기 중"}</span>
        <span>최근 {data.window}분</span>
        <span>{data.store}</span>
        {data.latest && <span>데이터 시각 <b>{fmt(data.latest)}</b> UTC</span>}
      </div>
    </div>
  );
}

export function Dashboard({ meta, onNewAlarm }: { meta: Meta; onNewAlarm: (text: string) => void }) {
  const state = useLoad(api.overview, [], meta.display.refresh * 1000);
  const [metric, setMetric] = useState<string | null>(null);
  const seen = useRef<Set<string> | null>(null);

  // 처음 본 경보는 화면 아래에 알림으로 띄움 (화면을 처음 열었을 때 이미 있던 경보는 제외)
  useEffect(() => {
    const ids = state.data?.alarm_ids;
    if (!ids) return;
    if (seen.current === null) {
      seen.current = new Set(ids.map((a) => a.id));
      return;
    }
    for (const alarm of ids) {
      if (!seen.current.has(alarm.id)) {
        seen.current.add(alarm.id);
        onNewAlarm(`${alarm.service}에서 이상을 탐지했습니다 (${fmt(alarm.start, "HH:mm")})`);
      }
    }
  }, [state.data, onNewAlarm]);

  return (
    <Loader state={state}>
      {(data) => {
        if (!data.has_data || !data.services || !data.summary || !data.trend) {
          return (
            <div className="stack">
              <TopBar data={data} />
              <Flash>아직 들어온 데이터가 없습니다. 다른 터미널에서 <code>python producer.py --reset</code>을 실행하면 이 화면이 채워집니다.</Flash>
            </div>
          );
        }
        const order = ["memory_usage", "cpu_usage"].filter((m) => data.metrics.includes(m));
        const shown = metric && order.includes(metric) ? metric : order[0];
        const end = ms(data.latest!), start = Math.min(...data.services.map((s) => (s.points.time.length ? ms(s.points.time[0]) : end)));
        return (
          <div className="stack">
            <TopBar data={data} />
            <Panel title="요약">
              <KeyValues items={[
                { label: "경보 상태", value: data.summary.alarm, tone: data.summary.alarm ? "alarm" : undefined },
                { label: data.summary.learning ? `정상 (기준 학습 중 ${data.summary.learning})` : "정상", value: data.summary.ok },
                { label: "처리할 경보", value: <a href={href("alarms")}>{data.summary.open}</a> },
                { label: "탐지 기준", value: data.criteria, tone: "text" },
              ]} />
            </Panel>

            <div className="cols c53">
              <Panel title="평소 범위를 넘은 서비스 수" description={`최근 ${data.window}분 동안 시점마다 몇 개 서비스가 상한을 넘었는지 보여줍니다.`}>
                <BarChart label="평소 범위를 넘은 서비스 수" unit="개 서비스" labels={data.trend.time.map((t) => fmt(t, "HH:mm"))}
                          groups={[{ name: "서비스 수", color: COLORS.red, values: data.trend.count }]} />
              </Panel>
              <Panel title={`상태 변화 기록 (${data.changes_total})`}>
                {data.changes!.length ? (
                  <table className="t">
                    <thead><tr><th>시각</th><th>상태</th><th>서비스와 내용</th></tr></thead>
                    <tbody>
                      {data.changes!.map((change, i) => (
                        <tr key={i}>
                          <td className="mut">{fmt(change.time, "HH:mm")}</td>
                          <td>{change.kind === "alarm" ? <Status kind="alarm">경보 상태</Status> : <Status kind="ok">정상</Status>}</td>
                          <td className="wrap"><a className="name" href={href("services", change.service)}>{change.service}</a><br /><span className="mut">{change.text}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : <div className="empty">아직 경보가 없습니다.</div>}
              </Panel>
            </div>

            <Panel title={`서비스 (${data.services.length})`}
                   description="막대의 길이가 지금 사용률, 막대 위 세로선이 평소 범위 상한입니다. 줄을 누르면 그 서비스를 자세히 봅니다.">
              <div className="scroll-x">
                <table className="t">
                  <thead>
                    <tr><th>서비스</th><th>상태</th>{data.metrics.map((m) => <th key={m}>{meta.metric_labels[m] ?? m}</th>)}</tr>
                  </thead>
                  <tbody>
                    {data.services.map((service) => (
                      <tr key={service.name} className="click" onClick={() => go("services", service.name)}>
                        <td><a className="name" href={href("services", service.name)} onClick={(e) => e.stopPropagation()}>{service.name}</a></td>
                        <td><ServiceState state={service.state} /></td>
                        {data.metrics.map((m) => (
                          <td key={m}>
                            <Usage value={service.values[m].value} upper={service.values[m].upper} over={service.values[m].over}>
                              <Sparkline values={(service.points[m] as (number | null)[]).slice(-60)} upper={service.values[m].upper} />
                            </Usage>
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel title={`전체 서비스 ${meta.metric_labels[shown] ?? shown}`}
                   description={`최근 ${data.window}분입니다. 점선은 평소 범위 상한, 빨간 점은 상한을 넘은 시점입니다.`}
                   action={order.length > 1 && (
                     <div className="seg" role="group" aria-label="한꺼번에 볼 지표">
                       {order.map((m) => <button key={m} className={m === shown ? "on" : ""} aria-pressed={m === shown} onClick={() => setMetric(m)}>{meta.short_labels[m] ?? m}</button>)}
                     </div>
                   )}>
              <div className="grid5">
                {data.services.map((service) => {
                  const now = service.values[shown];
                  return (
                    <a className="mini" key={service.name} href={href("services", service.name)}>
                      <div className="top">
                        <div className="nm">{service.name}</div>
                        <div className={`val ${now.over_now ? "over" : ""}`}>{pct(now.value)}</div>
                      </div>
                      <MiniChart times={service.points.time} values={service.points[shown] as (number | null)[]}
                                 over={service.points[`over_${shown}`] as boolean[]} upper={now.upper} start={start} end={end} />
                      <div className="ax"><span>{fmt(start, "HH:mm")}</span><span>{now.upper === null ? "기준 학습 중" : `상한 ${pct(now.upper)}`}</span><span>{fmt(end, "HH:mm")}</span></div>
                    </a>
                  );
                })}
              </div>
            </Panel>
          </div>
        );
      }}
    </Loader>
  );
}
