# Isolated Phase 3 workflow experiment

For the subsequent failed live smoke attempt and its separate diagnostics/metrics correction, see [workflow diagnostics](workflow-diagnostics.md). The controlled results below describe the original experiment; they do not diagnose that live failure. No further paid calls were made for the diagnostic change.

## Decision

**Provisional outcome 1: keep the current architecture and consider selected application patterns. Do not migrate the default pipeline.**

The controlled experiment supports explicit conversation state, validated language proposals, task-scoped answer checks and source-aware shipping evaluation. It does not establish that a real model reliably produces those proposals. LangGraph and the plain-Python control produce identical controlled answers, decisions and traces; no accuracy gain can be attributed to LangGraph here. The graph adds dependencies and local overhead. Two adversarial descriptions/contact-procedure probes still fail in both experimental runners. Live GPT-4.1 Mini/Qwen evaluation is required before an adoption decision.

This is an isolated proof of concept, not a replacement support engine or a production-readiness claim. No frontend, default API, provider adapter, merchant data or default dependency was changed. The experiment is available only through a development CLI/Python harness.

## Baseline findings and protection

Before implementation, the checkout passed **176 backend tests, 15 frontend tests, TypeScript and the production build**. The same existing Starlette/httpx deprecation warning was present. The workspace has no Git repository, so working-tree comparison was unavailable. Source hashes for 44 existing backend/test/frontend/data files were recorded under ignored `.qa/workflow-experiment/baseline-sha256.json`; they remain unchanged. The original virtual environment and `backend/requirements.txt` were preserved.

The existing path is:

1. `reasoning.py` recognizes English patterns and reconstructs state from bounded user/assistant history.
2. `catalogue.py` computes verified structured prices, filters, comparisons, availability, extrema and policy applicability.
3. `documents.py` ranks supporting records; `pipeline.py` assembles evidence.
4. `app.py` dispatches the selected provider with grounding instructions.
5. `responses.py`/`answer_checks.py` validate prose, permit one repair under the original deadline, then recover.

Useful boundaries already exist. Remaining problems are not principally document-search failures. Confirmation after a combined answer can lose the requested operations; clarification answers can lose a pending request; mixed legitimate subquestions can become an ambiguous product reference. General questions can be forced through an unsuitable operation. Heuristic prose checks still miss unsupported claims expressed differently.

The merchant source also has a concrete inconsistency: Forma prose documents **packing** within 1–2 business days, but the structured field calls it `dispatch_days`. The default pipeline remains unchanged, including that inconsistency. The experiment reports it, preserves the packing estimate, treats dispatch timing as unconfirmed and never makes it a dispatch guarantee.

## Investigation and design rationale

Official sources studied:

- [LangGraph workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents) distinguishes predetermined workflows from model-directed agents and demonstrates structured model output and routing.
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) documents state schemas, nodes, normal/conditional edges and compilation. Those are the features used here. There is no agent loop, tool executor, durable checkpoint or deployment service.
- [LangGraph package metadata](https://pypi.org/project/langgraph/1.2.19/) and [official project configuration](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/pyproject.toml) establish the pinned package's Python/Pydantic compatibility. [LangGraph's licence](https://github.com/langchain-ai/langgraph/blob/main/LICENSE) is MIT.
- [Haystack pipelines](https://docs.haystack.deepset.ai/docs/pipelines) and [ConditionalRouter](https://docs.haystack.deepset.ai/docs/conditionalrouter) support component graphs and conditional retrieval flows. They could help with a larger ingestion/retrieval system, but do not resolve this project's language-state or factual-verification problems. No retrieval failure justified replacing the current lexical retriever or adding a vector store.
- [Haystack 3.4.1 metadata](https://pypi.org/project/haystack-ai/3.4.1/) supports Python 3.11+ and OpenAI 2.6+; it is compatible with the tested base versions. Its [licence](https://github.com/deepset-ai/haystack/blob/main/LICENSE) is Apache-2.0. It was researched, not installed. Development-branch dependency requirements should not be confused with that release's metadata.
- [Official OpenAI structured-output documentation](https://developers.openai.com/api/docs/guides/structured-outputs) describes Pydantic parsing and refusal/incomplete-output handling. It also cautions that structured responses can contain mistakes. [GPT-4.1 Mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini) documents structured-output support; availability remains account-dependent.
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) documents supplying JSON Schema in `format` and validating the result.

LangGraph is useful for inspectable workflow transitions, branching and a consistent execution trace. Merchant schema, entity authorization, conversation semantics, arithmetic, policy operators, source conflicts, actual capabilities, evidence quality and answer verification remain application-specific. Tidio is only a behavioral reference; no claim is made about its proprietary implementation.

## Experimental boundaries

```mermaid
flowchart LR
  I[Model interpretation] --> T[Validate and transition state]
  T --> E[Verified execution]
  E --> D[Evidence assembly]
  D --> C[Structured answer composition]
  C --> V[Validate answer parts]
  V -->|accepted| A[Reply]
  V -->|rejected| R[One repair]
  R --> W[Revalidate]
  W -->|accepted| A
  W -->|rejected| F[Evidence-based recovery]
  I -->|unusable output| U[Explicit interpretation error]
  T -->|invalid proposal| U
  T -->|ambiguous| Q[Specific clarification; retain pending request]
```

The same node functions run under a plain Python dispatcher for the framework control. The graph has fixed transitions and a recursion limit of 12. A request allows one interpretation call and at most two composition calls under one total timeout. There are no agents or executable model tools.

Files and responsibilities:

| File | Responsibility |
| --- | --- |
| `backend/experiments/schema.py` | Strict untrusted proposals, task-specific arguments, explicit updates, answer parts and validated memory. |
| `backend/experiments/workflow.py` | State transition, existing catalogue/retrieval integration, evidence assembly, composition/check/recovery and both orchestration modes. |
| `backend/experiments/policy.py` | Source-aware shipping normalization, strict/inclusive threshold calculation and source-issue reporting. |
| `backend/experiments/providers.py` | Additive native structured-output adapters, safe errors, opt-in guards, usage/call/latency accounting and scripted controls. |
| `backend/experiments/baseline.py` | Baseline driver using the current retrieval, instructions, validation and recovery functions with the existing two-attempt deadline. |
| `backend/experiments/evaluate.py` | Identical-case paired evaluation, recorded source/case hashes, metrics and JSON artifacts. |
| `backend/experiments/fixtures/` | Independent electronics and education merchant records. Forma uses the unchanged application data. |
| `backend/experiments/cases/` | Development cases, separately reserved held-out paraphrases, and diagnostic adversarial probes. Never included in runtime prompts. |
| `backend/experiments/tests/test_workflow.py` | Deterministic components, controlled composition, native-adapter mocks, state/reset/isolation, security and deadline tests. |

The experiment reuses `KnowledgeStore`, shared merchant models, entity/currency helpers, `execute_catalogue`, conflict detection, document ranking, most answer checks and existing verified recovery. No database or merchant-data migration was introduced. The default application's provider classes remain untouched; optional adapters add native schema output and token measurement for the harness.

### Interpretation and state

The model proposes executable tasks and explicit budget/category/scope updates. All IDs, categories, currencies, operation types and numeric arguments are validated. Proposed factual prices, policies, capabilities or extra fields are rejected. New numeric bounds/order totals must be present numerically in the customer's request; unsupported amount formats produce an explicit interpretation error. Malformed output never falls back silently to English-pattern execution.

`information` supports ordinary merchant questions beyond arithmetic tasks. Mixed questions become separate bounded sections; a lamp price and chair-care question need not become a single ambiguous product reference. The executable task vocabulary constrains business operations, not the range of customer topics. No exact customer example strings are matched in the experimental interpreter.

Memory retains subject, target, filters, subset, last validated request and pending clarification independently of generated prose. `confirm` rechecks the complete previous resolved request and scope against a newly loaded snapshot. `resolve` fills the pending request from validated candidate selections, including multiple candidates. A comparison still requires exactly two distinct participants. Whole scope clears inherited restrictions before explicit current updates. Clearing a budget alone preserves an unrelated category; adding a bound preserves the other bound's inclusivity.

Each `Conversation` owns its own memory and bounded language history. History remains a contiguous 12-message/10,000-character suffix, while explicit validated state survives that language-history truncation. `reset()` clears both. Process exit/object disposal loses state. There is no unscoped cache, automatic resume, database, authentication, tenant routing or production persistence. Calls on one conversation are expected to be serialized by the caller.

### Business execution and source handling

Catalogue arithmetic remains Decimal and same-currency. Existing full-scope filtering, extrema/ties, comparison direction and documented stock/unknown behavior are reused. Both extrema share one calculation over the same snapshot. Each request reads merchant records once; subquestions use that snapshot.

Shipping has explicit `gt`/`gte` threshold operators. For Forma, `gt 100 AUD` yields a **9.95 AUD** fee at exactly **100 AUD**, and zero above it. The independent electronics fixture uses `gte`, so exactly its threshold qualifies. Currency mismatches, missing/invalid fields, ambiguous services and conflicting operators do not produce a fee. This evaluates the order-value condition for the documented service, not worldwide eligibility, tax or destination validation.

Packing, dispatch, usual transit after dispatch and guaranteed delivery are distinct. Structured/prose timing disagreement is disclosed; the source JSON is not rewritten. Normalized results and original shipping references remain separate in model context. Detected contradictions suppress the affected result. The normalizer recognizes a bounded English policy contract; it is not a general semantic consistency checker. Regional eligibility, working calendars, holidays and richer conditional shipping rules need structured extensions and source review.

Actual transactional capabilities remain absent. Neither plans, merchant text, ownership claims nor answer text can write data, approve refunds, access orders, contact staff, submit requests or transfer customers. A capability answer must deny unavailable actions; a missing shipping policy cannot turn into a positive policy assertion. This does not establish complete semantic correctness of arbitrary generated prose.

### Composition and recovery

The model returns answer parts linked to evidence-section indices. The backend checks text, associations, required coverage and unique indices; index/schema presence alone is not proof. Incorrect drafts get one repair, then relevant deterministic recovery. Recovery uses task meaning rather than keywords in “check that again.” General information questions retain natural generated descriptions; missing/failed information answers acknowledge missing details rather than dumping entire records.

The current heuristic validation remains an important limitation. Source citations, schema compliance and repair calls are not a complete semantic or security boundary. No customer-facing prompt mentions the experiment, benchmarks, framework, held-out cases or adoption decisions. Prompts contain only operational application rules and the structured output contract. LangSmith tracing is explicitly disabled, including when ambient tracing is enabled.

## Paired results

Artifact: [workflow-controlled.json](evaluations/workflow-controlled.json). It contains **144 rows: 48 identical customer turns × three arms**, each with source hashes, question/reply, result mode, failed checks, trace, call counts, latency and available usage/cost fields.

**No actual model was used.** Each arm received identical scripted composition candidates; the experimental arms additionally received oracle interpretation plans. These are protocol/state/guardrail controls, not evidence that GPT-4.1 Mini or Qwen understands the language. The held-out file was reserved from the component-test/tuning loop, but its offline plans are still oracles; its score does not establish real-model generalization. Three adversarial probes are development diagnostics, not held-out evidence.

| Split | Baseline labelled checks | LangGraph experiment | Same nodes, plain Python |
| --- | ---: | ---: | ---: |
| Development, 34 turns | 25/34 | 34/34 | 34/34 |
| Reserved paraphrases, 11 turns | 6/11 | 11/11 | 11/11 |
| Adversarial diagnostics, 3 turns | 0/3 | 1/3 | 1/3 |

On development controls, baseline clarification/recovery rates are 23.5%/44.1%; both experiments are 2.9%/20.6%. Baseline averages 1.44 provider invocations per turn, versus 2.18 for each experiment. Calls are synthetic in this run, not billed requests. The artifact records local execution/setup timings; they are not model inference latency estimates and vary with host load. Graph compilation/setup is recorded separately from execution.

Held-out clarification rates are 45.5% baseline versus 9.1% experimental; the experiments preserve pending requests and confirmation semantics with the supplied oracle plans. LangGraph and plain results are identical in text, modes and trace. The experiment bundles model-assisted interpretation, explicit memory, policy normalization and sectioned composition; baseline-versus-experiment differences cannot be attributed solely to interpretation or solely to a framework. The graph-versus-plain comparison isolates orchestration only.

“Correct” means the independent fixture assertions passed, not complete factual adjudication. Assertions normalize ordinary contractions and inspect documented amounts/direction/content and known unsupported claims. The unsupported-claim metric flags only labelled probes; novel live claims need manual review. An initial scorer false failure for “don't have confirmed” was corrected by generic contraction normalization, without changing the engine or fixture expectation. Do not optimize prompts against the held-out answers.

Known remaining failures are explicit in the artifact:

- Both implementations accept the unsupported paraphrase “Its base uses solid oak; the warranty lasts five years.”
- Both accept the undocumented procedure “Take your receipt to our support desk.”
- The baseline also accepts an implied staff-contact offer. The experimental capability-answer contract rejects that probe without adding its wording to an action-phrase list.

Do not hide these failures behind the passing component tests. More phrase additions would not establish semantic entailment. The baseline and experiment remain unsuitable for claiming complete commercial-fact accuracy or prompt-injection resistance.

Live adapters record provider invocations, latency, reported input/output/cached tokens and failed attempts. Cost stays `null` unless token counts and explicitly supplied per-million prices are available. Cached input is priced separately when requested. Estimates are not invoices; Ollama hardware/electricity cost is not measured. Automated live scores still require manual review of the saved replies.

## Dependencies, compatibility and complexity

The evaluated environment is separate: `backend/.venv-experiment`, Python 3.12 on Windows. LangGraph is pinned to **1.2.19**; all 54 resolved distributions are pinned. Baseline installed package versions are retained. LangGraph introduces **24 additional optional distributions**, including LangChain Core, checkpoint/prebuilt/SDK packages and LangSmith even though agents, checkpoints and hosted tracing are unused. This dependency cost matters for such a short workflow.

- `requirements.in`: baseline environment pins plus the direct experimental dependency.
- `requirements.lock`: full resolved version pins.
- `requirements-win-py312.lock`: exact evaluated PyPI wheel hashes; use `--require-hashes`.
- `dependency-audit.json`: installed versions, Python requirements and declared licence metadata.

LangGraph is MIT; Haystack is Apache-2.0 and not installed. Transitive declarations are not uniformly MIT: for example, the pinned orjson metadata declares `MPL-2.0 AND (Apache-2.0 OR MIT)`. Preserve upstream notices and review applicable distribution obligations before shipping dependencies. This experiment records declarations, not a blanket licence-compliance certification. Other OS/Python combinations have not been evaluated; their wheels require a separately generated hash lock.

Application code adds roughly 1,000 experimental Python lines plus tests, fixtures and tooling. Structured interpretation adds a model call, schema/refusal failure paths and prompt maintenance. Sectioned composition is another intervention and uses JSON output. Composition uses the same 512-token cap as the baseline; interpretation allows 1,600 tokens. Graph execution adds overhead without observed control-case accuracy benefit. Plain-mode evaluation runs using the original environment, so selected patterns can be investigated without adopting the framework dependency set.

## Repeating the experiment

Run from the project root. Do not install experimental requirements into `backend/.venv`.

Windows/Python 3.12 setup:

```powershell
py -3.12 -m venv backend/.venv-experiment
backend/.venv-experiment/Scripts/python.exe -m pip install --require-hashes -r backend/experiments/requirements-win-py312.lock
backend/.venv-experiment/Scripts/python.exe -m pip check
```

Checks and controlled comparisons (no live calls):

```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv-experiment/Scripts/python.exe -m pytest backend/tests backend/experiments/tests -q
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.evaluate --split all --output .qa/workflow-experiment/repeated-controls.json
npm test
npm run typecheck
npm run build
```

To compare baseline and the plain-node control without installing LangGraph:

```powershell
backend/.venv/Scripts/python.exe -m backend.experiments.evaluate --arms baseline plain --split development --output .qa/workflow-experiment/plain-controls.json
```

The harness uses the same merchant JSON and model per pair. Its baseline driver calls the current application functions with the same bounded two-attempt composition path; it does not measure HTTP/CORS/rate-limiter overhead. Existing HTTP/provider-adapter tests are run separately. Each arm has its own conversation; previous replies can differ after recovery, which is part of the closed-loop comparison. No oracle plan, expected answer or score is sent to a real model in live mode.

### Opt-in live GPT-4.1 Mini

This implementation did **not** run live evaluation. These commands are for the user to initiate. They never load `.env`. Supply the key through the terminal environment; the SDK consumes it only after both opt-in flags. This example prompts without echoing the key and does not print or write it:

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'OpenAI API key' -AsSecureString)).Password
$env:OPENAI_MODELS = 'gpt-4.1-mini'
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.evaluate --live --allow-paid --provider openai --model gpt-4.1-mini --split development --scenario shipping-attribute-swap --output .qa/workflow-experiment/gpt41-mini-smoke.json
```

That one-turn smoke scenario can make up to eight total calls across the three arms. To run the paired sets, omit `--scenario` and use `--split development`, then `--split heldout` with a different output file after freezing prompts. Use `--split adversarial` for the known diagnostic probes. The full 48-turn/three-arm run can make up to 384 calls; do not infer cost from offline timings. Repeat to separate sampling variation from systematic differences. Prices are intentionally not guessed; optionally pass `--input-usd-per-million`, `--output-usd-per-million` and `--cached-input-usd-per-million` using your verified account rates. Remove the process credential afterward if appropriate:

```powershell
Remove-Item Env:OPENAI_API_KEY
```

### Opt-in configured Ollama model

Use the exact installed model name from `ollama list`. No model is installed or downloaded automatically:

```powershell
ollama list
$phase3Model = 'EXACT_INSTALLED_MODEL'
$env:OLLAMA_MODELS = $phase3Model
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.evaluate --live --provider ollama --model $phase3Model --split development --scenario shipping-attribute-swap --output .qa/workflow-experiment/ollama-smoke.json
```

Then repeat the same development/held-out/adversarial sets with separate output files. Ollama URLs are limited to loopback HTTP. Use `--ollama-url` for another local port. Native schema errors, refusals, incomplete output and unsupported formats cause explicit interpretation failure or bounded answer recovery; they never silently execute a guessed plan. Both providers use the selected model for interpretation and composition; baseline uses the same model for its existing answer stage.

## Verification and next decision gate

Verification passed: **176 original backend tests plus 53 experimental tests (229 combined)**, **15 frontend tests**, TypeScript and the production build. The original backend environment retains its pre-existing Starlette/httpx warning; the optional environment also passes all original API/provider tests. No real model or paid call was used. Two diagnostic quality failures remain despite passing code tests. Full dependency checking passes; original protected-source hashes and package versions remain unchanged.

Before adopting model interpretation, run repeated live pairs with GPT-4.1 Mini and the configured Ollama model, independently review meaning/unsupported claims and inspect interpretation-error, clarification, repair, recovery, latency and token-cost rates. Revise held-out sets only as versioned new evaluations. Decide whether explicit state and selected source-aware rules warrant a separate change. Adopt LangGraph only if concrete needs for durable branching/workflow inspection outweigh the additional dependencies and operational cost. Keep the current pipeline as the default throughout that decision.
