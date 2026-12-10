"""Generate docs/video/fcaw_explainer.html dynamically from config YAML, metrics, source code, and live FCAW API.

Usage:
  backend/.venv/Scripts/python scripts/gen_fcaw_explainer.py [--api http://127.0.0.1:8000] [--case NS-000053]
"""
import argparse
import html
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api.admin import _parse_calibration_md  # noqa: E402
from app.core.fcaw.profiles import load_profiles  # noqa: E402


def _fetch_json(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _slice_lines(rel_path: str, start: int, end: int, highlight_lines: set[int]) -> list[dict]:
    lines = (ROOT / rel_path).read_text(encoding="utf-8").splitlines()
    out = []
    for ln in range(start, min(end, len(lines)) + 1):
        out.append({"ln": ln, "text": lines[ln - 1], "hi": ln in highlight_lines})
    return out


def build_payload(api_base: str, case_id: str) -> dict:
    ill_p, ill_tiers = load_profiles(ROOT / "config" / "fcaw_profiles.yaml")
    cal_path = ROOT / "config" / "fcaw_profiles.calibrated.yaml"
    cal_p, _ = load_profiles(cal_path) if cal_path.exists() else (ill_p, ill_tiers)
    metrics = _parse_calibration_md(ROOT / "docs" / "metrics" / "calibration.md")
    metric_by_fn = {m["function"]: m for m in metrics}

    overview = _fetch_json(f"{api_base}/api/admin/fcaw/overview")
    case_ill = _fetch_json(f"{api_base}/api/admin/fcaw/case/{case_id}?profile=illustrative")
    case_cal = _fetch_json(f"{api_base}/api/admin/fcaw/case/{case_id}?profile=calibrated")

    functions_data = []
    for fn in ill_p.keys():
        m = metric_by_fn.get(fn)
        w_ill = ill_p[fn].weights
        w_cal = cal_p[fn].weights
        changed = any(abs(w_cal.get(k, 0.0) - v) > 0.004 for k, v in w_ill.items())
        if m and m["status"] == "adopted" and changed:
            tag = "calibrated (adopted)"
            tag_kind = "adopted"
            shown_weights = w_cal
        elif m and m["status"] == "rejected":
            tag = "illustrative (kept · guard rejected)"
            tag_kind = "rejected"
            shown_weights = w_ill
        else:
            tag = "illustrative (kept)"
            tag_kind = "kept"
            shown_weights = w_ill
        functions_data.append({
            "function": fn,
            "weights": shown_weights,
            "illustrative": w_ill,
            "calibrated": w_cal,
            "tag": tag,
            "tag_kind": tag_kind,
            "metric": m,
        })

    snippets = [
        {
            "file": "config/fcaw_profiles.yaml",
            "callout": "weights per function",
            "lines": _slice_lines("config/fcaw_profiles.yaml", 3, 11, {6, 7, 8, 9, 10, 11}),
        },
        {
            "file": "backend/app/core/fcaw/scorer.py",
            "callout": "missing signal -> renormalise",
            "lines": _slice_lines("backend/app/core/fcaw/scorer.py", 24, 36, {25, 26, 32, 33, 35}),
        },
        {
            "file": "backend/app/core/fcaw/signals.py",
            "callout": "compute once, reuse",
            "lines": _slice_lines("backend/app/core/fcaw/signals.py", 56, 71, {61, 63, 65, 70, 71}),
        },
        {
            "file": "backend/app/core/fcaw/calibrate.py",
            "callout": "calibrate only if it improves",
            "lines": _slice_lines("backend/app/core/fcaw/calibrate.py", 50, 59, {54, 55, 57, 58, 59}),
        },
    ]

    return {
        "api_base": api_base,
        "case_id": case_id,
        "formula": (overview or {}).get("formula", "S_f = sum(w_{f,i} * x_i), sum(w_{f,i}) = 1"),
        "tiers": ill_tiers.model_dump(),
        "functions": functions_data,
        "calibration_metrics": metrics,
        "case_illustrative": case_ill,
        "case_calibrated": case_cal,
        "snippets": snippets,
    }


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>FCAW Decision Core — Explainer Slides</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 1920px; height: 1080px; overflow: hidden; font-family: "Inter", "Segoe UI", system-ui, sans-serif; background: #f8fafc; color: #0f172a; }
  .deck { position: relative; width: 1920px; height: 1080px; }
  .slide {
    position: absolute; inset: 0; width: 1920px; height: 1080px; padding: 52px 68px 46px;
    display: none; flex-direction: column; justify-content: space-between;
    background: linear-gradient(155deg, #f8fafc 0%, #eef2ff 100%);
  }
  .slide.active { display: flex; }
  .slide.dark { background: linear-gradient(155deg, #0f172a 0%, #1e1b4b 100%); color: #f8fafc; }
  .topbar { display: flex; align-items: center; justify-content: space-between; border-bottom: 3px solid #e2e8f0; padding-bottom: 18px; }
  .slide.dark .topbar { border-color: #312e81; }
  .brand { display: flex; align-items: center; gap: 14px; font-size: 22px; font-weight: 800; color: #1e1b4b; }
  .slide.dark .brand { color: #fcd34d; }
  .dot { width: 14px; height: 14px; border-radius: 999px; background: #f59e0b; display: inline-block; }
  h1 { font-size: 46px; font-weight: 800; letter-spacing: -0.02em; color: #1e1b4b; }
  .slide.dark h1 { color: #ffffff; }
  .subtitle { font-size: 22px; color: #475569; margin-top: 6px; font-weight: 500; }
  .formula-pill {
    background: #1e1b4b; color: #fef3c7; padding: 12px 22px; border-radius: 14px;
    font-family: "Cascadia Code", "Consolas", monospace; font-size: 22px; font-weight: 700;
    border-left: 6px solid #f59e0b; box-shadow: 0 8px 24px rgba(30, 27, 75, 0.14); white-space: nowrap;
  }
  .weights-list { display: flex; flex-direction: column; gap: 13px; margin-top: 8px; }
  .fn-card {
    background: #ffffff; border: 1px solid #cbd5e1; border-left: 6px solid #312e81;
    border-radius: 14px; padding: 12px 22px; box-shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
  }
  .fn-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
  .fn-name { font-size: 23px; font-weight: 800; color: #1e1b4b; }
  .tag { font-size: 15px; font-weight: 700; padding: 3px 12px; border-radius: 999px; }
  .tag-adopted { background: #d1fae5; color: #065f46; border: 1px solid #6ee7b7; }
  .tag-rejected { background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }
  .tag-kept { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
  .bar-track {
    display: flex; width: 100%; height: 40px; border-radius: 9px; overflow: hidden;
    border: 1px solid #cbd5e1; transform-origin: left center;
    animation: growBar 700ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
  }
  @keyframes growBar { from { transform: scaleX(0.08); opacity: 0.4; } to { transform: scaleX(1); opacity: 1; } }
  .bar-seg {
    display: flex; align-items: center; justify-content: center; gap: 6px;
    color: #ffffff; font-size: 16px; font-weight: 700; padding: 0 8px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; border-right: 1px solid rgba(255,255,255,0.35);
  }
  .bar-seg:last-child { border-right: none; }
  .legend { display: flex; flex-wrap: wrap; gap: 14px; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 10px 18px; font-size: 15px; }
  .legend-item { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; color: #334155; }
  .swatch { width: 16px; height: 16px; border-radius: 4px; display: inline-block; }

  /* Slide 2 worked example */
  .grid-2 { display: grid; grid-template-columns: 1.45fr 1fr; gap: 28px; align-items: stretch; flex: 1; margin: 22px 0; }
  .panel { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 18px; padding: 26px 30px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06); display: flex; flex-direction: column; justify-content: space-between; }
  .panel-title { font-size: 26px; font-weight: 800; color: #1e1b4b; margin-bottom: 14px; display: flex; align-items: center; justify-content: space-between; }
  table.worked { width: 100%; border-collapse: collapse; font-size: 20px; }
  table.worked th { text-align: left; padding: 10px 12px; border-bottom: 2px solid #cbd5e1; color: #475569; font-size: 17px; text-transform: uppercase; letter-spacing: 0.04em; }
  table.worked td { padding: 14px 12px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
  table.worked tr.dropped td { color: #94a3b8; text-decoration: line-through; background: #f8fafc; }
  .contrib-bar-wrap { display: flex; align-items: center; gap: 12px; }
  .contrib-track { flex: 1; height: 16px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }
  .contrib-fill { height: 100%; background: #312e81; border-radius: 999px; animation: growBar 750ms ease-out forwards; transform-origin: left center; }
  .summary-box { margin-top: 18px; background: #fffbeb; border: 2px solid #f59e0b; border-radius: 14px; padding: 18px 24px; display: flex; align-items: center; justify-content: space-between; font-size: 23px; font-weight: 700; color: #1e1b4b; }
  .tier-badge { padding: 6px 16px; border-radius: 10px; font-size: 22px; font-weight: 800; color: #ffffff; background: #ea580c; }
  .footer-rule { background: #1e1b4b; color: #fef3c7; border-radius: 14px; padding: 14px 26px; font-size: 21px; font-weight: 700; display: flex; align-items: center; justify-content: space-between; }

  /* Slide 3 flow diagram */
  .flow-wrap { flex: 1; display: flex; align-items: center; justify-content: center; margin: 16px 0; }
  .flow-row { display: flex; align-items: stretch; gap: 16px; width: 100%; }
  .flow-box {
    flex: 1; background: #ffffff; border: 2px solid #cbd5e1; border-top: 8px solid #312e81;
    border-radius: 18px; padding: 24px 20px; box-shadow: 0 10px 26px rgba(30, 27, 75, 0.08);
    display: flex; flex-direction: column; justify-content: space-between; gap: 14px;
  }
  .flow-box.accent { border-top-color: #d97706; background: #fffbeb; border-color: #fcd34d; }
  .flow-step { font-size: 15px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em; color: #6366f1; }
  .flow-box.accent .flow-step { color: #b45309; }
  .flow-title { font-size: 27px; font-weight: 800; color: #1e1b4b; line-height: 1.2; }
  .flow-items { list-style: none; display: flex; flex-direction: column; gap: 8px; font-size: 18px; color: #334155; font-weight: 600; }
  .flow-items li { background: rgba(241, 245, 249, 0.9); padding: 7px 11px; border-radius: 8px; border-left: 4px solid #312e81; }
  .flow-box.accent .flow-items li { background: #ffffff; border-left-color: #d97706; }
  .arrow { display: flex; align-items: center; justify-content: center; font-size: 36px; font-weight: 900; color: #d97706; }

  /* Slide 4 code 2x2 v2 */
  .code-grid { flex: 1; display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; gap: 18px; margin-top: 16px; }
  .code-panel { background: #0f172a; border: 2px solid #334155; border-radius: 16px; overflow: hidden; display: flex; flex-direction: column; box-shadow: 0 10px 30px rgba(0,0,0,0.35); }
  .code-head { background: #1e293b; padding: 10px 16px; display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid #334155; }
  .code-file { font-family: "Cascadia Code", "Consolas", monospace; font-size: 18px; font-weight: 700; color: #fcd34d; }
  .code-callout { background: #f59e0b; color: #1e1b4b; padding: 3px 11px; border-radius: 999px; font-size: 14px; font-weight: 800; }
  .code-body { padding: 10px 14px; font-family: "Cascadia Code", "Consolas", monospace; font-size: 14px; line-height: 1.38; overflow: hidden; flex: 1; }
  .code-line { display: flex; gap: 10px; padding: 1px 6px; border-radius: 4px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .code-line.hi { background: rgba(245, 158, 11, 0.18); border-left: 3px solid #f59e0b; }
  .ln { color: #64748b; width: 32px; text-align: right; user-select: none; flex-shrink: 0; }
  .src { color: #e2e8f0; }

  .pager { font-size: 16px; font-weight: 700; color: #64748b; }
  .slide.dark .pager { color: #cbd5e1; }
</style>
</head>
<body>
<div class="deck" id="deck">
  <!-- SLIDE 1: 6-Function Weights -->
  <section class="slide active" data-slide="1">
    <div class="topbar">
      <div>
        <h1>One set of signals, different weights per decision</h1>
        <p class="subtitle">FCAW Decision Core · 6 functions fed from YAML config and held-out calibration metrics</p>
      </div>
      <div class="formula-pill" id="s1-formula">S_f = &Sigma; w_{f,i} &middot; x_i, &nbsp; &Sigma; w = 1</div>
    </div>
    <div class="weights-list" id="s1-bars"></div>
    <div class="legend" id="s1-legend"></div>
  </section>

  <!-- SLIDE 2: Worked Example -->
  <section class="slide" data-slide="2">
    <div class="topbar">
      <div>
        <h1 id="s2-title">How one decision is scored</h1>
        <p class="subtitle" id="s2-sub">Live suspicious-closure case from FCAW API</p>
      </div>
      <div class="formula-pill">Tier thresholds: Medium &ge; 0.35 &middot; High &ge; 0.60 &middot; Critical &ge; 0.80</div>
    </div>
    <div class="grid-2">
      <div class="panel">
        <div>
          <div class="panel-title">
            <span id="s2-fn-title">closure_risk on NS-000053</span>
            <span class="tag tag-rejected">RULE-8: internal scrutiny signal withheld</span>
          </div>
          <table class="worked" id="s2-table">
            <thead>
              <tr><th>Signal</th><th>Value x_i</th><th>Weight w_i</th><th>Contribution w &middot; x</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
        <div class="summary-box" id="s2-summary"></div>
      </div>
      <div class="panel">
        <div>
          <div class="panel-title">
            <span id="s2-renorm-title">Missing signal &rarr; renormalised</span>
            <span class="tag tag-kept" id="s2-renorm-case">delay_risk on NS-000053</span>
          </div>
          <p style="font-size:19px; color:#475569; margin-bottom:14px;">
            When a signal has no evidence, FCAW drops it and rescales remaining weights to sum to 1 (no score penalty).
          </p>
          <table class="worked" id="s2-renorm-table">
            <thead>
              <tr><th>Signal</th><th>Prior w</th><th>Renorm w'</th><th>Contribution</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
        <div style="background:#f1f5f9; border-radius:12px; padding:14px 18px; font-size:18px; color:#334155; font-weight:600;">
          Note: <strong>no evidence &rarr; dropped, weights renormalised</strong> (distinct from evidence that disagrees, which scores 0).
        </div>
      </div>
    </div>
    <div class="footer-rule">
      <span>label: recommendation &middot; hard policy rules sit above every score</span>
      <span id="s2-note" style="font-size:17px; font-weight:500; color:#e2e8f0;">Live API + config/fcaw_profiles.yaml</span>
    </div>
  </section>

  <!-- SLIDE 3: Architecture Flow -->
  <section class="slide" data-slide="3">
    <div class="topbar">
      <div>
        <h1>FCAW Decision Pipeline</h1>
        <p class="subtitle">Compute once per case, score uniformly, enforce deterministic policy guard above every AI score</p>
      </div>
      <div class="formula-pill">Compute once &rarr; 6 decisions &rarr; ledger</div>
    </div>
    <div class="flow-wrap">
      <div class="flow-row">
        <div class="flow-box">
          <div class="flow-step">1 &middot; Input</div>
          <div class="flow-title">Case</div>
          <ul class="flow-items">
            <li>Intake (mr / hi / en)</li>
            <li>EXIF GPS &amp; evidence</li>
            <li>Redacted text (RULE-6)</li>
          </ul>
        </div>
        <div class="arrow">&rarr;</div>
        <div class="flow-box accent">
          <div class="flow-step">2 &middot; Reuse</div>
          <div class="flow-title">Shared signal cache</div>
          <ul class="flow-items">
            <li>Normalized x_i &isin; [0, 1]</li>
            <li>Computed once per case</li>
            <li>Missing signals tracked</li>
          </ul>
        </div>
        <div class="arrow">&rarr;</div>
        <div class="flow-box">
          <div class="flow-step">3 &middot; Profiles</div>
          <div class="flow-title">6 function profiles</div>
          <ul class="flow-items">
            <li>Duplicate &middot; Priority</li>
            <li>Delay &middot; Closure risk</li>
            <li>Routing &middot; Root cause</li>
          </ul>
        </div>
        <div class="arrow">&rarr;</div>
        <div class="flow-box accent">
          <div class="flow-step">4 &middot; Output</div>
          <div class="flow-title">Scores + tiers</div>
          <ul class="flow-items">
            <li>S_f = &Sigma; w_{f,i} &middot; x_i</li>
            <li>Low / Med / High / Crit</li>
            <li>Label: recommendation</li>
          </ul>
        </div>
        <div class="arrow">&rarr;</div>
        <div class="flow-box">
          <div class="flow-step">5 &middot; Policy Gate</div>
          <div class="flow-title">Actions</div>
          <ul class="flow-items">
            <li>Link &middot; Prioritise</li>
            <li>Remind / escalate</li>
            <li>Verify closure &middot; Review</li>
            <li>Root-cause brief</li>
          </ul>
        </div>
        <div class="arrow">&rarr;</div>
        <div class="flow-box accent">
          <div class="flow-step">6 &middot; Audit</div>
          <div class="flow-title">Ledger</div>
          <ul class="flow-items">
            <li>AI_SYSTEM / HUMAN</li>
            <li>Rule ID + summary</li>
            <li>SHA-256 hash chain</li>
          </ul>
        </div>
      </div>
    </div>
    <div class="footer-rule">
      <span>Every AI score is a recommendation (RULE-7) &middot; Policy guards sit above every score</span>
      <span>Arrow keys 1&ndash;4 to step</span>
    </div>
  </section>

  <!-- SLIDE 4: Clean 2x2 Code Highlights -->
  <section class="slide dark" data-slide="4">
    <div class="topbar">
      <div>
        <h1>FCAW Core Implementation</h1>
        <p class="subtitle" style="color:#cbd5e1;">Real config &amp; kernel excerpts &mdash; non-truncated key lines highlighted</p>
      </div>
      <div class="formula-pill" style="background:#312e81;">4 modules &middot; 10&ndash;14 key lines each</div>
    </div>
    <div class="code-grid" id="s4-grid"></div>
  </section>
</div>

<script id="fcaw-data" type="application/json">__PAYLOAD_JSON__</script>
<script>
const FAMILY_COLOR = {
  // Meaning / evidence / semantic -> Indigo
  semantic: "#312e81", evidence_match: "#312e81", classifier_conf: "#312e81",
  // Location / geo / vulnerable site -> Saffron/Amber
  geo: "#d97706", geo_time_consistency: "#d97706", vulnerable_site: "#d97706", dept_delay_history: "#d97706",
  // Time / speed / sla / days -> Sky Blue
  time: "#0284c7", days_open: "#0284c7", sla_remaining: "#0284c7", closure_speed_vs_norm: "#0284c7", recurrence: "#0284c7",
  // Severity / workload / complexity -> Purple
  severity: "#7c3aed", current_workload: "#7c3aed", complexity: "#7c3aed", auditor_agreement: "#7c3aed",
  // Citizens / crowd / departments -> Emerald
  affected_citizens: "#059669", citizen_signal: "#059669", similar_cases: "#059669", precedent_agreement: "#059669", departments_involved: "#059669",
  // Internal officer signal -> Slate
  officer_reliability: "#475569",
};

const FAMILY_LEGEND = [
  ["#312e81", "Semantic / Evidence / Classifier"],
  ["#d97706", "Geo / Vulnerable Site / Dept History"],
  ["#0284c7", "Time / SLA / Speed / Recurrence"],
  ["#7c3aed", "Severity / Workload / Complexity"],
  ["#059669", "Citizens / Precedents / Departments"],
  ["#475569", "Internal Scrutiny (withheld from public UI)"],
];

const SHORT_LABEL = {
  semantic: "meaning", geo: "location", time: "time",
  severity: "severity", affected_citizens: "citizens", vulnerable_site: "vuln site", days_open: "days",
  dept_delay_history: "dept hist", current_workload: "workload", complexity: "complex", sla_remaining: "sla left", similar_cases: "similar",
  evidence_match: "evidence", citizen_signal: "citizen", geo_time_consistency: "geo/time", officer_reliability: "internal*", closure_speed_vs_norm: "speed",
  classifier_conf: "classifier", auditor_agreement: "auditor", precedent_agreement: "precedent",
  recurrence: "recurrence", departments_involved: "depts",
};

function renderAll(D) {
  // Slide 1
  const barsHost = document.getElementById("s1-bars");
  barsHost.innerHTML = "";
  D.functions.forEach((fnObj) => {
    const card = document.createElement("div");
    card.className = "fn-card";
    const head = document.createElement("div");
    head.className = "fn-head";
    const tagCls = fnObj.tag_kind === "adopted" ? "tag-adopted" : fnObj.tag_kind === "rejected" ? "tag-rejected" : "tag-kept";
    let metricTxt = "";
    if (fnObj.metric) {
      metricTxt = ` · AUC ${fnObj.metric.auc_before.toFixed(3)} → ${fnObj.metric.auc_after.toFixed(3)}, Brier ${fnObj.metric.brier_before.toFixed(3)} → ${fnObj.metric.brier_after.toFixed(3)}`;
    }
    head.innerHTML = `<span class="fn-name">${fnObj.function}</span><span class="tag ${tagCls}">${fnObj.tag}${metricTxt}</span>`;
    card.appendChild(head);

    const track = document.createElement("div");
    track.className = "bar-track";
    Object.entries(fnObj.weights).forEach(([sig, val]) => {
      const pct = val * 100;
      const seg = document.createElement("div");
      seg.className = "bar-seg";
      seg.style.width = `${pct.toFixed(3)}%`;
      seg.style.background = FAMILY_COLOR[sig] || "#334155";
      const lbl = SHORT_LABEL[sig] || sig;
      seg.textContent = `${lbl} ${Math.round(pct)}%`;
      track.appendChild(seg);
    });
    card.appendChild(track);
    barsHost.appendChild(card);
  });

  const legHost = document.getElementById("s1-legend");
  legHost.innerHTML = `<span style="font-weight:800;color:#1e1b4b;">Signal families:</span>` +
    FAMILY_LEGEND.map(([c, t]) => `<span class="legend-item"><span class="swatch" style="background:${c}"></span>${t}</span>`).join("");

  // Slide 2: closure_risk + delay_risk missing-signal renormalisation on NS-000053
  const cData = D.case_illustrative;
  if (cData && cData.functions) {
    document.getElementById("s2-sub").textContent = `Suspicious-closure case ${cData.grievance_id} · real signals & contributions from live FCAW API`;
    const cr = cData.functions.closure_risk;
    const tb = document.querySelector("#s2-table tbody");
    tb.innerHTML = "";
    const sc = cData.signals_cache || {};
    Object.entries(cr.weights || {}).forEach(([sig, w]) => {
      const x = cr.signals[sig] ?? sc[sig] ?? 0;
      const contrib = cr.contributions[sig] ?? (w * x);
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${sig}</strong></td>
        <td><code>${x.toFixed(2)}</code></td>
        <td>${(w * 100).toFixed(0)}% (${w.toFixed(2)})</td>
        <td>
          <div class="contrib-bar-wrap">
            <div class="contrib-track"><div class="contrib-fill" style="width:${Math.min(100, contrib * 250).toFixed(1)}%"></div></div>
            <strong style="font-family:monospace;min-width:70px;">+${contrib.toFixed(3)}</strong>
          </div>
        </td>`;
      tb.appendChild(tr);
    });
    if ((cr.withheld_signals || 0) > 0) {
      const trW = document.createElement("tr");
      trW.innerHTML = `<td style="color:#64748b;"><em>internal scrutiny (${cr.withheld_signals} withheld · RULE-8)</em></td><td>—</td><td>prior kept</td><td style="color:#64748b;">included internally</td>`;
      tb.appendChild(trW);
    }
    const score = cr.score != null ? cr.score.toFixed(2) : "—";
    const tier = (cr.tier || "High").toUpperCase();
    document.getElementById("s2-summary").innerHTML = `
      <span>Total score: <strong style="font-size:30px;font-family:monospace;">${score}</strong></span>
      <span>Tier: <span class="tier-badge">${tier}</span></span>
      <span>Action: <strong>senior officer review</strong></span>`;

    // Delay risk renormalisation panel
    const dr = cData.functions.delay_risk;
    const illW = (D.functions.find((f) => f.function === "delay_risk") || {}).illustrative || {};
    const dtb = document.querySelector("#s2-renorm-table tbody");
    dtb.innerHTML = "";
    Object.entries(illW).forEach(([sig, pw]) => {
      const isDropped = (dr.dropped_signals || []).includes(sig);
      const tr = document.createElement("tr");
      if (isDropped) {
        tr.className = "dropped";
        tr.innerHTML = `<td>${sig}</td><td>${(pw * 100).toFixed(0)}%</td><td>dropped</td><td>no evidence</td>`;
      } else {
        const rw = dr.weights[sig] ?? pw;
        const cval = dr.contributions[sig] ?? 0;
        tr.innerHTML = `<td><strong>${sig}</strong></td><td>${(pw * 100).toFixed(0)}%</td><td><strong>${(rw * 100).toFixed(1)}%</strong></td><td style="font-family:monospace;">+${cval.toFixed(3)}</td>`;
      }
      dtb.appendChild(tr);
    });
  }

  // Slide 4: Code grid
  const cg = document.getElementById("s4-grid");
  cg.innerHTML = "";
  D.snippets.forEach((sn) => {
    const panel = document.createElement("div");
    panel.className = "code-panel";
    const esc = (s) => s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
    const linesHtml = sn.lines.map((l) =>
      `<div class="code-line ${l.hi ? "hi" : ""}"><span class="ln">${l.ln}</span><span class="src">${esc(l.text)}</span></div>`
    ).join("");
    panel.innerHTML = `
      <div class="code-head">
        <span class="code-file">${sn.file}</span>
        <span class="code-callout">${sn.callout}</span>
      </div>
      <div class="code-body">${linesHtml}</div>`;
    cg.appendChild(panel);
  });
}

const rawData = JSON.parse(document.getElementById("fcaw-data").textContent);
renderAll(rawData);

// Refresh dynamically from live backend when reachable
if (rawData.api_base) {
  Promise.all([
    fetch(`${rawData.api_base}/api/admin/fcaw/overview`).then((r) => r.ok ? r.json() : null),
    fetch(`${rawData.api_base}/api/admin/fcaw/case/${encodeURIComponent(rawData.case_id)}?profile=illustrative`).then((r) => r.ok ? r.json() : null),
  ]).then(([ov, cs]) => {
    if (ov && cs) {
      renderAll({ ...rawData, formula: ov.formula, case_illustrative: cs });
    }
  }).catch(() => {});
}

// Slide navigation (?slide=1..4 or Arrow keys / digits 1-4)
const slides = Array.from(document.querySelectorAll(".slide"));
function showSlide(n) {
  const idx = Math.max(1, Math.min(slides.length, n));
  slides.forEach((el, i) => {
    const on = i + 1 === idx;
    el.classList.toggle("active", on);
    if (on) {
      el.querySelectorAll(".bar-track, .contrib-fill").forEach((b) => {
        b.style.animation = "none"; void b.offsetWidth; b.style.animation = "";
      });
    }
  });
}
const paramSlide = Number(new URLSearchParams(window.location.search).get("slide") || "1");
showSlide(Number.isFinite(paramSlide) ? paramSlide : 1);
let cur = Number.isFinite(paramSlide) ? paramSlide : 1;
window.addEventListener("keydown", (e) => {
  if (e.key === "ArrowRight" || e.key === " ") { cur = cur >= slides.length ? 1 : cur + 1; showSlide(cur); }
  if (e.key === "ArrowLeft") { cur = cur <= 1 ? slides.length : cur - 1; showSlide(cur); }
  if (["1", "2", "3", "4"].includes(e.key)) { cur = Number(e.key); showSlide(cur); }
});
</script>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--case", default="NS-000053")
    ap.add_argument("--out", default="docs/video/fcaw_explainer.html")
    args = ap.parse_args()

    payload = build_payload(args.api, args.case)
    rendered = HTML_TEMPLATE.replace("__PAYLOAD_JSON__", json.dumps(payload).replace("</", "<\\/"))
    out_path = (ROOT / args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"Wrote {out_path} ({len(rendered)} bytes); case={args.case}, closure_risk={((payload.get('case_illustrative') or {}).get('functions', {}).get('closure_risk', {}).get('score'))}")


if __name__ == "__main__":
    main()
