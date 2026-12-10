import { useEffect, useMemo, useState } from "react";
import { api, type GraphData, type GraphEdge, type GraphNode, type RootCauseRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { FcawBars } from "../../components/FcawBars";

const W = 820;
const H = 520;

const KIND_COLOR: Record<GraphNode["kind"], string> = {
  complaint: "#4f46e5",
  incident: "#0284c7",
  asset: "#d97706",
  location: "#059669",
  department: "#7c3aed",
};

const KIND_LABEL: Record<GraphNode["kind"], string> = {
  complaint: "Complaint",
  incident: "Incident",
  asset: "Asset",
  location: "Locality",
  department: "Department",
};

interface Pos { x: number; y: number; vx: number; vy: number }

function runForceLayout(nodes: GraphNode[], edges: GraphEdge[]): Record<string, { x: number; y: number }> {
  const pos: Record<string, Pos> = {};
  const bandX: Record<GraphNode["kind"], number> = {
    complaint: 95, incident: 235, asset: 410, location: 590, department: 735,
  };
  const byKind: Record<string, number> = {};
  nodes.forEach((n, i) => {
    const idx = (byKind[n.kind] = (byKind[n.kind] ?? 0) + 1);
    const angle = (i * 2.39996) % (Math.PI * 2);
    pos[n.id] = {
      x: bandX[n.kind] + Math.cos(angle) * 32,
      y: 55 + ((idx * 63) % (H - 110)),
      vx: 0, vy: 0,
    };
  });

  const ids = nodes.map((n) => n.id);
  for (let step = 0; step < 90; step++) {
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = pos[ids[i]];
        const b = pos[ids[j]];
        const dx = b.x - a.x || 0.5;
        const dy = b.y - a.y || 0.5;
        const d2 = Math.max(36, dx * dx + dy * dy);
        const rep = 900 / d2;
        const dist = Math.sqrt(d2);
        const fx = (dx / dist) * rep;
        const fy = (dy / dist) * rep;
        a.vx -= fx; a.vy -= fy;
        b.vx += fx; b.vy += fy;
      }
    }
    for (const e of edges) {
      const a = pos[e.source];
      const b = pos[e.target];
      if (!a || !b) continue;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      const f = (dist - 88) * 0.045;
      const fx = (dx / dist) * f;
      const fy = (dy / dist) * f;
      a.vx += fx; a.vy += fy;
      b.vx -= fx; b.vy -= fy;
    }
    for (const n of nodes) {
      const p = pos[n.id];
      p.vx += (bandX[n.kind] - p.x) * 0.035;
      p.vy += (H / 2 - p.y) * 0.012;
      p.vx *= 0.72;
      p.vy *= 0.72;
      p.x = Math.max(36, Math.min(W - 36, p.x + p.vx));
      p.y = Math.max(36, Math.min(H - 36, p.y + p.vy));
    }
  }
  return Object.fromEntries(Object.entries(pos).map(([k, p]) => [k, { x: p.x, y: p.y }]));
}

export function RootCauses() {
  const [graph, setGraph] = useState<GraphData | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [brief, setBrief] = useState<{ id: string; text: string } | null>(null);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    api.graph().then((g) => {
      setGraph(g);
      if (g.root_causes.length > 0) {
        const firstId = g.root_causes[0].id;
        setSelectedId(firstId);
        void api.rootCauseBrief(firstId).then((b) => setBrief({ id: firstId, text: b.brief })).catch(() => {});
      }
    }).catch(() => {});
  }, []);

  async function selectAsset(id: string) {
    setSelectedId(id);
    setBrief(null);
    try {
      const b = await api.rootCauseBrief(id);
      setBrief({ id, text: b.brief });
    } catch {
      setBrief(null);
    }
  }

  const rows: RootCauseRow[] = graph?.root_causes ?? [];
  const selectedRc = rows.find((r) => r.id === selectedId) ?? rows[0] ?? null;

  const { viewNodes, viewEdges } = useMemo(() => {
    if (!graph) return { viewNodes: [] as GraphNode[], viewEdges: [] as GraphEdge[] };
    if (showAll || graph.nodes.length <= 45) {
      return { viewNodes: graph.nodes, viewEdges: graph.edges };
    }
    const topAssetIds = new Set(graph.root_causes.slice(0, 4).map((r) => r.id));
    const keep = new Set<string>(topAssetIds);
    // Include 1-2 hop neighbours of top assets
    for (let pass = 0; pass < 2; pass++) {
      for (const e of graph.edges) {
        if (keep.has(e.target)) keep.add(e.source);
        if (keep.has(e.source)) keep.add(e.target);
      }
    }
    return {
      viewNodes: graph.nodes.filter((n) => keep.has(n.id)),
      viewEdges: graph.edges.filter((e) => keep.has(e.source) && keep.has(e.target)),
    };
  }, [graph, showAll]);

  const positions = useMemo(() => runForceLayout(viewNodes, viewEdges), [viewNodes, viewEdges]);
  const sensitiveSet = useMemo(
    () => new Set((graph?.nodes ?? []).filter((n) => n.kind === "complaint" && n.sensitive).map((n) => n.id)),
    [graph],
  );

  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-bold text-indigo-950">Grievance Dependency Graph & Root Causes</h2>
          <RecBadge text="recommendation" />
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {(Object.keys(KIND_COLOR) as GraphNode["kind"][]).map((k) => (
            <span key={k} className="flex items-center gap-1 text-slate-700">
              <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: KIND_COLOR[k] }} />
              {KIND_LABEL[k]}
            </span>
          ))}
          <span className="text-slate-500">· Size = affected citizens · 🔒 = sensitive</span>
          {graph && graph.nodes.length > 45 && (
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              className="rounded border border-stone-300 bg-stone-50 px-2 py-0.5 font-medium text-indigo-950 hover:bg-stone-100"
            >
              {showAll ? "Focus top clusters" : `Show all (${graph.nodes.length} nodes)`}
            </button>
          )}
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="rounded-xl border border-stone-200 bg-white p-4 text-xs text-slate-500 shadow-sm">
          No recurring asset clusters yet.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-8">
            <div className="overflow-hidden rounded-xl border border-stone-200 bg-white p-2 shadow-sm">
              <svg
                viewBox={`0 0 ${W} ${H}`}
                role="img"
                aria-label="Grievance dependency force graph"
                className="h-[460px] w-full rounded-lg bg-slate-50"
              >
                <defs>
                  <style>{`
                    @keyframes graphIn { from { opacity: 0; } to { opacity: 1; } }
                    .graph-node { opacity: 0; animation: graphIn 420ms ease-out forwards; }
                  `}</style>
                  <marker id="arrow" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
                  </marker>
                </defs>
                {viewEdges.map((e, i) => {
                  const a = positions[e.source];
                  const b = positions[e.target];
                  if (!a || !b) return null;
                  const hi = selectedRc && (e.source === selectedRc.id || e.target === selectedRc.id);
                  return (
                    <line
                      key={`${e.source}-${e.target}-${i}`}
                      x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                      stroke={hi ? "#d97706" : "#cbd5e1"}
                      strokeWidth={hi ? 1.8 : 1}
                      strokeOpacity={hi ? 0.9 : 0.7}
                      markerEnd="url(#arrow)"
                    />
                  );
                })}
                {viewNodes.map((n) => {
                  const p = positions[n.id];
                  if (!p) return null;
                  const baseR = n.kind === "asset"
                    ? Math.min(32, 10 + Math.sqrt(Math.max(1, n.affected_citizens)) * 5.2)
                    : Math.min(22, 6 + Math.sqrt(Math.max(1, n.affected_citizens)) * 3.5);
                  const r = baseR;
                  const isAsset = n.kind === "asset";
                  const selected = selectedRc?.id === n.id;
                  const fill = n.sensitive ? "#dc2626" : KIND_COLOR[n.kind];
                  const delayMs = ({ complaint: 60, incident: 180, asset: 300, location: 420, department: 520 } as const)[n.kind];
                  return (
                    <g
                      key={n.id}
                      transform={`translate(${p.x},${p.y})`}
                      onClick={() => isAsset && void selectAsset(n.id)}
                      data-testid={`graph-node-${n.kind}`}
                      data-node-id={n.id}
                      data-sensitive={n.sensitive ? "true" : "false"}
                      style={{ animationDelay: `${delayMs}ms` }}
                      className={`graph-node ${isAsset ? "cursor-pointer" : ""}`}
                    >
                      <circle
                        r={r}
                        fill={fill}
                        fillOpacity={selected ? 1 : 0.88}
                        stroke={selected ? "#1e1b4b" : "#ffffff"}
                        strokeWidth={selected ? 3 : 1.5}
                      />
                      {n.sensitive ? (
                        <g aria-label="Locked sensitive case">
                          <rect x={-4.5} y={-1} width={9} height={7} rx={1.2} fill="#ffffff" />
                          <path d="M -2.5 -1 V -3.5 A 2.5 2.5 0 0 1 2.5 -3.5 V -1" fill="none" stroke="#ffffff" strokeWidth={1.4} />
                        </g>
                      ) : (n.kind === "asset" || n.kind === "department" || n.kind === "incident" || selected) && n.label ? (
                        <text
                          y={r + 12}
                          textAnchor="middle"
                          fontSize={isAsset ? 11 : 9}
                          fontWeight={isAsset ? 700 : 500}
                          fill="#0f172a"
                        >
                          {n.label.length > 26 ? `${n.label.slice(0, 24)}…` : n.label}
                        </text>
                      ) : null}
                    </g>
                  );
                })}
              </svg>
            </div>

            <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Ranked Asset Clusters (click to inspect)
              </div>
              <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {rows.slice(0, 6).map((r) => (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => void selectAsset(r.id)}
                      className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left text-xs transition ${
                        selectedRc?.id === r.id ? "border-amber-500 bg-amber-50 font-semibold" : "border-stone-200 hover:bg-stone-50"
                      }`}
                    >
                      <span className="truncate">{r.asset_or_location}</span>
                      <span className="ml-2 shrink-0 text-slate-600">
                        {r.fcaw.score.toFixed(2)} ({r.fcaw.tier}) · {r.distinct_citizens} citizens
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="rounded-xl border border-stone-200 border-t-4 border-t-amber-500 bg-white p-3 shadow-sm lg:col-span-4">
            {selectedRc ? (
              <div className="space-y-3" data-testid="asset-side-panel">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-indigo-950">{selectedRc.asset_or_location}</h3>
                    <RecBadge text="recommendation" />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    Criticality: <strong>{selectedRc.fcaw.score.toFixed(2)}</strong> ({selectedRc.fcaw.tier}) ·{" "}
                    {selectedRc.distinct_citizens} distinct citizens · Recurrence {selectedRc.recurrence}
                  </p>
                  <p className="text-xs text-slate-500">
                    Departments: {selectedRc.departments_involved.join(", ") || "—"}
                  </p>
                </div>

                <FcawBars title="FCAW root_cause" result={selectedRc.fcaw} />

                <div>
                  <div className="mb-1 text-xs font-semibold text-slate-700">Linked Cases ({selectedRc.case_ids.length})</div>
                  <div className="flex flex-wrap gap-1">
                    {selectedRc.case_ids.map((cid) => (
                      <span key={cid} className="rounded bg-stone-100 px-1.5 py-0.5 text-[11px] font-mono text-slate-800">
                        {sensitiveSet.has(cid) ? "🔒" : cid}
                      </span>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="mb-1 flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-700">Permanent-fix brief</span>
                    <button
                      type="button"
                      onClick={() => void selectAsset(selectedRc.id)}
                      className="rounded border border-stone-200 bg-stone-50 px-2 py-0.5 text-[11px] hover:bg-stone-100"
                    >
                      Refresh brief
                    </button>
                  </div>
                  {brief && brief.id === selectedRc.id ? (
                    <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-lg border border-stone-200 bg-slate-50 p-2 text-[11px] text-slate-800">
                      {brief.text}
                    </pre>
                  ) : (
                    <p className="text-xs text-slate-400">Loading brief…</p>
                  )}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
