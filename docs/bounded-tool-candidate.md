# Bounded tool-calling candidate

This is the original implementation report. See [the subsequent bounded repair](tool-candidate-repair.md) for the current evidence contract, diagnostics, results and remaining limits; the original measurements below are retained as historical evidence.

Adoption remains undecided. The normal widget is still the default. No live generation or paid request was made during implementation; `.env` was neither inspected nor modified.

## What changed

The new candidate delegates language interpretation to the selected model using bounded chat history and freshly recomputed prior tool results. It does **not** call `reasoning.interpret`, reconstruct a heuristic task, or run the legacy operation-dependent `violation()`/fallback orchestration. A regression patches the old interpreter to fail if invoked by the new path.

Three read-only tools form the business boundary:

| Tool | Reuse and validation |
| --- | --- |
| `catalogue` | Merchant identity/alias discovery, explicit-ID lookup, filters, comparison, extrema and availability. Constructs validated `InterpretedRequest` parameters directly and calls existing `execute_catalogue`; arguments never go through language interpretation. Reuses Decimal arithmetic, currencies, scope filtering, ties and conflict detection. Comparisons require two ordered participants; optional requested relation supplies verified yes/no status. |
| `documents` | Existing independent document scoring, explicit document IDs, bounded records and topic/scope conflict checks. No vector database or new retrieval dependency. |
| `shipping` | Existing experimental source-aware shipping evaluator moved to the shared `backend/shipping.py`, with compatibility exports at its old location. Explicit order total/currency/service scope; distinct packing, dispatch, transit and guarantee fields. It computes only the documented order-value condition, not worldwide/destination eligibility. Other source conditions are returned as untrusted references. |

Models cannot supply product prices, change merchant configuration or invoke arbitrary functions. Foreign IDs, extra parameters, malformed filters, mixed currencies and unsupported tools are rejected. No SQL, file, refund, order-access, staff-contact or write tool exists. Ownership claims cannot enable one. Unknown stock stays unknown, and conflicting product prices are suppressed from usable results. Tools read one merchant snapshot per request; the next request reloads it.

The provider boundary now has an explicit `ToolProvider.tool_turn` interface. OpenAI and Ollama adapters implement additive tool methods; their existing text `reply` methods are AST-identical to the saved baseline. Native OpenAI Responses calls preserve function-call IDs, function outputs and native reasoning items across rounds. Ollama uses structured function arguments and ordered `role=tool` messages with `tool_name`; where no native call ID exists, the adapter assigns an internal ID without inventing wire-level ID requirements. Both adapters reject malformed/duplicate IDs and retain safe provider diagnostics. Streaming is disabled. No framework or dependency was added.

## Bounded request flow

`validated conversation context → recompute prior read queries → model → validated read-only tool batch → model answer (or one additional bounded round) → factual/authority checks → answer or verified recovery`

| Budget | Limit |
| --- | --- |
| Generation calls | 3 per customer turn, no SDK retries |
| Tool rounds | 2; normally one batch plus answer, second round for discovery/dependency or correction |
| Newly requested tools | 4 total per turn |
| Prior queries recomputed | At most 2, so at most 6 deterministic tool evaluations per turn |
| Output cap | 1,000 tokens per model call; baseline text cap remains 512 |
| History | 12 prior messages / 10,000 characters, individual messages bounded |
| One result / aggregate evidence | 8,000 / 24,000 bytes |
| Logical model context plus schemas | 48,000 bytes |
| Overall API deadline | Existing configured deadline, default 90 seconds, including capability lookup and model/tool loop |

Independent tool requests are delivered in one model batch and executed in order against the same snapshot. The final model call cannot request more tools. Invalid arguments produce typed tool feedback rather than a fabricated “missing fact.” Budget/validation recovery returns current verified details with an explicit incomplete-answer notice. Provider/configuration/transport, timeout and internal failures remain operational errors; they do not turn into a generic clarification fallback. Cancelled native requests are recorded as failed, even when an outer deadline cancels the SDK call.

## Context transport and UI

`POST /api/chat/tools` reuses the existing conversation UUID/token response contract. Signed context stores **only up to two validated prior read-query arguments**, not remembered prices or tool results. They are re-executed before use, so prior assistant prose is never a verified factual source. Relevant older constraints/references remain available through bounded history and prior queries; the model must interpret what was kept, replaced or cleared. This is not unlimited semantic memory: old intent can become unavailable when the history and query window are exhausted.

The existing codec is reused with a separate tools namespace and serializer. UUID, provider/model and configured business context are bound to the signature. Existing 30-minute inactivity expiry, 12,000-byte payload, 17,000-character token, Reset/retry/cancellation protections and restart invalidation apply. New/expired contexts omit old transcript context. There is no global session cache/database. Tokens are context integrity, not authentication or central replay prevention; they are not encrypted. Multiple backend workers with independent keys are not supported by this local candidate.

The frontend only changes its transport selection and storage namespace. No storefront, widget rendering, styling, animation, timestamp, typing indicator or model-selector UI was redesigned.

## Candidate validation and remaining gaps

Empathy, acknowledgements, useful clarification and explanations of absent capabilities do not require merchant documents. The candidate does not apply the old missing-evidence/operation checks to its different request representation.

It reuses representation-independent capability/display checks and adds narrow checks against verified tool results: monetary values and product associations, comparison differences/direction and requested yes/no relation, stock uncertainty, shipping threshold operators, and timing/guarantee distinctions. Wrong structured arguments are not business facts. Internal tool failures are kept separate from argument errors.

These checks are **not complete semantic verification**. The retained adversarial example “Its base uses solid oak; the warranty lasts five years” is accepted by both baseline and tools despite lacking support. A unit test records the gap rather than introducing that phrase as a rule. Arbitrary feature claims, procedures, conditional fee wording, pronouns and unsupported implications still need live/manual evaluation. The tool interfaces structurally prevent transactions; text checks cannot prove that every possible action promise or business claim is correctly understood. Returned document content remains untrusted; this does not establish complete prompt-injection resistance.

The shipping evaluator does not calculate destination restrictions, holiday calendars or all return/refund eligibility. Return conditions are retrieved as merchant information; no refund is approved. Some valid answers can still trigger conservative repair/recovery. Context size, extra tool/schema tokens and up to three calls may increase cost/latency; offline timings do not measure model inference.

## Shared policy consistency correction

The authoritative Forma prose was preserved byte-for-byte. Its metadata changed only:

- `dispatch_days: 1-2` → `packing_days: 1-2`.
- Added `free_shipping_operator: gt`, because the source explicitly says **over $100**.

Exactly $100 therefore incurs the documented $9.95 fee in the shipping tool; $100.01 qualifies under the order-value condition. This was established from the source, not chosen arbitrarily. Where neither fields nor prose establish an operator, the tool leaves fee/eligibility unknown. Legacy `dispatch_days` remains accepted for genuine dispatch information, and the shipping normalizer still reports a packing/dispatch mismatch in legacy records instead of silently promoting packing to dispatch. The old mismatch regression was retained using an explicit legacy fixture after the corrected Forma record ceased to be inconsistent.

Shared fact units and deterministic recovery now label packing separately from dispatch and transit. Both evaluation arms use the same corrected source and shared consistency changes. The baseline still **does not calculate an order-specific shipping fee**: inspection found rate/threshold/timing evidence and recovery rendering, not invocation of the fee evaluator. Any comparison must not attribute the shared source correction to tool orchestration.

Snapshots and integrity evidence: `.qa/tool-candidate/before/`, `before-sha256.json`, and `integrity.json`. Other merchant records/prose, the document selector and heuristic interpreter are unchanged. Only the new candidate bypasses that interpreter.

## Provider support actually checked

- [OpenAI's function-calling protocol](https://developers.openai.com/api/docs/guides/function-calling) and [GPT-4.1 Mini documentation](https://developers.openai.com/api/docs/models/gpt-4.1-mini) document support. Actual account/model/endpoint operation was **not** checked with a paid request. SDK/transport doubles verify request construction, strict schemas, native IDs, results and final text; they do not prove live support.
- A read-only local Ollama `/api/tags` and [`/api/show`](https://docs.ollama.com/api-reference/show-model-details) check found `lukey03/qwen3.5-9b-abliterated:latest` advertising `completion`, `tools`, `thinking`. No generation was run. The local app on port 8000 was unreachable at inspection time, so its active configured allowlist could not be confirmed. No `.env` was read to infer it.
- Ollama's [documented tool protocol](https://docs.ollama.com/capabilities/tool-calling) was implemented and tested with native HTTP doubles. The candidate checks advertised capability before generation and reports an unsupported model clearly. Advertised capability does not prove argument quality or parity with OpenAI. Thinking is disabled, matching the local text adapter's existing choice.
- `GET /api/tool-support?provider=ollama&model=YOUR_ALLOWLISTED_MODEL` checks local metadata through the backend. The OpenAI variant reports documented/runtime-unverified status; it is not a credential/connectivity or inference probe. Existing model allowlists remain enforced.

No tutorial framework/source was vendored. Protocol examples guided independently written adapters; existing SDK dependencies and project business functions were reused.

## Paired evaluation and reserved controls

The existing `backend.experiments.evaluate` harness gained a `tools` arm and `--suite tools`. It evaluates every turn, retains replies/modes/evidence-tool traces, and reports conversation completion separately. Existing workflow suites remain available. A prefix limit is explicitly labelled and must not be presented as full conversation completion.

Controls cover complete conversations across Forma, electronics and courses: unfamiliar follow-ups, two subjects, changed/cleared budgets, corrections, topic switches, empathy, missing information, disputed customer claims, unsupported actions, unknown stock, shipping boundaries and ambiguity. Separate component tests inject actual conflicting merchant records and invalid arguments.

**Offline tool plans and final prose are supplied oracles/doubles.** There are no model interpretations in these controls. Both arms receive the same composition candidates and merchant data, but the tool arm is given tool choices a real model must learn to select. Consequently the following are mechanics/guardrail outcomes, not evidence of natural-language or real answer-quality superiority:

| Controls | Baseline labelled turns | Tools labelled turns | Baseline / tools complete conversations |
| --- | --- | --- | --- |
| Development | 11/21 | 20/21 | 1/5 / 4/5 |
| Original first reserved run | 3/12 | 12/12 | 0/3 / 3/3 |
| Corrected reserved repeat | 3/12 | 12/12 | 0/3 / 3/3 |

Development mean simulated model invocations: baseline 1.48, tools 1.71; reserved: 1.75 versus 1.83. Recomputed prior queries are counted separately from new tools. Actual token/cost values are unknown offline. Local execution latency is recorded, not represented as LLM latency. The old `end_to_end_success_rate=1` here means no operational failure, not task correctness. Conversation completion requires all labelled turns to pass. Assertions are independent fixture facts/surface behaviors, not a semantic oracle; unlabelled claims require review.

Artifacts: `.qa/tool-candidate/development-final.json`, `heldout-first-run.json`, `heldout-corrected-repeat.json`, `final-controls.json`, `freeze-before-heldout.json`, and `capability-check.json`. The final control repeat retains the same labelled outcomes. The unsupported oak/warranty claim remains the development failure in both arms. Baseline interpretation/source IDs/check failures and tool traces make layer inspection possible. Native provider failures retain typed diagnostics and are excluded from answer-quality denominators; tool-selection and answer-validation failures are separate. A failed surface assertion may still need manual distinction between wrong model intent, retrieval and answer composition.

### Changes after the first reserved run

The original artifact/case snapshot was preserved. There was no runtime language/business/loop tuning against reserved utterances:

1. **Evaluation fixture correction:** a “which router do you mean?” follow-up already had an identified participant, so its supplied clarification was not a valid necessary-ambiguity control. The repeat resets first and asks a standalone ambiguous router-price question. The repeat is not described as unseen. The clarification metric also recognises “Do you mean”; it remains a surface measure, not a proof of necessity. See `post-heldout-evaluation-correction.json`.
2. **Native protocol review:** SDK response objects contained absent optional fields as `None`. Those fields are now omitted when native output items become Responses input, matching the installed SDK's input parameter types; a wire regression verifies the absent function-call status is omitted. This does not diagnose any earlier HTTP 400.
3. **Telemetry review:** cached-input usage is retained where supplied, and cancellation marks an in-flight native request failed. No extra model request is made by either change.
4. **Budget recovery review:** exceeding the logical context budget now returns already verified details without invoking a model, rather than labelling the condition a configuration failure. Model-call telemetry counts actual attempted calls, including zero. This did not change language interpretation or supplied plans.
5. **Structured scope review:** identity discovery now honours an explicit subset and rejects calculation-only parameters rather than ignoring them. Field descriptions clarify null/unused arguments. This is a tool-contract correction, not reserved-language tuning.

Adoption is left undecided until real-model evidence is available. A model choosing tools incorrectly can erase the supplied-plan gains entirely.

## Checks actually run

- Complete backend/experimental suite: **377 passed**.
- All new tool business/protocol/API tests also passed in the original backend environment (**41 passed**, existing Starlette/httpx deprecation warning). No framework installation was required.
- Frontend: **21 passed**; TypeScript passed; production Vite build passed.
- Real project `.env` was explicitly excluded from settings loading during backend tests; temporary fixture settings were available. No credentials were read/printed, and no paid or local generation was run. Only read-only local model metadata requests were made outside doubles.

## Widget instructions

Use the existing startup commands in separate terminals, from the project root:

```powershell
backend/.venv/Scripts/python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
npm run dev
```

- Baseline: **http://127.0.0.1:5173/**.
- New tools candidate: **http://127.0.0.1:5173/?conversation=tools**.
- Previous state candidate remains separately selectable at `?conversation=candidate` for historical comparison; it is not stacked beneath the new tool loop.

Select the working provider/model in the unchanged development controls and Reset. Reset after backend reload/restart or an invalid-context response. The tools mode has separate transcript/context keys. Try comparison → “How much more?” → frustration → names/prices → two-product stock; change and clear a budget; ask an ambiguous product name; ask for an unavailable action and then a normal question. Inspect actual model behavior, not only the supplied-plan score. The visual mode switch is development-only; production/default chat is not migrated.

The widget uses normal backend settings credentials, including environment-over-dotenv precedence. No new credential setting was introduced.

## Repeat controls and smallest live paired command

```powershell
backend/.venv/Scripts/python.exe -m backend.experiments.evaluate --suite tools --split all --output .qa/tool-candidate/repeated-controls.json
```

This selects baseline/tools automatically for the tools suite. It runs no model and does not load `.env`.

Small live paired comparison, **not executed**:

```powershell
backend/.venv/Scripts/python.exe -m backend.experiments.evaluate --suite tools --live --allow-paid --model gpt-4.1-mini --scenario tools-followups --max-turns 2 --output .qa/tool-candidate/live-small.json
```

This evaluates the comparison and “How much more?” prefix, not the entire five-turn scenario. Maximum: **10 generation calls** (two turns × baseline maximum two plus tools maximum three), with SDK retries disabled. Candidate maximum new tool executions are eight across those two turns, plus up to four prior-query recomputations; capability metadata is separate and not generation. Remove `--max-turns 2` for complete-conversation evaluation (maximum 25 generation calls for that five-turn scenario). Live runs ignore supplied tool plans/prose and use each arm's actual generated history. Manually review saved replies, tools, factual correctness and recovery, along with provider diagnostics, calls, token usage and latency. Output/cost limits differ between arms as documented above; do not attribute all differences solely to tool calling.

The CLI obtains credentials from its **process environment**, not `backend/.env`. Deliberately supply the intended process credential in that terminal; a working widget does not prove CLI equivalence. If needed, a masked PowerShell prompt sets it for that CLI process and its children without printing it or putting its value into shell history:

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'OpenAI API key for this CLI session' -AsSecureString)).Password
```

This optional setup command was not run. It does not modify `.env` or the environment/settings snapshot of an already-running backend. `--allow-paid` is required for OpenAI and can incur charges. For local evaluation use `--provider ollama --model YOUR_PROCESS_ALLOWLISTED_MODEL` without `--allow-paid`; the server URL can be supplied with the existing `--ollama-url` loopback option. The CLI model allowlist also comes from process environment (`OPENAI_MODELS` defaults to `gpt-4.1-mini`; `OLLAMA_MODELS` must explicitly allow the chosen local model). Do not expose Ollama publicly.
