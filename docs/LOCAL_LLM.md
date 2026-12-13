# Running the reducer on a local Gemma 4 E2B

The smart-mode order reducer can run on **Gemma 4 E2B** served by **vLLM**,
first the base model, then your fine-tune, instead of Gemini. The server
sends the same prompt either way: the same system prompt, the same
price-free menu JSON and the same `current_order` / `operator_recent` /
`customer_said` message. The fine-tuning data in `scripts/data_pipeline/` is
built in exactly that format.

```
Counter ──► reduce_llm ──► REDUCER_BACKEND=gemini ──► Gemini API
                       └─► REDUCER_BACKEND=local  ──► vLLM :8001 ──► gemma-4-e2b   (base)
                                                                 └─► ordersuno-e2b (base + your LoRA)
```

Any failure falls back to the rule reducer, exactly as with Gemini. That
includes the server not running, a timeout, or output that doesn't parse, and
the screen shows the error.

## 1. Settings

In `.env`:

```
SMART_MODE=true
REDUCER_BACKEND=local
LOCAL_LLM_BASE_URL=http://localhost:8001/v1   # vLLM; the OrderSuno server itself uses :8000
LOCAL_LLM_MODEL=gemma-4-e2b                   # ordersuno-e2b once the fine-tune is served
LOCAL_LLM_TIMEOUT_S=8                         # raise to 20-30 while testing on a laptop CPU
# LOCAL_LLM_API_KEY=...                       # only if vLLM was started with --api-key
```

Switch back to Gemini with `REDUCER_BACKEND=gemini`.

What the server sends (`server/app/reducer/llm.py`, `_reduce_local`):

- **Endpoint:** `POST {LOCAL_LLM_BASE_URL}/chat/completions` with `temperature: 0`.
- **Output schema:** `response_format: json_schema`, using the `LlmOrder`
  schema. vLLM constrains decoding to it, so even the untuned model can't
  return malformed JSON. A server that doesn't support it gets `json_object`
  instead, automatically.
- **No thinking:** `chat_template_kwargs: {"enable_thinking": false}`, as in
  the training data.

## 2. Serve the base model with vLLM

```bash
scripts/local_llm/serve_vllm.sh base
```

This runs `vllm serve google/gemma-4-E2B-it --served-model-name gemma-4-e2b --port 8001 --max-model-len 4096` (on a 16 GB Mac, set `BASE_MODEL` as shown below).
Image and audio input are switched off (`--limit-mm-per-prompt`), because the
reducer only reads text. The model isn't gated on Hugging Face, so no login
is needed. The first start downloads about 10 GB of weights.

### On this Mac (M4, 16 GB): what works

Tested 2026-12-13 with vLLM 0.35.0 and the official **vllm-metal** plugin
(Apple GPU through MLX).

**Install.** These are the steps of vllm-metal's `install.sh`, done by hand
with pip, in their own venv:

```bash
/opt/homebrew/bin/python3.12 -m venv ~/.venv-vllm-metal
P=~/.venv-vllm-metal/bin/pip
$P install "https://github.com/vllm-project/vllm/releases/download/v0.35.0/vllm-0.35.0%2Bcpu-cp38-abi3-macosx_11_0_arm64.whl"
$P install "https://github.com/vllm-project/vllm-metal/releases/download/v0.35.0/vllm_metal-0.35.0-cp312-cp312-macosx_15_0_arm64.whl"
$P install -r "$(~/.venv-vllm-metal/bin/python -c 'from importlib.metadata import distribution as d; print(d("vllm-metal").locate_file("vllm_metal/requirements-torch.txt"))')"
```

pip will warn that vLLM wants torch 2.14. The plugin pins a PyTorch nightly
on purpose, so ignore the warning.

**Use the 8-bit model.** On 16 GB, macOS lets the GPU use about 12.7 GB. The
full bf16 model is 10.2 GB, which leaves no room for the KV cache, so vLLM
refuses to start. Serve the 8-bit MLX build (5.9 GB) instead:

```bash
BASE_MODEL=mlx-community/gemma-4-e2b-it-8bit scripts/local_llm/serve_vllm.sh base
```

**Measured.** With `scripts/local_llm/smoke_test.py` the first turn takes
about 14 s (cold). After that, turns take 4–9 s (median 5 s): the shared
system prompt and menu are cached after the first turn. That's above Gemini's
~1.5 s, so set `LOCAL_LLM_TIMEOUT_S=15` for testing on the Mac; a GPU server
is much faster.

**Compact JSON is required.** The serve script sets
`--structured-outputs-config '{"backend": "xgrammar", "disable_any_whitespace": true}'`.
Without it, the schema-constrained model can pad its answer with whitespace
until it runs out of tokens; this took 99 s in testing.

**Other servers.** If vLLM won't fit, any OpenAI-compatible server works
without code changes: llama.cpp `llama-server`, LM Studio, or Ollama
(`LOCAL_LLM_BASE_URL=http://localhost:11434/v1`, `LOCAL_LLM_MODEL=gemma4:e2b`).

### On a GPU server later

Run the same script on a Linux box with an NVIDIA GPU (16 GB or more is
comfortable, for example an L4). Add `--api-key <secret>` after the adapter
argument, and point the counter at it:

```
LOCAL_LLM_BASE_URL=http://<gpu-host>:8001/v1
LOCAL_LLM_API_KEY=<secret>
```

vLLM batches requests from all customers at the counter together, so several
customers ordering at once don't queue behind each other.

## 3. Check it

With vLLM running:

```bash
server/.venv/bin/python scripts/local_llm/smoke_test.py                       # base
server/.venv/bin/python scripts/local_llm/smoke_test.py --model ordersuno-e2b  # fine-tune
```

It plays a five-turn conversation through the real reducer code and prints
each slip and its latency. It covers a quantity overwrite, a per-unit
modifier, an operator question, a removal and a misheard item.

## 4. Fine-tune and serve your model

1. **Build the data:** `cd scripts/data_pipeline && python 04_build_gemma4_dataset.py --include-unverified`
   writes `out/dataset/train.jsonl` and `test.jsonl` in chat `messages` format.
2. **Train a LoRA.** Unsloth needs an NVIDIA GPU, so use Colab, Kaggle or a GPU
   box, not the Mac:
   - Base: `google/gemma-4-E2B-it` (or Unsloth's copy of it).
   - Apply the chat template with `enable_thinking=False` and train only on the
     assistant turn.
   - Use LoRA rank 16–64 on the language-model layers.
   - Save the adapter with `model.save_pretrained("ordersuno-lora")` and keep
     the adapter folder (`adapter_config.json` + `adapter_model.safetensors`),
     not a merged model.
3. **Serve base and fine-tune together:**
   ```bash
   scripts/local_llm/serve_vllm.sh finetuned ./ordersuno-lora
   ```
   `gemma-4-e2b` stays available, and `ordersuno-e2b` is the base plus your
   adapter. Set `LOCAL_LLM_MODEL=ordersuno-e2b` to switch the counter to it, or
   back to `gemma-4-e2b` to compare. If your LoRA rank is above 64, set
   `MAX_LORA_RANK` to match.

## 5. Compare against Gemini

Score each model on the held-out menus, which the fine-tune never saw:

```bash
cd scripts/data_pipeline
python 05_eval_reducer.py --backend gemini --model gemini-3.5-flash-lite --rpm 15 --name gemini-flash-lite
python 05_eval_reducer.py --backend openai --base-url http://localhost:8001/v1 --model gemma-4-e2b   --name e2b-base
python 05_eval_reducer.py --backend openai --base-url http://localhost:8001/v1 --model ordersuno-e2b --name e2b-finetuned
```

Each run reports exact-match order accuracy, line F1, modifier accuracy,
off-menu detection and p50/p95 latency, broken down by language and scenario.
Add `--real <file>` once you have hand-labelled real Saaras transcripts; that
is the number that matters most.
