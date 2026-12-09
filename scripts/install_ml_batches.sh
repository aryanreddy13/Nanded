#!/usr/bin/env bash
# Install ML extras in batches, each with its own timeout and a log line. Keeps the uv cache.
# Usage (from repo root): bash scripts/install_ml_batches.sh
cd "$(dirname "$0")/../backend" || exit 1
PY=.venv/Scripts/python.exe
LOG=../.superpowers/sdd/plan/ml-batches.log
export UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=10
: > "$LOG"
run() {  # name timeout_s packages...
  local name=$1 t=$2; shift 2
  local start=$(date +%s)
  timeout "$t" uv pip install --python "$PY" "$@" >> "$LOG.detail" 2>&1
  local rc=$?
  echo "batch $name: $([ $rc -eq 0 ] && echo OK || echo "FAIL rc=$rc") in $(( $(date +%s) - start ))s :: $*" | tee -a "$LOG"
}
$PY -c "import torch; print('torch', torch.__version__, 'present')" 2>/dev/null | tee -a "$LOG" || echo "torch: not installed (batch 3 needs it)" | tee -a "$LOG"
run 1 900  scipy scikit-learn
run 2 1200 transformers huggingface-hub tokenizers
run 3 1500 sentence-transformers
run 4 600  faiss-cpu
run 5 600  lifelines h3 networkx imagehash
run 6 900  spacy presidio-analyzer presidio-anonymizer
run 7 600  "en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
for m in scipy sklearn transformers sentence_transformers faiss lifelines h3 networkx imagehash spacy presidio_analyzer en_core_web_sm; do
  $PY -c "import $m" >/dev/null 2>&1 && echo "import $m: ok" || echo "import $m: MISSING"
done | tee -a "$LOG"
