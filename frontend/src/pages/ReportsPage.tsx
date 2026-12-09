// 리포트: 기간 요약과 분석 레포트 이력
import { useState } from "react";
import { BarChart, ChartLegend, COLORS } from "../components/charts";
import { ReportView } from "../components/ReportView";
import { Field, Flash, KeyValues, Loader, PageTitle, Panel, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { fmt, num, pct } from "../lib/format";
import { go, useAction, useLoad } from "../lib/hooks";

function Period() {
  const [range, setRange] = useState<{ from?: string; to?: string }>({});
  const state = useLoad(() => api.period(range.from, range.to), [range.from, range.to]);
  const save = useAction(() => api.periodExport(range.from, range.to));
  return (
    <Loader state={state}>
      {(data) => (
        <div className="stack">
          <div className="row">
            <Field label="시작일"><input type="date" value={data.from} min={data.first_day} max={data.to} onChange={(e) => setRange({ ...range, from: e.target.value })} /></Field>
            <Field label="종료일"><input type="date" value={data.to} min={data.from} max={data.last_day} onChange={(e) => setRange({ ...range, to: e.target.value })} /></Field>
            <button className="btn" disabled={data.empty || save.busy} onClick={() => save.run(null)}>이상 구간 목록 CSV로 저장</button>
          </div>
          {save.error && <Flash kind="error">{save.error}</Flash>}
          {data.empty || !data.summary ? <Flash>이 기간에는 탐지된 이상 구간이 없습니다.</Flash> : (
            <>
              <Panel title="요약" description={`과거 데이터의 평가 기간(뒤 30%)을 대상으로 계산했습니다. 기준: ${data.criteria}.`}>
                <KeyValues items={[
                  { label: "탐지된 이상 구간", value: num(data.summary.events) },
                  { label: "기준을 넘은 시간", value: `${num(data.summary.minutes)}분` },
                  { label: "장애 기록과 겹친 구간", value: `${num(data.summary.matched)} (${pct(data.summary.matched_ratio, 0)})` },
                  { label: "경보가 가장 많은 서비스", value: `${data.summary.busiest} (${data.summary.busiest_count})`, tone: "text" },
                ]} />
              </Panel>
              <Panel title="날짜별 이상 구간 수" action={<ChartLegend items={[{ name: "장애 기록과 겹친 구간", color: COLORS.blue }, { name: "장애 기록이 없는 구간", color: COLORS.gray }]} />}>
                <BarChart label="날짜별 이상 구간 수" unit="건" labels={data.daily!.map((d) => d.day.slice(5))}
                          groups={[{ name: "겹침", color: COLORS.blue, values: data.daily!.map((d) => d.recorded) },
                                   { name: "기록 없음", color: COLORS.gray, values: data.daily!.map((d) => d.unrecorded) }]} />
              </Panel>
              <Panel title="서비스별">
                <div className="scroll-x">
                  <table className="t">
                    <thead><tr><th>서비스</th><th className="num">이상 구간</th><th className="num">기준 초과 시간</th><th className="num">평균 지속</th><th className="num">장애 기록과 겹침</th><th className="num">최고 값</th></tr></thead>
                    <tbody>
                      {data.services!.map((s) => (
                        <tr key={s.service}>
                          <td>{s.service}</td><td className="num">{num(s.events)}</td><td className="num">{num(s.minutes)}분</td>
                          <td className="num">{s.mean_minutes.toFixed(1)}분</td><td className="num">{num(s.matched)}</td><td className="num">{pct(s.peak)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
            </>
          )}
        </div>
      )}
    </Loader>
  );
}

function History({ selected }: { selected?: string }) {
  const list = useLoad(api.reports, []);
  const key = selected ?? list.data?.items[0]?.key;
  const opened = useLoad(() => (key ? api.report(key) : Promise.resolve(null)), [key]);
  return (
    <Loader state={list}>
      {(data) => (
        <div className="stack">
          <Panel title={`분석 레포트 (${data.total})`} description="경보에서 원인 분석을 하면 자동으로 저장됩니다. 최근 20건을 보여주며, 줄을 누르면 아래에 내용이 열립니다.">
            {data.items.length ? (
              <div className="scroll-x">
                <table className="t">
                  <thead><tr><th>작성 시각(UTC)</th><th>서비스</th><th>경보 시작</th><th>원인</th><th>분류</th></tr></thead>
                  <tbody>
                    {data.items.map((r) => (
                      <tr key={r.key} className={`click ${r.key === key ? "pick" : ""}`} onClick={() => go("reports", "history", r.key)}>
                        <td>{fmt(r.created, "MM-DD HH:mm")}</td><td>{r.service}</td><td>{fmt(r.start, "MM-DD HH:mm")}</td>
                        <td className="wrap">{r.insufficient ? "(판단 보류)" : r.cause}</td><td>{r.category}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="empty">아직 저장된 레포트가 없습니다. 경보에서 'AI로 원인 분석하기'를 누르면 여기에 쌓입니다.</div>}
          </Panel>
          {key && <Loader state={opened}>{(saved) => (saved && saved.key === key ? <ReportView saved={saved} /> : null)}</Loader>}
        </div>
      )}
    </Loader>
  );
}

export function ReportsPage({ tab, selected }: { tab?: string; selected?: string }) {
  const current = tab === "history" ? "history" : "period";
  return (
    <>
      <PageTitle title="리포트">기간별 요약과, AI로 만든 원인 분석 레포트를 모아 봅니다.</PageTitle>
      <Tabs tabs={[["period", "기간 요약"], ["history", "분석 레포트"]]} value={current} onChange={(k) => go("reports", k)} />
      {current === "period" ? <Period /> : <History selected={selected} />}
    </>
  );
}
