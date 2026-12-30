import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as Pointer, type ReactNode } from "react";
import { LINE_H, drawn, look, viewer, type Arc, type Body, type Placed, type See, type Sky, type Tie } from "../utils/orbits";
import type { Space } from "./space";

export interface PlanetView {
  /** Number of its look in LOOKS. */ look: number; testId: string; /** What stands under it, and how many lines that is. */ text: ReactNode; rows: number;
  /** With a label it is a button for everybody; without one the picture as a whole is described. */ label?: string;
  onPick?: () => void; picked?: boolean; dim?: boolean; /** A mark on the planet. */ badge?: ReactNode; /** A coloured ring that asks for attention. */ alarm?: boolean;
}
export interface TieView { arc: Arc<Tie>; color: string; line: "solid" | "dashed" | "dotted"; dash?: string; testId: string; label?: string; sign?: string; onPick?: () => void; dim?: boolean }

const ZOOM = [1, 1.3, 1.7, 2.2];
const plain = window.matchMedia?.("(prefers-reduced-motion: reduce)");
const round = "grid h-11 min-w-11 place-items-center rounded-full border border-white/25 bg-black/55 px-3 text-sm font-semibold text-white hover:border-white/60 disabled:opacity-40";
const press = (fn?: () => void) => fn && ((e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } });

/** A sun with planets on orbits in all three axes, for the map of departments and for one case. The 3D picture lies
 *  underneath; names, signs and buttons are ordinary HTML above it and follow it. Without 3D the same picture stands still. */
export function SpaceView({ map, room, onRoom, planets, ties, label, describe = false, focus = null, zoomable = false, caption }: {
  map: Sky & { placed: Placed<Body>[] }; /** Width there is, 0 until it is known. */ room: number; onRoom: (width: number) => void;
  planets: Map<string, PlanetView>; ties: TieView[]; label: string; /** The label says everything: one image, nothing to press in it with the keyboard. */ describe?: boolean;
  /** The planet to turn to the front. */ focus?: string | null; zoomable?: boolean; caption: string;
}) {
  const view = useRef<HTMLDivElement | null>(null), stage = useRef<HTMLDivElement | null>(null), canvas = useRef<HTMLCanvasElement | null>(null);
  const space = useRef<Space | null>(null), sync = useRef<(see: See) => void>(() => {}), dragged = useRef(false), last = useRef<See | null>(null), tell = useRef(onRoom);
  tell.current = onRoom;
  const [level, setLevel] = useState(0);
  const [ready, setReady] = useState(false);
  const [turned, setTurned] = useState(false);

  useEffect(() => {
    const v = view.current;
    if (!v || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => tell.current(Math.floor(v.clientWidth)));
    watch.observe(v);
    return () => watch.disconnect();
  }, []);

  const shape = JSON.stringify([map.width, map.height, map.placed.map((p) => [p.body.id, p.at, p.r, planets.get(p.body.id)!.look])]);  // the scene is built again only when a place changes
  const lines = JSON.stringify(ties.map((x) => [x.arc.tie.id, x.arc.a, x.arc.b, x.arc.q, x.color, x.line]));
  const k = ZOOM[level] * (room ? Math.min(1, Math.max(0.88, room / map.width)) : 1);  // pixels on the screen for one unit
  const home = useMemo(() => viewer(map), [shape]);  // eslint-disable-line react-hooks/exhaustive-deps

  // what lies above the picture follows it: called for every frame in which the picture moved
  sync.current = (see) => {
    const root = stage.current;
    if (!root) return;
    const names: { l: number; r: number; t: number; b: number }[] = [], sun = see([0, 0, 0]);
    const all = map.placed.map((p) => ({ p, v: see(p.at) })).sort((a, b) => b.v.z - a.v.z);
    all.forEach(({ p, v }, i) => {
      const el = root.querySelector<HTMLElement>(`[data-planet="${CSS.escape(p.body.id)}"]`);
      if (!el) return;
      const r = p.r * v.s * k, x = v.x * k, y = v.y * k, rows = planets.get(p.body.id)!.rows;
      el.style.transform = `translate(${x.toFixed(1)}px, ${(y - r).toFixed(1)}px)`;
      el.style.setProperty("--d", `${(r * 2).toFixed(1)}px`);
      el.style.zIndex = String(all.length - i);
      const name = { l: x - 56, r: x + 56, t: y + r + 6, b: y + r + rows * LINE_H }, hidden = v.z < sun.z - map.sunR && Math.hypot(v.x - sun.x, v.y - sun.y) < map.sunR * sun.s * 0.9;
      const covered = hidden || names.some((q) => name.l < q.r && q.l < name.r && name.t < q.b - 3 && q.t < name.b - 3);  // turned so that a nearer name lies on it
      el.style.setProperty("--name", covered ? "0.12" : v.z < -200 ? "0.86" : "1");
      if (!covered) names.push(name);
    });
    for (const { arc } of ties) {
      const g = root.querySelector(`[data-tie="${CSS.escape(arc.tie.id)}"]`), sign = root.querySelector(`[data-sign="${CSS.escape(arc.tie.id)}"]`), d = drawn(arc, see);
      g?.querySelectorAll("path").forEach((p) => p.setAttribute("d", d.path));
      g?.querySelectorAll("polygon").forEach((p, i) => p.setAttribute("points", d.heads[i]));
      sign?.setAttribute("transform", `translate(${d.sign.x.toFixed(1)} ${d.sign.y.toFixed(1)})`);
    }
  };
  useEffect(() => { sync.current(last.current ?? home); });

  useEffect(() => {
    if (!canvas.current || !room || !("WebGL2RenderingContext" in window)) return;
    let gone = false;
    const el = canvas.current;
    import("./space").then(({ openSpace }) => {
      if (gone) return;
      space.current = openSpace(el, map, map.placed.map((p) => ({ id: p.body.id, at: p.at, r: p.r, look: look(planets.get(p.body.id)!.look) })), !!plain?.matches, (see) => { last.current = see; sync.current(see); });
      space.current.resize(map.width * k, map.height * k);
      setReady(true);
    }).catch(() => setReady(false));  // no 3D here: the plain planets stay
    return () => { gone = true; space.current?.dispose(); space.current = null; last.current = null; setReady(false); setTurned(false); };
  }, [shape, room > 0]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { space.current?.resize(map.width * k, map.height * k); }, [k]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { space.current?.links(ties); }, [lines, ready]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const v = view.current; if (v) v.scrollLeft = (v.scrollWidth - v.clientWidth) / 2; }, [k, map.width]);  // a narrow screen starts at the sun

  const lit = JSON.stringify([[...planets].filter(([, p]) => !p.dim).map(([id]) => id), ties.filter((x) => !x.dim).map((x) => x.arc.tie.id)]);
  useEffect(() => {
    const [a, b] = JSON.parse(lit) as [string[], string[]];
    space.current?.light(a.length < planets.size ? new Set(a) : null, b.length < ties.length ? new Set(b) : null);
  }, [lit, lines, ready]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const p = focus === null ? undefined : map.placed.find((x) => x.body.id === focus);
    space.current?.focus(p && level === 0 && map.width * k <= room + 1 ? p.at : null);
  }, [focus, ready]);  // eslint-disable-line react-hooks/exhaustive-deps

  const drag = (e: Pointer) => {  // a mouse turns the system; a finger scrolls the page as always
    if (e.pointerType !== "mouse" || e.button !== 0 || !space.current) return;
    let x = e.clientX, y = e.clientY, on = false;
    dragged.current = false;
    const move = (m: PointerEvent) => {
      if (!on && Math.hypot(m.clientX - x, m.clientY - y) < 5) return;
      if (!on) { on = dragged.current = true; setTurned(true); }
      space.current?.turn(m.clientX - x, m.clientY - y); x = m.clientX; y = m.clientY;
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const step = (dx: number) => { space.current?.turn(dx, 0); setTurned(true); };
  const sun = home([0, 0, 0]);

  return (
    <div className="on-dark relative text-white">
      <div ref={view} className="overflow-x-auto overflow-y-hidden overscroll-x-contain">
        <div ref={stage} role={describe ? "img" : "group"} aria-label={label} className={`space-stage relative isolate mx-auto overflow-hidden select-none ${ready ? "cursor-grab active:cursor-grabbing" : ""}`} style={{ width: map.width * k, height: map.height * k }}
          onPointerDown={drag} onPointerEnter={() => space.current?.calm(true)} onPointerLeave={() => space.current?.calm(false)} onFocus={() => space.current?.calm(true)} onBlur={() => space.current?.calm(false)}
          onDragStart={(e) => e.preventDefault()} onClickCapture={(e) => { if (dragged.current) { e.stopPropagation(); dragged.current = false; } }}>
          <canvas ref={canvas} aria-hidden="true" className={`absolute inset-0 size-full transition-opacity duration-700 ${ready ? "opacity-100" : "opacity-0"}`} />
          {!ready && <span aria-hidden="true" className="plain-sun absolute rounded-full" style={{ width: map.sunR * 2 * k, height: map.sunR * 2 * k, left: (sun.x - map.sunR) * k, top: (sun.y - map.sunR) * k }} />}
          <svg viewBox={`0 0 ${map.width} ${map.height}`} className="absolute inset-0 size-full">
            {ties.map((x) => {
              const d = drawn(x.arc, home), id = x.arc.tie.id;
              return (
                <g key={id} data-tie={id} data-testid={x.testId} {...(x.label ? { role: "button", tabIndex: 0, "aria-label": x.label } : {})} onClick={x.onPick} onKeyDown={press(x.onPick)}
                  className={x.onPick && "cursor-pointer"} opacity={x.dim ? 0.12 : 1}>
                  <path d={d.path} fill="none" stroke="transparent" strokeWidth={22} />
                  {!ready && <path d={d.path} fill="none" stroke={x.color} strokeWidth={x.arc.width * 2} strokeDasharray={x.dash} strokeLinecap={x.dash ? "round" : undefined} />}
                  {!ready && d.heads.map((h) => <polygon key={h} points={h} fill={x.color} />)}
                </g>
              );
            })}
          </svg>
          {map.placed.map(({ body: { id }, r, x, y, shown }) => {
            const p = planets.get(id)!, l = look(p.look), Box = p.label ? "button" : "div";
            return (
              <Box key={id} {...(p.label ? { type: "button" as const, "aria-label": p.label } : {})} data-planet={id} data-testid={p.testId} data-size={r} onClick={p.onPick}
                className={`planet absolute top-0 -left-16 w-32 text-center ${p.onPick ? "cursor-pointer" : ""} ${p.dim ? "opacity-35" : ""}`}
                style={{ transform: `translate(${x * k}px, ${(y - shown) * k}px)`, "--d": `${shown * 2 * k}px` } as CSSProperties}>
                <span className={`planet-body relative block rounded-full ${p.alarm ? "outline-3 outline-offset-[6px] outline-[#ff8a7d]" : p.picked ? "outline-2 outline-offset-[6px] outline-white" : ""}`}>
                  {!ready && <span data-testid="plain-planet" className="absolute inset-0 rounded-full" style={{ background: `radial-gradient(circle at 34% 34%, ${l.c}, ${l.a} 42%, ${l.b} 62%, #07070b 98%)` }} />}
                  {p.badge && <span className="absolute -right-1 -bottom-1">{p.badge}</span>}
                </span>
                <span className="planet-name mt-1.5 block text-[0.9375rem] font-semibold" style={{ lineHeight: `${LINE_H}px` }}>{p.text}</span>
              </Box>
            );
          })}
          <svg viewBox={`0 0 ${map.width} ${map.height}`} aria-hidden="true" className="pointer-events-none absolute inset-0 z-40 size-full">
            {ties.filter((x) => x.sign).map((x) => {  /* the sign of a link, above everything, is its largest target */
              const { sign } = drawn(x.arc, home);
              return (
                <g key={x.arc.tie.id} data-sign={x.arc.tie.id} transform={`translate(${sign.x} ${sign.y})`} onClick={x.onPick} className="pointer-events-auto cursor-pointer" opacity={x.dim ? 0.12 : 1}>
                  <circle r={20} fill="transparent" />
                  <rect x={-17} y={-11} width={34} height={22} rx={11} fill="#0b0a0c" stroke={x.color} strokeWidth={1.5} />
                  <text y={5} textAnchor="middle" fontSize={13} fontWeight={700} fill="#fff">{x.sign}</text>
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-6 pb-4">
        <p className="text-xs text-[#c9beb2]">{caption}{ready && " Drag with the mouse to turn it."}</p>
        <div role="group" aria-label="View" className="flex flex-wrap gap-2">
          {turned && <button type="button" className={round} onClick={() => { space.current?.reset(); setTurned(false); }}>Reset view</button>}
          {ready && <><button type="button" className={round} onClick={() => step(-110)}>Turn left</button><button type="button" className={round} onClick={() => step(110)}>Turn right</button></>}
          {zoomable && <>
            <button type="button" aria-label="Zoom out" disabled={level === 0} onClick={() => setLevel((z) => z - 1)} className={round}>−</button>
            <button type="button" aria-label="Zoom in" disabled={level === ZOOM.length - 1} onClick={() => setLevel((z) => z + 1)} className={round}>+</button>
          </>}
        </div>
      </div>
    </div>
  );
}
