// 서비스: 서비스 하나를 깊게
import { MetricChart } from "../components/charts";
import { Field, Flash, IncidentState, Legend, Loader, Panel, Segmented, ServiceState } from "../components/ui";
import { api } from "../lib/api";
import { fmt, pct } from "../lib/format";
import { go, useLoad } from "../lib/hooks";
import type { Gauge, Meta } from "../lib/types";

const RANGES: [number, string][] = [[60, "1시간"], [180, "3시간"], [360, "6시간"], [720, "12시간"]];

/** 지표 하나의 지금 값을 크게: 숫자, 막대(세로선이 상한), 평소 수준 */
function GaugeCard({ gauge, title }: { gauge: Gauge; title: string }) {
  if (gauge.value === null) return <Panel title={title}><div className="empty">아직 값이 없습니다.</div></Panel>;
  if (gauge.upper === null) {
    return (
      <Panel title={title}>
        <div className="big">{pct(gauge.value)}</div>
        <div className="note">평소 범위를 학습하는 중이라 아직 상한이 없습니다.</div>
      </Panel>
    );
  }
  const clamp = (v: number) => Math.max(0, Math.min(v, 1)) * 100;
  const gap = Math.abs(gauge.value - gauge.upper) * 100;
  return (
    <Panel title={title}>
      <div className={`big ${gauge.over ? "over" : ""}`}>{pct(gauge.value)}</div>
      <div className={`gauge wide ${gauge.over ? "over" : ""}`}>
        <div className="bar" style={{ width: `${clamp(gauge.value)}%` }} />
        <div className="lim" style={{ left: `${clamp(gauge.upper)}%` }} />
      </div>
      <div className="note">
        평소 중심 {pct(gauge.center)}, 상한 {pct(gauge.upper)}. {gauge.over ? `상한보다 ${gap.toFixed(1)}%p 높습니다` : `상한까지 ${gap.toFixed(1)}%p 남았습니다`}
      </div>
    </Panel>
  );
}

export function ServicePage({ meta, name, range }: { meta: Meta; name?: string; range?: string }) {
  const service = name || meta.services[0];
  const options = meta.services.includes(service) ? meta.services : [...meta.services, service];
  const minutes = RANGES.some(([m]) => String(m) === range) ? Number(range) : 180;
  const state = useLoad(() => api.service(service, minutes), [service, minutes], meta.display.refresh * 1000);

  return (
    <div className="stack">
      <div className="row">
        <Field label="서비스">
          <select value={service} onChange={(e) => go("services", e.target.value, String(minutes))}>
            {options.map((s) => <option key={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="그래프 구간">
          <Segmented label="그래프 구간" options={RANGES} value={minutes} onChange={(m) => go("services", service, String(m))} />
        </Field>
      </div>
      <Loader state={state}>
        {(data) => {
          if (data.service !== service) return null;
          if (!data.has_data || !data.series) {
            return (
              <>
                <div className="svc-head"><h1>{service}</h1><ServiceState state={undefined} /></div>
                <Flash>이 서비스의 데이터가 아직 들어오지 않았습니다. producer.py가 데이터를 넣기 시작하면 채워집니다.</Flash>
              </>
            );
          }
          return (
            <>
              <header>
                <div className="svc-head"><h1>{service}</h1><ServiceState state={data.state} /></div>
                <p className="page-sub">데이터 시각 {fmt(data.latest)} UTC. 이 서비스의 기준: {data.criteria}.</p>
              </header>
              {data.learning && (
                <Flash>
                  새로 들어온 서버라 평소 범위를 학습하는 중입니다 ({data.learning.have}분 / {data.learning.need}분). 학습이 끝나면 상한이 생기고 탐지를 시작합니다.
                </Flash>
              )}
              <div className="cols c2">
                {data.gauges!.map((gauge) => <GaugeCard key={gauge.metric} gauge={gauge} title={`${meta.metric_labels[gauge.metric] ?? gauge.metric} 지금`} />)}
              </div>
              <div className="cols c53">
                <div className="stack">
                  {data.metrics.map((m) => (
                    <Panel key={m} title={meta.metric_labels[m] ?? m}>
                      <MetricChart series={data.series!} metric={m} label={meta.metric_labels[m] ?? m} aggMinutes={data.minutes} />
                    </Panel>
                  ))}
                  <Legend />
                </div>
                <div className="stack">
                  <Panel title={`이 서비스의 경보 (${data.alarms_total})`} description="줄을 누르면 처리와 원인 분석 화면으로 갑니다.">
                    {data.alarms!.length ? (
                      <table className="t">
                        <thead><tr><th>시작</th><th>지속</th><th>내용</th><th>처리</th></tr></thead>
                        <tbody>
                          {data.alarms!.map((alarm) => (
                            <tr key={alarm.id} className="click" onClick={() => go("alarms", alarm.id)}>
                              <td>{fmt(alarm.start, "MM-DD HH:mm")}</td>
                              <td>{alarm.minutes}분</td>
                              <td>{meta.short_labels[alarm.metric] ?? alarm.metric} {pct(alarm.peak_value)}</td>
                              <td><IncidentState status={alarm.status} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    ) : <div className="empty">이 서비스에서 탐지된 경보가 없습니다.</div>}
                  </Panel>
                  <Panel title="이 서비스의 최근 로그">
                    {data.logs!.length ? (
                      <table className="t">
                        <thead><tr><th>시각</th><th>수준</th><th>내용</th></tr></thead>
                        <tbody>
                          {data.logs!.map((log, i) => (
                            <tr key={i}><td className="mut">{fmt(log.time, "HH:mm:ss")}</td><td>{log.level}</td><td className="wrap">{log.content}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    ) : <div className="empty">이 구간에 이 서비스의 로그가 없습니다.</div>}
                  </Panel>
                </div>
              </div>
            </>
          );
        }}
      </Loader>
    </div>
  );
}
