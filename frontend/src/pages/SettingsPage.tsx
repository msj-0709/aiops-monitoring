// 설정: 탐지 기준과 데이터, 알림
import { Loader, PageTitle, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { num } from "../lib/format";
import { go, useLoad } from "../lib/hooks";
import type { Meta } from "../lib/types";
import { DetectionTab } from "./settings/DetectionTab";
import { IngestTab } from "./settings/IngestTab";
import { MappingTab } from "./settings/MappingTab";
import { NotifyAITab } from "./settings/NotifyAITab";
import { ServicesTab } from "./settings/ServicesTab";
import { TrialTab } from "./settings/TrialTab";

const TABS: [string, string][] = [["detection", "탐지 기준"], ["services", "서비스별 기준"], ["mapping", "컬럼 매핑"], ["ingest", "데이터 수집"], ["notify", "알림과 AI"], ["trial", "내 데이터로 시험"]];

export function SettingsPage({ meta, tab, onChanged }: { meta: Meta; tab?: string; onChanged: () => void }) {
  const current = TABS.some(([key]) => key === tab) ? (tab as string) : "detection";
  const state = useLoad(api.settings, []);
  const saved = () => {
    state.reload();
    onChanged();
  };
  return (
    <>
      <PageTitle title="설정">탐지 기준과 데이터, 알림을 정합니다. 바꾼 내용은 '저장'을 눌러야 적용됩니다.</PageTitle>
      <Tabs tabs={TABS} value={current} onChange={(key) => go("settings", key)} />
      <Loader state={state}>
        {(data) => (
          <div className="stack">
            {current === "detection" && <DetectionTab data={data} meta={meta} onSaved={saved} />}
            {current === "services" && <ServicesTab data={data} onSaved={saved} />}
            {current === "mapping" && <MappingTab onSaved={saved} />}
            {current === "ingest" && <IngestTab data={data} onSaved={saved} />}
            {current === "notify" && <NotifyAITab data={data} onSaved={saved} />}
            {current === "trial" && <TrialTab />}
            <div className="note">
              저장소: {data.store.name}.
              {data.store.metric_rows !== null && ` 지금까지 메트릭 ${num(data.store.metric_rows)}행과 로그 ${num(data.store.log_rows)}행을 받았습니다.`}
            </div>
            <details>
              <summary>과거 데이터로 시연하는 방법</summary>
              <p>실제 서버 대신 <code>producer.py</code>가 과거 데이터(GAIA)를 실제 시간차를 두고 저장소에 넣습니다. 실제 서버를 붙이는 방법은 '데이터 수집' 탭에 있습니다.</p>
              <pre className="code">{"python producer.py --reset                 # 2021-08-29 18:30부터 60배속\npython producer.py --reset --speed 20      # 더 천천히"}</pre>
              <p>Supabase를 쓰는 경우 producer를 실행하는 컴퓨터의 <code>.env</code>에도 SUPABASE_URL과 SUPABASE_SERVICE_KEY가 필요합니다. 자세한 내용은 README를 보세요.</p>
            </details>
          </div>
        )}
      </Loader>
    </>
  );
}
