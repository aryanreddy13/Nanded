# CLIP 6 — FCAW Decision Core (30 s)

**Pre-run reset:**
```powershell
powershell -File scripts/reset_video_demo.ps1 -Clip 6
```

**Browser setup:** `1920x1080`, zoom `110%`, single tab, bookmarks bar hidden, DevTools closed, light theme.
**URL:** `http://127.0.0.1:5173/admin?tab=decision_core`

## Voiceover (2–3 sentences)
> FCAW — Fast, Calibrated, Additive Weights — powers all six decisions from a single shared signal cache (`S_f = ∑(w_{f,i} · x_i)` with `∑w = 1`), shifting weights cleanly per function while keeping every output labelled as a recommendation. Switching from Illustrative to Calibrated updates `delay_risk` and `duplicate` weights using held-out logistic calibration (`ADOPTED`), while honestly rejecting `closure_risk` calibration (`REJECTED`) where held-out accuracy fell short of the prior. Picking the suspicious-closure case (`NS-000053`) exposes each shared signal, per-function score tier, and dropped missing signals renormalised automatically, before cutting to the four core FCAW source modules.

## Click Script & Timing (30 s total)

| Step | Time | URL / Target | Action (Click / Type) | Expected Screen | On-Screen Caption (≤ 8 words) |
|---|---|---|---|---|---|
| 1 | 0:00 – 0:08 (8 s) | `http://127.0.0.1:5173/admin?tab=decision_core` | Pause 1 s on formula (`S_f = ∑(w_{f,i} · x_i), ∑w = 1`) and 6 stacked bars (`duplicate` 45/35/20, `delay_risk` 30/25/20/15/10, `closure_risk` 30/25/15/15/15). Hover a segment on the `duplicate` bar (`semantic`). Pause 1.5 s. | Highlighted badge shows `semantic: 45.0%` alongside 100% stacked bars for all 6 functions. | `One set of signals` · `Different weights per decision` |
| 2 | 0:08 – 0:16 (8 s) | Top-right profile toggle **Calibrated** | Click **Calibrated**. Pause 2 s on updated bars + **Held-Out Calibration Metrics**. | `delay_risk` updates to `32% / 25% / 5% / 15% / 23%` (`calibrated Δ`, `ADOPTED`, Brier `0.538 → 0.377`); `closure_risk` stays illustrative (`prior kept`, guard badge **`REJECTED`**). | `Calibrated from data, honestly` |
| 3 | 0:16 – 0:26 (10 s) | **Inspect Case** -> `NS-000053` | Select `NS-000053 · IN_PROGRESS · HIGH (Loha)` in **Inspect Case**. Pause 2 s. | **Shared Signal Cache** shows live values (`evidence_match: 1.00`, `geo_time_consistency: 1.00`, `closure_speed_vs_norm: 1.00`) + greyed missing signals (`similar_cases: missing (dropped)`), `closure_risk 0.70 High`, `delay_risk 0.03 Low` noting `"Missing signals dropped; remaining weights renormalised."`, and `1 internal signal withheld`. | `Every score explainable` |
| 4 | 0:26 – 0:30 (4 s) | Full-screen code composite | Cut cleanly to `docs/video/shots/fcaw_code_2x2_clean.png` for 4 s (`profiles.py` / `scorer.py` / `signals.py` / `calibrate.py`). | Crisp 2×2 dark-theme code view highlighting weight normalisation, missing-signal renormalisation, signal cache, and calibration guard. | `Every score explainable` |

## Deliverables
- Screenshots: `docs/video/shots/clip6_1_weights_hover.png`, `docs/video/shots/clip6_2_calibrated_metrics.png`, `docs/video/shots/clip6_3_suspicious_case_signals.png`, `docs/video/shots/fcaw_code_2x2_clean.png`
- Recording: `docs/video/rec/clip6.webm`
