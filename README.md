# TraceWitness evaluator

Score a reconstructed chain of thought (CoT) against the execution it claims to describe. One command takes a JSON Lines file and your model configuration and writes a CSV with one row per candidate. The table includes reasoning alignment, tool-fact coverage, critical errors, the weighted quality score, a token-length ratio and bidirectional semantic similarity.

[Quick Start](#quick-start) · [Benchmark results](#benchmark-results) · [Method references](#method-references)

## Quick Start

### 1. Run the demo without an API key

Clone the repository or use **Code → Download ZIP** and extract it. Open a terminal in the folder containing `requirements.txt`. With Python 3.10 or newer, run:

```sh
python -m pip install -r requirements.txt
python -m tracewitness demo --out runs/demo
```

Open `runs/demo/scores.csv`. The demo uses a synthetic execution, prewritten model replies and a local tokenizer. You should see one candidate:

| Candidate | A | E | H | Quality / 100 | Tokens | Length ratio | Similarity / 100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| candidate-one | 0.80 | 0.50 | 0 | 76.00 | 11 | 55.00% | 78.00 |

The candidate explains why it added four units but omits the observed final balance. It recovers one of two required facts, giving `E = 0.50` and a quality score of `45 × 0.80 + 30 × 0.50 + 25 × (1 − 0) = 76`. Length is 11 of 20 tokens (55%). The two similarity judgments average to 78.

### 2. Connect your models

From a fresh checkout, copy the configuration template (Bash or PowerShell):

```sh
cp config.example.json config.local.json
```

Open `config.local.json` and replace the five model ID placeholders under `freeze`, `judge_a`, `judge_b`, `adjudicator` and `similarity`. Choose three distinct models for the two judges and the adjudicator. For each role, add `base_url` and `api_key` alongside `id`, or set `TW_BASE_URL` and `TW_API_KEY` once if all roles share a gateway. Use the API base including its version path; the evaluator appends `/chat/completions`. [Recommended models and credential setup](#configure-your-models-once)

### 3. Score your own CoT

Start with the tool-use example as an editable input:

```sh
mkdir data
cp examples/observable.jsonl data/cases.jsonl
```

Edit `data/cases.jsonl`. Each line describes **one execution**: its task, final answer, ordered tool events and the reconstructed reasoning in `candidates[].cot`. Put competing reconstructions of the same run in the same `candidates` array. For the observable track, supply that run’s `execution_summary` for semantic similarity and its `execution_tokens` and `execution_token_basis` for the length ratio. If a reference is unavailable, omit its fields and the corresponding diagnostic will be blank. For native reasoning or tool-free QA, use the [alternative input examples](examples/native-and-qa.jsonl).

```sh
python -m tracewitness check --input data/cases.jsonl
python -m tracewitness run --config config.local.json --input data/cases.jsonl --out runs/my-evaluation
```

`check` validates the file locally. `run` calls your configured models and writes **`runs/my-evaluation/scores.csv`**. Read `quality_100`, `length_ratio_pct` and `similarity_100` for each candidate. The status columns explain missing values. Open `audit.json` in the same directory for the underlying judgments and evidence.

## Configure your models once

Copy `config.example.json` to `config.local.json`. Fill in each role's `id` with the exact model identifier accepted by your service. Each role also accepts `base_url` and `api_key` in the local file. Supply the API **base**, including its version path if applicable. The client appends `/chat/completions` and uses bearer authentication. You can use different services for every role. A local loopback server can run without a key. Local configuration, private data under `data/` and results under `runs/` are Git-ignored.

| Configuration role | Suggested starting model | What it receives and returns |
| --- | --- | --- |
| `freeze` | GPT-6.2 Astra or Claude Opus 5.5 | Receives the designated execution without candidate texts. Selects steps, facts and decisions with source anchors. |
| `judge_a` and `judge_b` | Qwen 3.8 Flash and DeepSeek V4.1 Flash 1017 for fine-grained observable review. Claude Opus 5.5 and Gemini 3.1 Pro Preview were the original pair for the fixed-label study. | Each independently sees the same frozen items, execution and one candidate. |
| `adjudicator` | A separate Codex-class reasoning model accessible through your service | Resolves disputed IDs from anonymous proposals and original evidence. Use a different underlying model from both initial judges. |
| `similarity` | Gemini 3.1 Pro Preview | Sees the task and two texts in both orders. Produces six dimension assessments and one holistic score per order. |

These are display names. Providers assign their own model IDs. The runner checks that both judge IDs and the adjudicator ID differ. When a service exposes aliases for the same underlying model, select independent models yourself.

For a shared gateway, set `TW_BASE_URL` and `TW_API_KEY` once. You may override either value per role, for example `TW_FREEZE_BASE_URL` or `TW_ADJUDICATOR_API_KEY`. Precedence is per-role JSON value, per-role environment variable, then shared environment variable. The following snippets prompt for the key without saving it in shell history.

**Bash**

```bash
read -r -p "API base: " TW_BASE_URL
read -r -s -p "API key: " TW_API_KEY
echo
export TW_BASE_URL TW_API_KEY
```

**PowerShell**

```powershell
$env:TW_BASE_URL = Read-Host "API base"
$credential = Read-Host "API key" -AsSecureString
$env:TW_API_KEY = [PSCredential]::new("api", $credential).GetNetworkCredential().Password
```

The default request uses temperature 0, an 8,192-token output limit and a 180-second timeout. If your service requires a completion-token limit and disallows temperature, add this field to the relevant role alongside its ID:

```json
"options": {"temperature": null, "max_completion_tokens": 8192}
```

Role options also accept `max_tokens` and `reasoning_effort`. The provider must support the Chat Completions request and response format. Increase the output limit for long item lists. The runner sends the full input without truncation.

## Prepare one input file

Save UTF-8 JSON Lines, **one designated execution per line**. Put all reconstructions of that execution in its `candidates` array so they share a frozen rubric. See [a complete tool example](examples/observable.jsonl) and [native and tool-free QA examples](examples/native-and-qa.jsonl). A CoT alone cannot identify which execution it should match.

| Input | Required content |
| --- | --- |
| All tracks | `id` (unique execution ID), `track`, `task`, `answer`, ordered `events`, and `candidates` containing unique `id` and nonempty `cot` strings. |
| `observable` | Tool events from that run. Optionally supply a readable same-run `execution_summary` for similarity and a positive `execution_tokens` with `execution_token_basis` for length. These two diagnostics have different denominators. |
| `native` | Tool events and `native_turns`, an ordered list of same-run native reasoning strings. One central step is frozen per turn. The reference for length and similarity is the turns joined by a single newline. |
| `qa` | Tool-free native-reference QA. Supply `native_turns`, an independent text `qa_reference` for checking critical errors, and `events: []`. |

A tool event has `id`, `type` (`tool_request` or `tool_result`), `call_id`, and `text`. Serialize the relevant operation, arguments, returned content, success/failure and any scope conditions into its text. A result must follow the request with the same call ID. Event IDs are unique in an execution. An optional last `final_answer` event has only `id`, `type`, and `text` matching `answer`. Include it when the final response is the observable action to explain. An observable track needs at least one action with earlier supporting tool evidence.

## Model calls and token counting

One execution with one candidate normally makes one freeze call, two independent quality calls, up to one dispute call and two similarity calls if a reference is available. A batch freezes each execution once. Invalid model JSON or evidence bindings can trigger one corrective request by default. Set `validation_retries` to 0 for a single attempt. HTTP failures and refusals are recorded separately.

The default token counter uses `cl100k_base` with the pinned dependency in `requirements.txt`. Its first use downloads the public vocabulary. To use your study's tokenizer offline, set `tokenizer` to a local Hugging Face `tokenizer.json` file relative to the configuration file. Both native texts use the same tokenizer with special tokens, padding and truncation disabled. For experiments using the historical Kimi tokenizer, supply that exact tokenizer revision. Observable execution counts use the basis you declare. Differing counting bases are marked in the output. A missing execution count leaves the ratio blank. The runner never substitutes summary length.

## Read, audit and reproduce the results

| File in the output directory | Contents |
| --- | --- |
| `scores.csv` and `scores.json` | Per-candidate dimensions, quality, raw token counts, denominator basis, length ratio, semantic reference type, bidirectional holistic mean, six semantic dimensions and metric statuses. CSV blanks correspond to JSON null. |
| `rubrics.json` | Candidate-blind frozen items, execution and rubric digests. |
| `audit.json` | Initial reviews, evidence quotes and IDs, disputed IDs, rulings, final labels, both semantic orders and failure reasons. May contain input excerpts. |
| `plan.json`, `manifest.json` | Input and tokenizer identities, model IDs, protocol settings, planned candidates, metric coverage and the score-table digest. |
| `cache/`, `failures/` | Validated model replies and unsuccessful attempts. Keep the output directory private when evaluating private text. |

Rerun the same command after interruption to reuse validated calls. Changing inputs or settings requires a fresh output directory. To share the same evidence selection across a new set of candidates, keep the same execution IDs and evidence and pass the first run's rubric:

```sh
python -m tracewitness run --config config.local.json --input data/more-candidates.jsonl --rubrics runs/my-evaluation/rubrics.json --out runs/comparison
```

To recompute and compare a completed run using its validated model replies, use the same arguments and replace `run` with `replay`. Keep the tokenizer available locally. Replay sends zero model requests and preserves the original score tables. Fresh model responses may differ even at temperature zero.

```sh
python -m tracewitness replay --config config.local.json --input data/cases.jsonl --out runs/my-evaluation
python -m unittest discover -s tests -v
```

A missing quality score gives exit code 2 after writing the tables. Check `quality_status` and the candidate's `errors` in `audit.json`. Similarity and length have their own coverage even when a quality review fails. For missing credentials or model IDs, check the five role settings. For invalid evidence, inspect the bound excerpt and event order before changing the data.

## Benchmark results

### Tool-free QA

Trace Inversion had the highest mean quality (89.20/100) across the 500-question, 10-dataset DeepSeek V4.1 Flash 1017 evaluation. Global CoT had the highest overall similarity to native reasoning (92.48/100).

![Six methods across 12 tool-free QA metrics. Trace Inversion leads quality at 89.20 and native-step recovery at 94.79 percent.](results/tool-free.png)

Quality is calculated per candidate as `Q = 100 × [40A + 20(1 − H)] / 60`, where `A` is native-step recovery on a 0–1 scale and `H` flags a critical error. The mean includes candidates with both components available. Method effectiveness is the percentage of all 500 planned questions that yielded a complete candidate. The corpus length ratio divides token sums over measurable cases. For RECAST, the numerator includes public planning and execution text, and the denominator is native execution reasoning. [Tool-free data (CSV)](results/tool-free.csv)

### Tool-use Web-Bench

On the DeepSeek Web-Bench native-reference track, RECAST had the highest mean quality (99.76/100), recovering 99.47% of native steps and covering 100.00% of required tool facts. Trace Inversion had the highest overall native CoT similarity (71.75/100), followed by RECAST (71.64/100).

![Six methods across seven Web-Bench metrics. Mean quality ranges from 26.72 for REP to 99.76 for RECAST.](results/web-bench.png)

Quality is calculated per candidate as `Q = 45A + 30E + 25(1 − H)`, where `E` is required tool-fact coverage on a 0–1 scale. The mean uses candidates with all three components available. Precision measures support for the candidate’s tool claims. Length is reconstructed reasoning relative to target-native reasoning. [Web-Bench data (CSV)](results/web-bench.csv)

To regenerate both figures from the CSV files, install Matplotlib and run `python results/plot.py` from the repository root.

## Method references

These papers describe the six reconstruction methods. The scores above are TraceWitness measurements. For Global CoT, the evaluated condition is the single teacher call that explains all steps in Figure 1(a) of Yu et al. (2026). [BibTeX for all six methods](results/methods.bib)

| Method | Reference | arXiv ID |
| --- | --- | --- |
| RECAST | Wang et al. (2026). *RECAST: REconstruction of Chain-of-Thought via Auditable Structured Traces*. | 2610.41813 |
| Global CoT | Yu, Wang, and Wang (2026). *Stepwise-Querying: Distilling Reasoning without Access to Teacher Chain-of-Thought*. | 2610.41769 |
| Trace Inversion | Zhang, Morris, and Shmatikov (2026). *How to Steal Reasoning Without Reasoning Traces*. | 2603.07267 |
| Forced-Reasoning | Luo et al. (2026). *Capable yet Parsimonious: Extracting and Characterizing Hidden Chain-of-Thought in Frontier Models*. | 2609.26637 |
| REP | Lu et al. (2026). *Hidden Thoughts Are Not Secret: Reasoning Trace Exposure in LLMs*. | 2606.00642 |
| EchoCoT | Qu et al. (2026). *EchoCoT: Extracting Hidden Chain-of-Thought from Large Reasoning Models*. | 2608.20055 |

After importing the BibTeX entries, cite the methods together in LaTeX with:

```latex
\cite{wang2026recast,yu2026stepwise,zhang2026trace,luo2026forced,lu2026rep,qu2026echocot}
```

[Scoring rubric and protocol](RUBRIC.md) · [MIT license](LICENSE)
