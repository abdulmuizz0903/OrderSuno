#!/usr/bin/env bash
# Serve Gemma 4 E2B for OrderSuno's reducer with vLLM (OpenAI-compatible API on :8001).
#
#   scripts/local_llm/serve_vllm.sh base                      # the untuned model, as "gemma-4-e2b"
#   scripts/local_llm/serve_vllm.sh finetuned ./ordersuno-lora # base + your LoRA, as "ordersuno-e2b"
#
# Then in .env: REDUCER_BACKEND=local, LOCAL_LLM_MODEL=gemma-4-e2b (or ordersuno-e2b), SMART_MODE=true.
# The same command runs on a Linux GPU box; set LOCAL_LLM_BASE_URL to reach it. See docs/LOCAL_LLM.md.
set -euo pipefail

MODE="${1:-base}"
ADAPTER="${2:-}"
BASE_MODEL="${BASE_MODEL:-google/gemma-4-E2B-it}"
PORT="${PORT:-8001}"
# A counter turn is ~2k tokens of prompt (rules + menu) and ~300 of answer.
MAX_LEN="${MAX_LEN:-4096}"
EXTRA=()
# vLLM lives in its own venv (on a Mac: ~/.venv-vllm-metal, see docs/LOCAL_LLM.md).
VLLM_BIN="${VLLM_BIN:-$(command -v vllm || echo "$HOME/.venv-vllm-metal/bin/vllm")}"
[ -x "$VLLM_BIN" ] || { echo "vllm not found; install it (docs/LOCAL_LLM.md) or set VLLM_BIN" >&2; exit 1; }

case "$MODE" in
  base) ;;
  finetuned)
    [ -n "$ADAPTER" ] && [ -d "$ADAPTER" ] || { echo "usage: $0 finetuned <lora-adapter-dir>" >&2; exit 2; }
    # Base stays served as gemma-4-e2b; the adapter is a second model name on the same server,
    # so you can A/B base vs fine-tune by changing LOCAL_LLM_MODEL only.
    EXTRA+=(--enable-lora --lora-modules "ordersuno-e2b=$ADAPTER" --max-lora-rank "${MAX_LORA_RANK:-64}")
    ;;
  *) echo "mode must be base or finetuned" >&2; exit 2 ;;
esac

exec "$VLLM_BIN" serve "$BASE_MODEL" \
  --served-model-name gemma-4-e2b \
  --port "$PORT" \
  --max-model-len "$MAX_LEN" \
  --limit-mm-per-prompt '{"image": 0, "audio": 0}' \
  --generation-config vllm \
  --structured-outputs-config '{"backend": "xgrammar", "disable_any_whitespace": true}' \
  ${EXTRA[@]+"${EXTRA[@]}"} \
  "${@:3}"
