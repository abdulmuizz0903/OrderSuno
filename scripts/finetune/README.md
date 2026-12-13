# Fine-tuning Gemma 4 E2B (Colab / Kaggle)

[`gemma4_e2b_ordersuno_lora.ipynb`](gemma4_e2b_ordersuno_lora.ipynb) trains a LoRA adapter for OrderSuno's
order reducer with Unsloth, on a free T4 or anything bigger.

## 1. Build and upload the data

```bash
cd scripts/data_pipeline
python 04_build_gemma4_dataset.py --include-unverified     # → out/dataset/train.jsonl, test.jsonl
```

Get the two files to the notebook. Pick one:

- **Kaggle:** create a dataset (Datasets → New Dataset), upload `train.jsonl` and `test.jsonl`, keep it
  private, and add it to the notebook (*Add Input*). The notebook finds it under `/kaggle/input/`.
- **Colab:** put both files in `MyDrive/ordersuno-data/` on Google Drive. The notebook mounts Drive.
- **Either:** push them to a private Hugging Face dataset repo, set `HF_DATASET` in the Data cell, and add an
  `HF_TOKEN` secret.

Everything the notebook writes goes to `OUTPUT_DIR`. On Kaggle that's `/kaggle/working` (download it from the
Output tab); on Colab it's Drive, so checkpoints survive a disconnect.

## 2. Run

| | Kaggle (recommended) | Colab (free) |
|---|---|---|
| GPU | **2× T4 16 GB, both used (DDP)** | 1× T4 16 GB, not guaranteed |
| Set up | Settings → Accelerator → GPU T4 ×2, Internet on | Runtime → Change runtime type → T4 GPU |
| Run | **Save Version → Save & Run All** runs it in the background | Run all; keep the tab open |
| Limits | 30 GPU-h / week, 12 h per session | ~12 h sessions, idle timeouts |

**How training runs.** The notebook writes the training code to `train_ordersuno.py` and launches it with
`torchrun --nproc_per_node=<number of GPUs>`. On Kaggle's 2× T4, Unsloth runs distributed data parallel: each
T4 holds a full copy of the model (16-bit LoRA, about 10–13 GB) and they train on different samples. If DDP
errors, set `FORCE_GPUS = 1` in the GPU cell and re-run; training resumes from its checkpoint on one GPU.

**Hyperparameters.** The effective batch is 8 sequences per optimizer step on every setup, so the learning
rate and step count are the same everywhere; two T4s just finish each step about twice as fast:

| GPUs | Method | Per-GPU batch × GPUs × accumulation | Precision |
|---|---|---|---|
| **2× T4 (Kaggle)** | QLoRA (4-bit weights) | **1 × 2 × 4 = 8** | float32 (see below) |
| 1× T4 (Colab) | QLoRA (4-bit weights) | 1 × 1 × 8 = 8 | float32 |
| L4 | 16-bit LoRA | 4 × 1 × 2 = 8 | bf16 |
| A100 | 16-bit LoRA | 8 × 1 × 1 = 8 | bf16 |

The rest is the same on every setup:
- **LoRA:** r 16, alpha 32, dropout 0, on the language layers only (attention and MLP).
- **Optimizer:** 8-bit AdamW, learning rate 2e-4 with cosine decay and 3% warmup, weight decay 0.01,
  grad-norm clip 0.3.
- **Length:** 2 epochs. `max_seq_length` is measured from the data (about 1.7k tokens per sample).
- **Loss:** computed only on the assistant's JSON. The marker strings were checked against Gemma 4's real chat
  template, and the training script asserts that the mask is right before it trains.
- **Checkpoints:** every 50 steps.

**Two Gemma 4 quirks:**
- **No fp16.** Gemma 4 can't train in fp16, so on a T4 (which has no bf16) Unsloth computes in float32
  ("Switching to float32 training"). Activations and the 262k-word vocabulary output then take twice the
  memory, and steps are slower. That's why T4s default to QLoRA: 4-bit weights leave room for the float32
  activations.
- **Shared K/V layers.** Layers 15–34 of E2B reuse the K/V of earlier layers (`num_kv_shared_layers: 20`), so
  LoRA on their `k_proj`/`v_proj` never gets a gradient. With two GPUs, DDP stops with "Expected to have
  finished reduction in the prior iteration". The script freezes those 80 tensors, then checks with one tiny
  forward and backward pass that every remaining trainable weight gets a gradient.

**How long it takes.** With the current 6,981 samples and 2 epochs that's about 1,750 optimizer steps. These
are estimates; the training log gives the real seconds per step:

| GPUs | Time |
|---|---|
| **2× T4 (Kaggle)** | about 3–5 h (float32 on T4) |
| 1× T4 | about 6–9 h |
| L4 | about 1.5–2 h |
| A100 | under 1 h |

Set `EPOCHS = 1` to halve these.

**Scoring.** After training, the base model and then the fine-tuned adapter are each scored on 150 test samples
from menus never seen in training: exact order, valid JSON and language, broken down by language. This takes
about 10 minutes on one GPU.

## 3. Use the adapter

The notebook saves `ordersuno-lora/` (and a `.zip`) and can push it to a private Hub repo. Then:

- **vLLM on a GPU server:** `scripts/local_llm/serve_vllm.sh finetuned ./ordersuno-lora`, and in `.env` set
  `LOCAL_LLM_MODEL=ordersuno-e2b`.
- **This Mac (vllm-metal, MLX):**
  1. Set `SAVE_MERGED = True` in the notebook.
  2. Convert to 8-bit MLX:
     `mlx_lm.convert --hf-path ordersuno-merged --mlx-path ordersuno-e2b-8bit -q --q-bits 8`
  3. Serve it with `BASE_MODEL=./ordersuno-e2b-8bit scripts/local_llm/serve_vllm.sh base` and
     `LOCAL_LLM_MODEL=gemma-4-e2b`.

  LoRA serving through vllm-metal is untested, so merging is the safe route on the Mac.
- **Full evaluation:**
  `python scripts/data_pipeline/05_eval_reducer.py --backend openai --base-url http://localhost:8001/v1 --model ordersuno-e2b`.
  See [docs/LOCAL_LLM.md](../../docs/LOCAL_LLM.md).
