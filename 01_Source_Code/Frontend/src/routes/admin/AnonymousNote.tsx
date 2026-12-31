import { useState, type FormEvent } from "react";
import { ApiError, api } from "../../api/client";

/** The citizen chose to stay anonymous: a department sees who they are only after asking, with a reason they can read. */
export function AnonymousNote({ id, asked, onShown }: { id: string; asked: boolean; onShown: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (asked) return <p className="mt-4 rounded-xl bg-marigold-tint p-4">This citizen is anonymous. You asked for their details, so you see them. Other departments do not.</p>;
  async function ask(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { await api.requestDetails(id, reason.trim()); onShown(); } catch (err) { setError(err instanceof ApiError ? err.message : "The request was not sent. Try again."); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={(e) => void ask(e)} className="mt-4 rounded-xl bg-marigold-tint p-4">
      <p className="font-semibold">This citizen chose to stay anonymous</p>
      <p className="mt-1">Name, number and exact location are hidden. If you need them, say why. The citizen is told, and your reason is kept on record.</p>
      <label className="mt-3 block font-medium">Why you need the details
        <input className="field mt-1" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <button type="submit" className="btn btn-primary mt-3" disabled={busy || reason.trim().length < 5}>Request the details</button>
      {error && <p role="alert" className="mt-3 font-medium text-red-600">{error}</p>}
    </form>
  );
}
