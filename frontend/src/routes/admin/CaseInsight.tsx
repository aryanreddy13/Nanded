import { useEffect, useState } from "react";
import { api, type CaseMessage, type Precedent } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { sentence } from "./ui";

/** Loads one case's extra detail; an answer for a case the officer has already left is dropped. */
function useCase<T>(id: string, version: number, fetcher: (id: string) => Promise<T>): { data: T | null; failed: boolean } {
  const [state, setState] = useState<{ data: T | null; failed: boolean }>({ data: null, failed: false });
  useEffect(() => {
    let live = true;
    setState({ data: null, failed: false });
    fetcher(id).then((data) => live && setState({ data, failed: false }), () => live && setState({ data: null, failed: true }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, version]);
  return state;
}

export function CasePhotos({ id }: { id: string }) {
  const [items, setItems] = useState<{ url: string; meta: { lat?: number | null; lon?: number | null; accuracy_m?: number | null; captured_at?: string | null } }[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    let made: string[] = [];
    setItems(null);
    setFailed(false);
    api.casePhotos(id).then(async (all) => {
      const files = await Promise.all(all.map((p) => api.casePhoto(id, p.id)));
      if (!live) return;
      made = files.map((f) => URL.createObjectURL(f));
      setItems(made.map((url, idx) => ({ url, meta: all[idx] })));
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; made.forEach((u) => URL.revokeObjectURL(u)); };
  }, [id]);
  if (failed) return <p className="mt-5 text-soft">The citizen's photos could not be loaded.</p>;
  if (!items) return null;
  if (!items.length) return <p className="mt-5 text-soft">No photo is stored with this complaint.</p>;
  return (
    <figure className="mt-5">
      <div className={items.length > 1 ? "grid gap-3 sm:grid-cols-2" : ""}>
        {items.map(({ url, meta }, i) => (
          <div key={url} className="overflow-hidden rounded-xl bg-road-tint">
            <a href={url} target="_blank" rel="noreferrer" className="block">
              <img src={url} alt={`Photo ${i + 1} from the citizen`} className="max-h-96 w-full object-contain" />
            </a>
            {(meta.captured_at || (meta.lat != null && meta.lon != null)) && (
              <p className="px-3 py-1.5 text-xs text-soft">
                {[
                  meta.captured_at && `Captured ${new Date(meta.captured_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`,
                  meta.lat != null && meta.lon != null && `GPS ${meta.lat.toFixed(5)}, ${meta.lon.toFixed(5)}${meta.accuracy_m != null ? ` (±${Math.round(meta.accuracy_m)} m)` : ""}`,
                ].filter(Boolean).join(" · ")}
              </p>
            )}
          </div>
        ))}
      </div>
      <figcaption className="mt-1.5 text-xs text-soft">Sent by the citizen. Open a photo to see it full size.</figcaption>
    </figure>
  );
}

export function Precedents({ id }: { id: string }) {
  const { data, failed } = useCase<Precedent[]>(id, 0, api.precedents);
  if (failed) return <p className="border-t border-line py-5 text-soft">Similar past cases could not be loaded.</p>;
  if (!data?.length) return null;
  return (
    <section className="border-t border-line py-5">
      <h3 className="text-base font-bold">Similar past cases<RecBadge text="recommendation" /></h3>
      <ol className="mt-3 space-y-4">
        {data.map((p) => (
          <li key={p.id}>
            <p className="font-medium">{p.complaint}</p>
            {p.resolution && <p className="mt-0.5">{p.resolution}</p>}
            <p className="mt-0.5 text-xs text-soft">
              {[`${Math.round(p.similarity * 100)}% similar`, p.id, p.taluka, p.outcome, p.resolution_days != null && `${p.resolution_days} days`,
                p.citizen_feedback && `citizen: ${p.citizen_feedback.toLowerCase()}`].filter(Boolean).join(", ")}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}

const CHANNEL: Record<string, string> = { whatsapp: "WhatsApp", sms: "SMS", ivr: "Call", email: "Email", webhook: "Webhook" };

export function CaseMessages({ id, version = 0 }: { id: string; version?: number }) {
  const { data, failed } = useCase<CaseMessage[]>(id, version, api.caseMessages);
  if (failed) return <p className="border-t border-line py-5 text-soft">Messages could not be loaded.</p>;
  if (!data?.length) return null;
  return (
    <details className="border-t border-line py-5">
      <summary className="cursor-pointer text-base font-bold">Updates and work orders sent ({data.length} {data.length === 1 ? "message" : "messages"})</summary>
      <p className="mt-2 text-soft">Demo channels: recorded here, never sent to a real address.</p>
      <ul className="mt-3 space-y-3">
        {data.map((m) => (
          <li key={m.id}>
            <p className="text-xs text-soft">
              {new Date(m.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}, {CHANNEL[m.channel] ?? sentence(m.channel)} to {m.to}
              {m.delivered ? ", delivered (mock)" : m.failed ? "" : ", pending"}
              {!m.delivered && m.failed && (
                <span className="font-semibold text-red-600">
                  {`, delivery failed (${m.attempts ?? 3}/3)`}{m.last_error ? `: ${m.last_error}` : ""}
                </span>
              )}
            </p>
            {m.channel === "webhook"
              ? <code className="mt-1 block rounded-lg bg-road-tint p-3 text-xs break-words whitespace-pre-wrap">{m.body}</code>
              : <p className="mt-0.5">{m.body}</p>}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function TraceLink({ id }: { id: string }) {
  const { data } = useCase<{ url: string | null }>(id, 0, api.traceUrl);
  if (!data?.url?.startsWith("http")) return null;
  return <p className="border-t border-line py-5"><a href={data.url} target="_blank" rel="noreferrer" className="link">Open the agent trace in Langfuse</a></p>;
}
