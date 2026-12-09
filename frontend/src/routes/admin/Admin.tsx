import { useState } from "react";
import { userId } from "../../api/client";
import { Alerts } from "./Alerts";
import { CaseDetail } from "./CaseDetail";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { Queue } from "./Queue";
import { ReviewQueue } from "./ReviewQueue";
import { Workload } from "./Workload";

export function Admin() {
  const [user, setUser] = useState(userId.get());
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="space-y-4 p-4">
      <label className="block text-sm">Officer user ID (demo auth, sent as X-User-Id):
        <input className="ml-2 rounded border p-1" value={user} onChange={(e) => { setUser(e.target.value); userId.set(e.target.value); }} />
      </label>
      {open && <CaseDetail id={open} onClose={() => setOpen(null)} />}
      <Queue onOpen={setOpen} />
      <div className="grid gap-4 md:grid-cols-2"><ReviewQueue /><div className="space-y-4"><Ledger /><Workload /></div></div>
      <div className="grid gap-4 md:grid-cols-2"><Alerts /><Incidents /></div>
    </div>
  );
}
