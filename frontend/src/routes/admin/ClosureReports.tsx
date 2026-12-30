import { useEffect, useState } from "react";
import { api, type ClosureReports as Reports } from "../../api/client";

const when = (at: string) => new Date(at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** The department's own words and photos about what was done, so that nobody verifies a closure unseen. */
export function ClosureReports({ id, version = 0, latest = false }: { id: string; version?: number; /** Only the newest report. */ latest?: boolean }) {
  const [data, setData] = useState<Reports | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    setFailed(false);
    api.closureReports(id).then((r) => { if (live) setData(r); }, () => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [id, version]);
  if (failed) return <p className="mt-4 text-soft">The department's report could not be loaded.</p>;
  if (!data?.reports.length) return null;
  return (
    <section className="mt-4 space-y-4">
      {(latest ? data.reports.slice(0, 1) : data.reports).map((r) => (
        <article key={r.id} className="rounded-2xl bg-ground p-5">
          <h3 className="text-base font-bold">Closure report</h3>
          <p className="text-xs text-soft">{r.department_name ?? r.officer_id}, {when(r.at)}</p>
          <p className="mt-2 whitespace-pre-wrap">{r.action_text}</p>
          {r.files.length === 0 && <p className="mt-2 text-soft">No photos were added.</p>}
          <div className={`mt-3 grid gap-3 ${r.files.length > 1 ? "sm:grid-cols-2" : ""}`}>
            {r.files.map((f) => <EvidencePhoto key={f.id} id={id} file={f} />)}
          </div>
        </article>
      ))}
    </section>
  );
}

function EvidencePhoto({ id, file }: { id: string; file: Reports["reports"][number]["files"][number] }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made: string | null = null, live = true;
    api.evidence(id, file.id).then((b) => { if (live) setUrl(made = URL.createObjectURL(b)); }, () => { if (live) setFailed(true); });
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [id, file.id]);
  const place = !file.has_location ? "no location given" : file.lat != null && file.lon != null ? `at ${file.lat.toFixed(5)}, ${file.lon.toFixed(5)}` : "location given";
  return (
    <figure>
      {failed && <p className="text-soft">This photo could not be loaded.</p>}
      {url && <a href={url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-xl bg-road-tint"><img src={url} alt="Photo from the department" className="max-h-80 w-full object-contain" /></a>}
      <figcaption className="mt-1 text-xs text-soft">{file.taken_at ? `Taken ${when(file.taken_at)}` : "No time given"}, {place}</figcaption>
    </figure>
  );
}
