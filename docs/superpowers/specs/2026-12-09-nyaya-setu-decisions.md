# Nyaya Setu: decisions record (2026-12-09)

The design is `START_PROMPT.md` (full spec) plus `CLAUDE.md` (hard rules). This file records only what was decided on top of it.

## Decided by the team (section 9 of the spec)
1. **LLM:** Gemini is the default (`LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-2.5-flash`). OpenAI and Groq stay as pluggable providers behind the same interface.
2. **Frontend:** React + Vite + TypeScript + Tailwind + Leaflet, one app with `/citizen` and `/admin` routes.
3. **Team split:** solo, sequential. Phases 0 → 5 in order, stopping at each checkpoint for approval.

## Engineering calls (builder's, open to correction)
- **Python 3.11 via `py -3.11`.** The machine's default `python` is 3.10; the venv is created with `py -3.11 -m venv backend/.venv`.
- **One copy of each CSV.** Canonical CSVs live in `data/<domain>/`; `config/<domain>/domain.yaml` points at them and holds the non-CSV config (escalation chain, cadence, dispute window, location hierarchy). No duplicated CSVs.
- **Embedding model:** `intfloat/multilingual-e5-small` (smaller and faster on a laptop CPU than LaBSE; supports mr/hi/en). Tests use a deterministic fake embedder so they never download models.
- **Vector store:** FAISS (`faiss-cpu`), inner product on normalised vectors.
- **FCAW scorer lands in Phase 1** (the router needs the priority profile); Phase 3 adds the shared signal cache, calibration and closure risk on top, without rewriting it.
- **Policy engine location:** `backend/app/core/policy/` (the spec's layout has no policy folder; it is core logic and counts toward the ≥80% coverage target).
- **"Drop the trace" in Langfuse:** the SDK's `mask` hook cannot cancel a trace, so on redaction failure the mask replaces the whole payload with the constant `"[REDACTED_PAYLOAD_DROPPED]"`, and the tracing wrapper skips creating spans for that case. Nothing unredacted leaves the process.
- **Time:** every scheduler and SLA computation takes an injectable `Clock`, so the demo can run time-accelerated and tests are deterministic.
- **Data observation:** the history has 127 sensitive rows and none of them are `ai_auto_closed=True`; 93 rows are `AI_SYSTEM_DEMO` closures of non-sensitive cases. The seed validator reports (does not fix) any sensitive row with `ai_auto_closed=True` in unseen data.
- **Blueprint file:** the source PDF is `Downloads/HackFusion USP Blueprint.pdf`; it is copied as `docs/HackFusion_USP_Blueprint_v2.pdf` per the spec's name.
