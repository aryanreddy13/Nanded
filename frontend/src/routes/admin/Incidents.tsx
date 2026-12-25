import { api, type IncidentRow } from "../../api/client";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, ListState, PageHead, statusName } from "./ui";

export function Incidents({ onOpen }: { onOpen?: (id: string) => void }) {
  const { data, failed, reload } = useLoad<IncidentRow[]>(() => api.incidents());
  return (
    <section>
      <PageHead title="Incidents" note="Cases an officer has confirmed are about the same problem. Each case keeps its own number, history and notifications." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No incidents yet. Link two cases from Review to start one.">
        <ul className="space-y-3">
          {(data ?? []).map((i) => (
            <li key={i.incident_id} className="sheet grid gap-x-10 gap-y-3 p-5 md:grid-cols-[16rem_1fr] md:p-6">
              <div>
                <strong className="text-[1.375rem] leading-tight font-bold">{i.incident_id}</strong>
                <p className="text-soft">{i.distinct_citizens} distinct citizens{i.departments.length > 0 && `, ${i.departments.join(", ")}`}</p>
              </div>
              <ul className="space-y-1">
                {i.grievance_ids.map((g) => <li key={g}><CaseLink id={g} onOpen={onOpen} /> <span className="text-soft">{i.statuses[g] ? statusName(i.statuses[g]) : "Status unknown"}</span></li>)}
              </ul>
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}
