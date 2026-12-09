// 원인 분석 레포트와 검증 결과
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useAction } from "../lib/hooks";
import type { Candidate, SavedReport } from "../lib/types";
import { Flash, Panel, Status } from "./ui";

function EvidenceList({ candidate }: { candidate: Candidate }) {
  const items = candidate.evidence ?? [];
  if (!items.length) return <div className="note">제시된 근거가 없습니다.</div>;
  return (
    <ul>
      {items.map((e, i) => (
        <li key={i}>
          <b>{e.type === "log" ? `로그 ${e.log_id}` : "수치"}</b>: {e.quote}
        </li>
      ))}
    </ul>
  );
}

export function ReportView({ saved }: { saved: SavedReport }) {
  const docx = useAction(() => api.reportDocx(saved.key));
  const view = saved.view;
  const save = saved.has_docx && (
    <button className="btn primary" disabled={docx.busy} onClick={() => docx.run(null)}>
      {docx.busy ? "만드는 중" : "Word 보고서로 저장"}
    </button>
  );
  if (!view) {
    // 예전 형식으로 저장된 레포트는 글 그대로 보여줌
    return (
      <Panel title="원인 분석 레포트" description={`${fmt(saved.created)} UTC 작성`} action={save}>
        <pre className="code">{saved.markdown}</pre>
      </Panel>
    );
  }
  const { report, citations, comparison, consistency } = view;
  const candidates = report.cause_candidates ?? [];
  const matched = citations.filter((c) => c.matched).length;
  return (
    <div className="stack">
      {view.errors.length > 0 && <Flash kind="error">AI 응답을 처리하지 못한 실행이 있습니다: {view.errors.join(" / ")}</Flash>}
      {docx.error && <Flash kind="error">Word 보고서를 만들지 못했습니다: {docx.error}</Flash>}
      <Panel title="원인 분석 레포트" description={`${fmt(saved.created)} UTC 작성, 모델 ${saved.model}`} action={save}>
        <div className="report">
          {report.insufficient_evidence && <Flash kind="warn">근거가 부족해 원인 판단을 보류했습니다.</Flash>}
          {report.summary && (
            <>
              <h3>요약</h3>
              <div>{report.summary}</div>
            </>
          )}
          {candidates.map((candidate, i) => (
            <div key={i} className={i === 0 ? "" : "other"}>
              <h3>{i === 0 ? "원인 후보" : `다른 후보 ${i}`}</h3>
              <div className="cause">{candidate.cause}</div>
              <h3>판단 근거</h3>
              <EvidenceList candidate={candidate} />
              <h3>확신도</h3>
              <div>{candidate.confidence || "–"}</div>
            </div>
          ))}
          {(report.recommended_actions ?? []).length > 0 && (
            <>
              <h3>권장 조치</h3>
              <ul>{report.recommended_actions!.map((action, i) => <li key={i}>{action}</li>)}</ul>
            </>
          )}
        </div>
      </Panel>
      <Panel title="검증" description="이 설명을 믿을 수 있는지 확인한 결과입니다.">
        {citations.length ? (
          <>
            <div className="checkrow">
              <Status kind={matched === citations.length ? "ok" : "alarm"}>인용 검증</Status>
              <div>로그 인용 {citations.length}건 중 {matched}건이 실제 입력 로그와 일치합니다.</div>
            </div>
            {citations.filter((c) => !c.matched).map((c, i) => (
              <div className="checkrow" key={i}>
                <Status kind="alarm">{c.log_id}</Status>
                <div>{c.verdict}: "{c.quote.slice(0, 80)}"</div>
              </div>
            ))}
          </>
        ) : (
          <div className="checkrow"><Status kind="na">인용 검증</Status><div>AI가 인용한 로그가 없습니다.</div></div>
        )}
        <div className="checkrow">
          {comparison ? (
            <>
              <Status kind={comparison.matched ? "ok" : "alarm"}>정답 비교</Status>
              <div>실제 장애 유형은 {comparison.actual}, AI의 1순위 분류는 {comparison.predicted}입니다.</div>
            </>
          ) : (
            <>
              <Status kind="na">정답 비교</Status>
              <div>이 구간에는 기록된 장애 유형이 없어 비교하지 않았습니다.</div>
            </>
          )}
        </div>
        {consistency && (
          <div className="checkrow">
            <Status kind={consistency.consistent ? "ok" : "alarm"}>반복 일관성</Status>
            <div>{consistency.categories.length}회 반복한 1순위 분류: {consistency.categories.join(", ")}</div>
          </div>
        )}
      </Panel>
    </div>
  );
}
