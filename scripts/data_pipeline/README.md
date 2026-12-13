# Reducer training data pipeline

Synthetic, verified training turns for fine-tuning **Gemma 4 E2B** as OrderSuno's
order reducer (`server/app/reducer/llm.py`), built to run on **free API tiers**.

```
01 menus ─► 02 conversations (Prompt B) ─► code checks ─► 03 blind verify (Prompt C) ─► 04 dataset ─► 05 eval
```

Every sample is formatted exactly as the server calls the reducer: the same
system prompt shape, the same price-free menu JSON (checked byte for byte
against the server's `_menu_json`), the same `{"current_order", "operator_recent",
"customer_said"}` user message and the same `LlmOrder` output.

## Setup

```bash
cd scripts/data_pipeline
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

Keys go in `scripts/data_pipeline/.env` or the repo's `.env` (both are git-ignored):

```
GEMINI_API_KEY=...                       # Google AI Studio, free tier is fine
# Optional OpenAI-compatible fallback (Groq, OpenRouter, a local vLLM/Ollama):
FALLBACK_BASE_URL=https://api.groq.com/openai/v1
FALLBACK_API_KEY=...
FALLBACK_MODEL=qwen/qwen3-32b
FALLBACK_RPM=20
```

Other settings, all optional:

| Variable | Default | Meaning |
|---|---|---|
| `GEN_MODELS` | `gemini-3.8-flash:5,gemini-3.5-flash-lite:15` | Gemini chain for generation, `model:RPM[:RPD]` |
| `VERIFY_MODELS` | same as `GEN_MODELS` | Gemini chain for verification |
| `VERIFY_PREFER_FALLBACK` | `1` | try the fallback first when verifying (a different model family) |
| `GEN_THINKING` / `VERIFY_THINKING` | `low` | Gemini thinking level; falls back to none if a model rejects it |
| `FALLBACK_RPD` | none | stop using the fallback after this many requests a day |
| `PIPELINE_OUT` | `out/` | where outputs go |
| `MENUS_PATH` | `data/menus.json` | the menus file |
| `LLM_MOCK` | off | `1` = offline mock provider for plumbing tests |

## Free-tier behaviour

- **Failover chain:** Gemini models in order, then the OpenAI-compatible
  fallback. For verification the fallback goes first, so a different model
  family checks Gemini's labels.
- **Spacing:** calls are spaced to each model's RPM (60/RPM × 1.05, so about
  13 s at 5 RPM). The last-call time is saved in `out/quota.json`, so a
  restart doesn't burst.
- **Errors:** a per-minute 429 waits for the server's retry delay, with
  exponential backoff. 5xx errors, timeouts and unparseable JSON are retried
  up to 5 times, then the next provider takes over. A daily-quota 429 marks
  the provider spent until midnight Pacific; an `:RPD` cap stops it before
  that happens.
- **Stopping:** when every provider is spent the script prints where it
  stopped and exits with **code 75**. Run the same command again (tomorrow)
  and it continues.
- **No repeated calls:** results are appended to `.jsonl` and fsynced before
  the checkpoint (`state.json`, atomic replace) moves on. A batch's plan is
  checkpointed *before* its call, so after a crash the same batch is replayed
  only if no output file has its id yet. Progress is always rebuilt from the
  output files.

**Budget.** At the default targets (650 accepted turns × 13 languages ≈ 8,450
turns) expect roughly:
- 15 calls to add menus;
- about 550–600 generation calls (4 conversations of about 4.5 turns per call,
  minus rejections);
- about 900 verification calls (10 turns per call).

That's about 1,500 calls in all: divide by your models' combined requests per
day to get the number of days. `--convs-per-batch 6` cuts generation calls
by about a third if your model's output limit allows it.

## Running

```bash
python 01_generate_menus.py --append                         # top up: 3 menus per language, 2 Indian-English
python 02_generate_conversations.py --batches 2 --convs-per-batch 8   # dry run
python 03_verify_turns.py --batches 2
python 04_build_gemma4_dataset.py --include-unverified       # dry run only; drop the flag for real data
python 05_eval_reducer.py --backend mock                     # checks the harness itself

# Real runs: no --batches means "until targets are met / everything is verified".
python 02_generate_conversations.py --convs-per-batch 8
python 03_verify_turns.py --batch-size 20          # optional; see "Skipping verification"
python 04_build_gemma4_dataset.py                  # add --include-unverified when skipping verification
python 05_eval_reducer.py --backend gemini --model gemini-3.5-flash-lite --rpm 15 --name flash-lite-baseline
python 05_eval_reducer.py --backend openai --base-url http://localhost:8000/v1 --model ordersuno-e2b --name e2b
```

Offline plumbing test, with nothing sent anywhere:

```bash
LLM_MOCK=1 PIPELINE_OUT=/tmp/mock MENUS_PATH=/tmp/mock/menus.json python 02_generate_conversations.py --batches 2 --convs-per-batch 4
```

`MOCK_DAILY_LIMIT=N` makes the mock's primary provider report a spent daily
quota after N calls. `MOCK_CRASH_AFTER=N` kills the process mid-call. Point
`MENUS_PATH` at a copy so mock menus never land in `data/menus.json`.

## Generating with coding agents instead of an API

When free API quotas run dry, conversations can be written by coding agents (any LLM agent that can read and
write files and run a command). `02b_agent_batches.py` plans the work, checks each answer, and feeds it into
the same `conversations.jsonl` as `02`, with the same code checks and deduplication:

```bash
python 02b_agent_batches.py plan --batches 40 --convs-per-batch 8   # writes out/agent_tasks/aNNNNN.json
# each agent: read aNNNNN.json, write aNNNNN.out.json by hand, then
python 02b_agent_batches.py check a00001     # code checks + VARIETY warnings; fix and re-check until OK
python 02b_agent_batches.py ingest --model haiku      # append every finished batch (the label is stored as the provider)
python 02b_agent_batches.py status
```

- **Task files.** Each one holds the full Prompt B system text and the request (menu, style examples and 8
  conversation specs). Agents never write `conversations.jsonl` themselves, because parallel appends would race.
- **The `check` command.** It runs the code checks without writing anything. It also prints **VARIETY**
  warnings when a batch reads like a template: too many turns opening the same way, one sentence frame reused,
  or all utterances the same length.
- **What worked.** Ask agents to write every conversation by hand (no generator scripts) and give each
  customer a situation and a voice.

**Status (2026-12-13).** 6,746 accepted turns (501–536 per language):
- 2,288 from Gemini;
- 4,458 from coding agents.

`04` turns that into 6,981 train and 1,261 test samples, about 1.7k tokens each.

## What each step writes

| Step | Files in `out/` |
|---|---|
| 01 | appends to `data/menus.json`; `menus/rejected_menus.jsonl` |
| 02 | `conversations/conversations.jsonl`, `rejected_conversations.jsonl`, `batches.jsonl`, `state.json` |
| 02b | `agent_tasks/aNNNNN.json` (task) and `aNNNNN.out.json` (answer); ingested batches go to the same files as 02 |
| 03 | `verify/verdicts.jsonl`, `review_turns.jsonl`, `state.json` |
| 04 | `dataset/train.jsonl`, `test.jsonl`, `split.json`, `report.json` |
| 05 | `eval/<name>.predictions.jsonl`, `eval/<name>.report.json` |

### 02: code checks

First, details the server would rewrite anyway are rewritten the same way
(`normalize_order`, recorded per turn in `normalized`): a suggestion in the
wrong case becomes the exact menu name; a suggestion that doesn't sound like
`heard_as` (compared in Roman, as the server does) becomes `null`; modifiers
are lowercased.

A conversation that fails a check keeps the valid turns before the failure;
the failure and everything after it go to `rejected_conversations.jsonl` with
the reason. The checks:

- **Schema:** the JSON matches the schema; `operator_recent` has at most 3
  lines, oldest first.
- **Items:** every `menu_item_id` is on the menu.
- **Suggestions:**
  - only off-menu lines have one;
  - it is an exact menu item `name`;
  - it sounds like `heard_as`, the same check as the server's `_sounds_like`.
- **Confidence:** at most 0.6 for off-menu lines, at least 0.75 for matched
  lines.
- **Quantities and modifiers:**
  - quantity > 0;
  - modifiers are lowercase, with no duplicates;
  - each per-unit `count` is between 0 and the quantity (exclusive);
  - per-unit modifiers don't repeat the line's modifiers, and their counts
    add up to at most the quantity.
- **Line ids:** never reused, and continuous (after `l1`, `l2` and removing
  `l2`, the next new line is `l3`).
- **Language:** the label matches the transcript's script, and it is
  `english` exactly when there's no Indic script.
- **Non-order turns:** `non_order_turn` turns keep the previous lines exactly.
- **Duplicates:**
  - a turn counts as a duplicate when its normalized `customer_said` and last
    operator line were both seen before, anywhere in the dataset. A bare "haan"
    after different questions is a different sample;
  - duplicates are kept so later turns still have the right state, but never
    become training samples.

Prompt B writes explicit ids on new lines (so the checks can see reuse). The
training target then sets new lines' `id` to `null`, which is what the server
expects.

### 03: blind verification and the cascade guard

The verifier sees only what the reducer would (menu, `current_order`,
`operator_recent`, `customer_said`) plus `next_new_line_id`. It runs at
temperature 0. Its order is compared with B's:
- **Compared:** lines kept by id, new lines by content (item, quantity,
  modifiers, per-unit modifiers, suggestion).
- **Not compared:** confidence, `heard_as` and language.

Each call verifies one turn per conversation, filling the batch from up to
3 menus. A conversation's next turn is sent only after the previous one
agreed. On a disagreement, that turn and all later ones go to
`review_turns.jsonl`, so the verifier never grades against a disputed
`current_order`.

### 04: split and variants

- **Test split:** 6 whole menus are held out as `test.jsonl`, each from a
  different language and state. Only languages with 2 or more menus give a
  test menu, so every language stays in training. The choice is saved in
  `split.json` and kept as the data grows.
- **Roman (`translit`) variant, about 25%:** made in code from a verified
  sample. Every Indic word in `customer_said`, `operator_recent` and
  `heard_as` becomes colloquial lowercase Roman, with one consistent spelling
  per sample. Spellings vary lightly (chai/chay, aa/a, ee/i), and the language
  becomes `english`.
- **Whisper variant, about 5%:** made only from simple orders. It reads like
  the local fallback's output (Whisper with language `en`): Roman Hinglish with
  sentence case, punctuation and the odd number word, and plain English when
  the conversation was English.
- **Variant safety:** a variant stays in its parent sample's split. Its label
  is re-checked, and the variant is dropped if the check fails.
- **Format:** each line is `{"messages": [system, user, assistant], "meta": {...}}`.
  In Unsloth, apply the chat template with `enable_thinking=False`. If your
  template has no system role, build with `--merge-system`.
- **Report:** the build prints counts per language, scenario and variant;
  pass, rejection and agreement rates; and token lengths (estimated, or exact
  with `--tokenizer`).

### Skipping verification

Verification is optional. Without it, `04_build_gemma4_dataset.py --include-unverified`
builds from turns that passed the code checks only. Labels are then only as
good as Prompt B, and errors the code can't see (wrong quantity, wrong item,
missed removal) reach training. A middle ground is to verify only the test
menus, so evaluation scores are trustworthy.

### 05: metrics

- `exact_match`: the whole order is right, using the same comparison as
  verification.
- `line_f1`: lines keyed by (kept id or new, item, quantity).
- `modifier_acc`: modifiers and per-unit modifiers right, among lines whose
  item matched.
- `off_menu_acc` and `suggestion_acc`: whether an off-menu line is detected,
  and whether its suggestion is right.
- Also `language_acc`, `invalid_rate`, and latency p50 / p95.

All of these are reported overall and per source, language, scenario and
variant.

Real hand-labelled Saaras transcripts go in with `--real file.jsonl`, one object per line:
`{"menu_id", "current_order", "operator_recent", "customer_said", "expected": {"lines", "language"}, "language"}`.

## Kept in step with the server

The dataset and the server agree on three decisions. The server implements all of them, and a test checks
that its reducer prompt is byte-identical to `lib/reducer_format.py`:

1. **Language:** `language` is one of the 12 Indic languages or `english`, decided by the script of the text.
2. **Line ids:** never reused. Each order keeps a counter, so after `l2` is removed the next new line is `l3`.
3. **Confidence:** off-menu lines ≤ 0.6; menu lines ≥ 0.75, and ≥ 0.9 when clear. The server flags anything
   under 0.75 for review.

## Scenarios and labelling rules

They are defined in `lib/taxonomy.py`, which feeds the prompts, the sampler
and the docs. Batches are steered towards the language with the most turns
still needed, and towards the scenarios seen least.

| # | Scenario | What it covers |
|---|---|---|
| 1 | `single_item` | One item with a quantity, maybe a modifier: '2 masala dosa'. |
| 2 | `multi_item` | Several items in one breath: '2 chai aur 1 bun maska'. |
| 3 | `quantity_overwrite` | A later turn or a self-correction sets a new quantity: 'nahi nahi, 3 kar do' (latest wins). |
| 4 | `additive_more` | 'ek aur' / 'innoru' / 'aankhi ek' / 'one more' adds to an existing line. |
| 5 | `item_swap` | Replace one item with another: 'chai nahi, coffee kar do' (old line removed, new line added). |
| 6 | `named_removal` | Remove a named item: 'vada cancel', 'samosa rehne do'. |
| 7 | `unnamed_removal` | Remove with no item named: 'woh cancel', 'atha venda' (the last-mentioned line goes). |
| 8 | `full_cancel` | Cancel everything: 'sab cancel', 'ellam venda' (no lines left). |
| 9 | `line_modifier` | A modifier for every unit of a line: 'dono mein cheeni kam', 'extra cheese'. |
| 10 | `per_unit_modifiers` | A modifier for some units: '3 chai, ek mein cheeni kam' (count < quantity). |
| 11 | `weight_units` | Weights in a kg/gram item's unit: '250 gram' of a kg item = 0.25, 'aadha kilo' = 0.5. |
| 12 | `verb_number` | 'chai do' / 'coffee kodunga': the verb 'give' is not the number 2 (quantity 1). |
| 13 | `confusable_items` | Pick the right one of a close pair: 'chai' vs 'masala chai', 'idli' vs 'idli vada'. |
| 14 | `off_menu_soundalike` | Misheard or unknown item that sounds like a menu item: null id, suggestion = that item's name. |
| 15 | `off_menu_unrelated` | An item the shop does not sell and nothing sounds like it: null id, suggestion null. |
| 16 | `operator_yes` | The operator asked or offered ('vada kuda?'); the customer says yes ('ஆமா', 'haan'): apply it. |
| 17 | `operator_no` | The operator asked; the customer says no ('nahi', 'venda'): nothing changes. |
| 18 | `operator_yes_with_change` | 'haan, par kam spicy' / 'yes but less': apply the customer's version, not the offer. |
| 19 | `non_order_turn` | Small talk, a price question, talking to a friend: lines stay exactly as they were. |
| 20 | `crosstalk_bleed` | A fragment of the operator's question leaks into customer_said, or background chatter; ignore it. |
| 21 | `stale_operator_context` | operator_recent holds an old line or one to another customer; the customer is not answering it. |

1. order_after is the customer's FULL order after the turn: every line, not just the change.
2. Kept lines keep their id. A new line takes the next number from the order's counter (l1, l2, ...); a removed line's id is never used again. (Training targets write null for new lines; the server numbers them.)
3. The latest quantity wins. Only explicit 'one more' phrases (ek aur, innoru, aankhi ek, inkokati, one more) add.
4. A named removal drops that line; an unnamed removal drops the line mentioned last; a full cancel leaves no lines.
5. per_unit_modifiers is for some units only: 0 < count < quantity, its modifiers never repeat the line's modifiers, counts never add up to more than the quantity. A modifier for every unit goes in modifiers.
6. Modifiers are short lowercase Roman phrases, using the menu's own modifier names when one fits.
7. Quantities are in the menu item's unit: 250 gram of a kg item is 0.25; half kilo of a gram item is 500.
8. A verb meaning 'give' (do, de, kodu, dao, dya) right after an item is not a number: 'chai do' is 1 chai.
9. Off-menu: menu_item_id null, confidence <= 0.6, heard_as as heard; suggestion is the exact menu item name only when the heard word sounds like it (spelling similarity >= 0.6), otherwise null.
10. On-menu lines: confidence >= 0.75, and >= 0.9 only when both item and quantity are clear.
11. heard_as is the customer's own word for the item, as transcribed (script kept).
12. After an operator question or offer: yes applies it to the item asked about, no changes nothing, 'yes but X' applies X.
13. Only act on an operator line the customer is answering: recent (under ~30 s) and relevant. Old lines (over ~60 s) or lines meant for someone else change nothing.
14. A non-order turn returns the previous lines exactly, unchanged.
15. Operator words that leak into customer_said (bleed-through) and background chatter are not the customer's order.
16. language is the customer's language. Text with no Indic script is english; otherwise the language must use the script in the text (Devanagari: hindi/marathi, Bengali script: bengali/assamese, Arabic: urdu).

## Notes

- **Style examples:** `data/asr_style_examples.json` holds hand-written
  examples shaped like Saaras v4 `codemix` output. Swap in transcripts of real
  recordings (same shape) for better realism.
- **How `operator_recent` behaves in the app** (`server/app/counter.py`):
  - it holds the last 3 of a 10-line buffer, oldest first, with `seconds_ago`
    rounded to 0.1 s;
  - there's no age limit;
  - it is shared by every customer at the counter.

  That's why rule 13 and the `stale_operator_context` scenario exist.
- **Free-tier privacy:** Google may use prompts sent on the free tier to
  improve its products. Everything sent here is synthetic.
