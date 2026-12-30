import { api, type Bottleneck, type Workload as Row } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { useLoad } from "../../utils/useLoad";
import { ListState, PageHead } from "./ui";

const DAYS = 30; // the server's window

/** Places where complaints arrive faster than the department resolves them. */
function Bottlenecks({ version }: { version: number }) {
  const { data, failed, reload } = useLoad<Bottleneck[]>(() => api.bottlenecks(), version);
  const slow = data && data.filter((b) => b.load > 1).slice(0, 8);
  return (
    <section className="mb-12">
      <PageHead title={<>Where work is piling up<RecBadge text="recommendation" /></>} note={`Complaints arriving faster than they are resolved, last ${DAYS} days.`} />
      <ListState data={slow} failed={failed} reload={() => void reload()} empty="No department is falling clearly behind in any taluka.">
        <ul className="sheet px-5">
          {(slow ?? []).map((b) => (
            <li key={`${b.department_id}${b.taluka}`} className="grid gap-x-8 gap-y-1 border-b border-line py-3 last:border-0 sm:grid-cols-[8rem_1fr_auto]">
              <strong className="font-semibold">{b.department_id}</strong>
              <span>{b.taluka}</span>
              <span>{Math.round(b.arrivals_per_day * DAYS)} arrived, {Math.round(b.resolved_per_day * DAYS)} resolved</span>
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}

export function Workload({ version = 0 }: { version?: number }) {
  const { data, failed, reload } = useLoad<Row[]>(() => api.workload(), version);
  const rows = [...(data ?? [])].sort((a, b) => b.open / (b.max_load || 1) - a.open / (a.max_load || 1));
  return (
    <>
      <Bottlenecks version={version} />
    <section>
      <PageHead title="Officer workload" note="Open cases against each officer's limit, fullest first. Counts the cases they own and those they have a work order or a department task for." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No officers are listed.">
        <div className="sheet overflow-x-auto">
          <table className="w-full text-left">
            <thead><tr className="border-b border-line text-xs text-soft">
              <th className="py-3 pr-4 pl-5 font-medium">Officer</th><th className="px-4 py-3 font-medium">Department</th><th className="py-3 pr-5 pl-4 font-medium">Open cases</th>
            </tr></thead>
            <tbody>{rows.map((r) => {
              const full = r.open >= r.max_load;
              return (
                <tr key={r.officer_id} className="border-b border-line last:border-0">
                  <td className="py-3 pr-4 pl-5"><span className="font-medium">{r.name}</span> <span className="text-soft">{r.officer_id}</span></td>
                  <td className="px-4 py-3">{r.department_name ?? r.department_id} {r.department_name && <span className="text-soft">{r.department_id}</span>}</td>
                  <td className="py-3 pr-5 pl-4">
                    <span className="flex items-center gap-3">
                      <span aria-hidden="true" className="hidden h-2 w-36 overflow-hidden rounded-sm bg-road-tint sm:block">
                        <span className={`block h-full ${full ? "bg-red-600" : "bg-road"}`} style={{ width: `${Math.min(100, (r.open / (r.max_load || 1)) * 100)}%` }} />
                      </span>
                      <span className={full ? "font-semibold text-red-600" : ""}>{r.open} of {r.max_load}{full && ", full"}</span>
                    </span>
                  </td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      </ListState>
    </section>
    </>
  );
}
