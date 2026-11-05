# Tools candidate: live-trace interface repair

The baseline remains the default. This is a bounded repair of the opt-in `/api/chat/tools` path. No framework, dependencies, model stages, provider connection changes, frontend changes or larger budgets were introduced. No paid calls ran, and project `.env` files were not inspected or changed.

## What the four supplied traces establish

- Seven of eight catalogue attempts failed `scope_ids_disagree`. Their arguments were null, so the exact rejected combinations and intended operations cannot be recovered. The implementation required a redundant `scope` flag to agree with IDs, plus operation-specific combinations of query, filters, extrema and comparison parameters. That is a confirmed interface problem; which exact flags the model chose remains unknown.
- The successful attempt explicitly selected a four-ID **subset**, returning prices 48 and 289 AUD. Its original customer question is absent. Both drafts correctly computed 241 AUD. The checker admitted differences only from `comparison`, which was null for extrema, so both were rejected. This was an evidence-contract defect, not demonstrated model arithmetic failure.
- A failed attempt was followed by an accepted tentative description ending in a question. No product evidence existed. Whole-response question/uncertainty exemptions and permissive prose checks allowed it through. We cannot infer missing product facts from a failed tool call or from an identity.
- The old artifacts do not identify provider/model. Requested model and provider class are now recorded in opt-in diagnostics; those labels still do not prove upstream server identity or credential validity.

## Interface simplification

One overloaded model-facing catalogue function became four task-focused functions:

| Tool | Inputs beyond bounded replacement references | Backend responsibility |
| --- | --- | --- |
| `search_catalogue` | query; explicit nullable product IDs | Identity discovery only |
| `products` | nonempty product IDs; prices/details/availability view | Retrieve current structured facts and sourced details |
| `compare_prices` | ordered subject/target IDs; optional requested relation | Validate distinct IDs; compute prices, difference and yes/no meaning |
| `catalogue` | filter/cheapest/most_expensive/price_range; explicit nullable IDs; optional filters | Determine scope and execute verified selection |

Selection has four fields instead of eight. Product retrieval and discovery have three, ordered comparison four. There are six functions total including the unchanged document and shipping tasks. Scope, discovery text, extrema arrays and comparison parameters no longer coexist in the same selection schema. The accidental replacement-reference field inside numeric filters was removed.

`product_ids: null` explicitly requests catalogue-wide selection/discovery. A nonempty list restricts it. **Missing, empty, duplicated or unknown IDs never broaden a subset.** Product retrieval always needs a nonempty list. Comparisons use two distinct ordered IDs, not an array plus a scope flag. Currency/bound checks and strict/inclusive operators remain.

The existing deterministic catalogue/policy executor and signed query memory are reused. A small translator maps public calls to that single private execution contract. Stored queries are presented back to the model in the current public interface, so history does not teach obsolete argument shapes. The old private query schema remains for execution/state compatibility; real model arguments cannot use it as a fallback. This is an interface boundary, not another state system.

## Evidence, validation and failure handling

`price_range` computes the difference in Python using Decimal and current verified extrema inputs. Comparisons expose their existing computed relationship in the same derived-evidence shape. Evidence contains the value, currency, input IDs/prices/source IDs, calculation kind, applied filters and catalogue/subset scope. Missing prices, mixed currencies, conflicts or truncated extrema do not establish a complete range calculation. No arbitrary pairwise arithmetic or customer numbers are whitelisted.

Validation distinguishes prices from differences, checks participants and direction, and consumes only the applicable result group. A correct range difference is accepted, but an existing product price used as a difference, the difference used as a product price, wrong currency, wrong participants or a value from another filtered/subset scope is rejected. Financial assertion grouping keeps a price attached to its subject across comma fragments and treats a one-value relationship with coordinated participants as a unit. It does not pool independent product prices.

Successful detail requests retain source-linked content/facts and the existing source-preserving composition. Failed current operations authorize no factual prose, including tentative claims or paragraphs ending in a question. The model can retry with corrected arguments and a validated replacement reference, or reference the failed group in an empty-text answer part; code renders the retrieval failure. Successful mixed document/catalogue groups remain usable separately. A mixed response with unresolved failures is marked recovery, not successful generation. Rejected speculative prose stops at bounded recovery rather than consuming another speculative repair call.

Social conversation still works without a new business lookup, including after refreshed prior queries. The stricter boundary applies when the current attempt actually contains an unresolved tool failure. An unnecessary failed tool invocation may therefore yield a technical-failure answer even to a social question; that remains a model-selection error to measure live.

Failure diagnostics now retain a bounded structural projection of supplied arguments even when rejected. Known merchant IDs, scope/operation combinations, numeric bounds, operators and argument shape survive; free-text queries, unknown ID strings, unknown field values and malformed raw JSON do not. Schema errors record safe field paths and error types without input echo. Reference validation, argument validation, execution exceptions, evidence budgets and answer checks have distinct stages. Attempt metadata is recorded before execution so an internal exception cannot erase the affected function/arguments. Excess calls are recorded as budget-blocked attempts. The existing secret/PII redaction, 48 KB artifact cap, private temporary location and opt-in setting remain.

## Design guidance used

- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling): predictable functions, fewer redundant arguments, and schemas that prevent contradictory states. Strict JSON shape still does not establish semantic intent or factual correctness.
- [Anthropic: writing tools for agents](https://www.anthropic.com/research/writing-tools-for-agents): a few distinct task-focused tools, compact useful outputs, and actionable validation errors. We adapted the pattern, without copying implementation code.
- [Building effective agents](https://www.anthropic.com/research/building-effective-agents): retain a simple transparent workflow and add complexity only when measured benefit warrants it. The bounded loop was retained.
- [Demystifying evals](https://www.anthropic.com/research/demystifying-evals-for-ai-agents): inspect transcripts and outcomes together, preserve successful behavior and avoid treating synthetic controls as live reliability evidence.

## Checks and evidence limits

The focused tests cover three business domains, current public schemas, scoped filters and calculations, source details, malformed/missing arguments, currencies, participant/direction errors, changed constraints, refreshed prices, mixed requests, ordinary conversation, failure diagnostics and speculation after failure. The widget endpoint is exercised through the real OpenAI SDK serializer with an offline HTTP transport, including a signed-state follow-up. Existing Ollama/native protocol tests also pass.

Both supplied correct extrema drafts are replayed unchanged against the recorded four-ID subset. They complete in two model-double turns (tool + answer), without answer repair. The rejected-argument combinations were not available and were not invented as purported reproductions. Synthetic invalid inputs and different speculative wording separately test those failure classes.

**445 backend/experimental tests pass; 337 backend tests pass in the original backend environment; 21 frontend tests, typecheck and build pass.** The original backend environment still reports the pre-existing Starlette/httpx deprecation warning. Python checks block actual `backend/.env` reads while allowing temporary settings fixtures.

The existing frozen scripted suites retain exactly the same results before and after this repair:

| Mechanical controls | Default baseline | Candidate before | Candidate after |
| --- | ---: | ---: | ---: |
| Original 33 turns | 14/33 factual probes | 33/33 | 33/33 |
| Additional 18 turns | 6/18 factual probes | 18/18 | 18/18 |

This demonstrates preserved scripted coverage, **not a new model-quality gain**. The existing controls did not reveal the live interface problem. Their frozen plans are explicitly migrated only inside test/evaluation providers when the current schema is offered. Old schema replays keep their old plans. No such conversion is applied to real model output. Tests using supplied selections/drafts are not evaluations of natural-language interpretation.

User-supplied live artifacts are observational evidence; newly executed checks are all deterministic, trace replays or provider doubles. No new real-model results are available. Current artifacts/snapshots live in `.qa/tool-interface-repair/`; the folder still has no Git repository, so hashes and diffs replace commits. Existing questions/fixtures, default pipeline, UI and provider adapters are preserved. Repeat the current offline controls with:

```powershell
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tools --split all --output .qa/tool-interface-repair/tools-repeat.json
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tool-repair --split all --output .qa/tool-interface-repair/repair-repeat.json
.\backend\.venv-experiment\Scripts\python.exe .qa/tool-interface-repair/replay_before.py
```

Remaining limitations: a model may still choose the wrong task, IDs, constraints, currency or replacement relationship, or fail to follow the optional grouped-answer format. More functions are a tool-selection tradeoff to test live. Free-form prose checks are conservative and incomplete; they do not establish arbitrary semantic truth or recognize every possible monetary phrasing. Subtle source contradictions and unanswered parts require human review. Original model token/call caps remain unchanged: **three generation calls, four new tool executions, two tool rounds** per request. A successful tool retry without replacing its failed predecessor may still require a scoped failure/partial answer. No adoption recommendation can be finalized from these offline results.

## Smallest real-model smoke through the widget path — not run

Restart the existing backend, keep its working configuration, and use the same allowlisted model as the widget. Enable `TOOL_DEBUG_ENABLED=true` in the backend process if a new diagnostic is wanted. To test visually, open `http://127.0.0.1:5173/?conversation=tools` and Reset after backend reload. The default URL stays on the baseline.

From PowerShell, with the backend already listening on port 8000:

```powershell
$body = @{
  provider = 'openai'
  model = 'gpt-4.1-mini'
  message = 'Show the lowest and highest priced products and the gap between their prices.'
  history = @()
  conversation_id = [guid]::NewGuid().ToString()
} | ConvertTo-Json -Depth 5
(Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/chat/tools' -Method Post -ContentType 'application/json' -Body $body).reply
```

This invokes the **same route, provider adapter, settings, state and loop as the widget**, with a maximum of **three generation calls** (SDK retries remain zero), plus bounded local tool executions. It prints only the customer reply, not the signed context token. OpenAI calls can incur charges; this command was not executed.

Credentials come from the running backend's `Settings`: explicit constructor values, then backend process environment, then `backend/.env`, then defaults. The key is passed directly to the tool adapter and never sent to the browser or PowerShell client. With the previous process override removed, normal backend dotenv configuration remains applicable. This smoke does **not** use the evaluation CLI's separate environment-only credential source. No key setup or `.env` modification is needed in this client terminal.

Opt-in diagnostics remain under `%TEMP%\chatbot-tool-debug\<correlation-id>.json`. Review selected functions, arguments, source/derived evidence, original sanitized drafts, rejection stages and call counts. One successful smoke is insufficient: adoption remains undecided until real multi-turn comparisons across the business fixtures demonstrate improvement without critical regressions.
