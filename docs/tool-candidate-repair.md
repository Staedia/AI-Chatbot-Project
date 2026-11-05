# Bounded tools repair — 4 November 2026

The later [live-trace interface repair](tool-interface-repair.md) supersedes this report's model-facing catalogue schema and failure boundary. The measurements below remain historical; use the newer report for the same-widget-path smoke command and current checks.

The repair implements steps 1–3 of the supplied repair plan and the offline portion of step 4. **Keep the existing default.** No live generation was run, no adoption decision is justified, and step 5 remains gated. No project environment file was inspected or changed. No dependency, provider SDK/transport setting, endpoint, model stage, UI component, or framework was added or changed. The candidate's tool schemas and answer instructions changed as described below.

## Evidence and implementation

The original defects were reproducible in code: product lookups omitted descriptive sources; budget values were compared with prices; historical and current results shared one authorization pool; recovery concatenated unrelated operations; unsupported descriptive assertions passed. These establish implementation defects, not what any particular previous live model did.

The existing tool loop, tools, signed query memory and provider adapters remain in place:

- `business_tools.py` returns a consistent operation/scope/filter/source/eligibility/completeness envelope. Search still returns identities only. Lookup includes sourced content and structured facts; `details` explicitly requests source-preserving descriptive composition. Numeric filtering requires a real numeric bound and currency. Calculations still call the existing deterministic executor.
- Evidence gets request-local IDs and prior/discovery/current/superseded roles. A new attempted operation removes prior results from answer eligibility, including when that attempt fails. No-new-tool follow-ups can reuse refreshed prior queries. `supersedes` explicitly replaces an earlier current result; unrelated current operations remain available for mixed requests. Relationship IDs are validated and removed before query persistence.
- Plain factual answers use the applicable group. Mixed scopes can use separate JSON answer parts, each naming applicable evidence IDs; all independent successful current groups must be covered. IDs and formatting are consumed by the backend, not displayed. This is a same-call output contract, not another model stage or provider structured-output setting.
- Budgets are checked as the actual filter bounds with strict/inclusive operators. They are removed only from constraint wording, never added to allowable product prices. Eligible products, price ownership, comparison direction, extrema, stock, shipping thresholds/fees/rates/order totals and timing remain checked in code.
- Descriptive `details` parts use empty text and render source content/facts directly. Identity-only acknowledgements and recognized unsourced feature assertions are withheld. Explicit product price statements and canonical price/currency/availability facts are checked for disagreement before descriptive quoting. Conflicting values are suppressed and the disagreement reported. Unsafe/instructional source passages and internal metadata are withheld.
- Policy composition retains full source conditions. Recovery uses applicable evidence, preserves whole paragraphs rather than silently cutting off exclusions, and reports omissions. If several unresolved catalogue scopes remain, recovery shows only the latest and explicitly labels the older results omitted. A failed latest catalogue operation cannot be replaced by an earlier successful comparison. Successful mixed answers may still use several validated groups.
- Ordinary empathy, acknowledgements, uncertainty and capability denials can finish without repeating business data. The backend still cannot update policies, process refunds, access orders, contact staff or transfer customers.

The maximum remains **3 model calls, 4 new tool executions, 2 tool rounds, 2 refreshed prior queries**, 8,000 bytes per result, 24,000 evidence bytes and 48,000 model-context bytes. Descriptions consume more of those existing budgets; a large lookup may require a narrower selection. No limits were increased. The baseline keeps its existing two composition attempts and 512-output-token limit; tools retain 1,000 output tokens per call. These unequal existing limits are comparison confounders.

## Local diagnostics

Set the process flag before starting the backend from the project root:

```powershell
$env:TOOL_DEBUG_ENABLED = 'true'
.\backend\.venv\Scripts\python.exe -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

Artifacts are saved to **`%TEMP%\chatbot-tool-debug\<correlation-id>.json`**, outside the frontend project root. They are not served by the chat API. Each is bounded to 48 KB; source results, then trace bodies, may be omitted with explicit size markers. They contain correlation, ordered validated tool arguments, origin, source/result IDs, original bounded sanitized drafts, rejection/recovery reason, call counts and total elapsed time. Provider/internal exceptions retain the existing safe diagnostic category, class, HTTP metadata and request ID where available. Budget, unsupported-tool, argument, reference, missing-fact, answer and provider failures remain distinct in traces. Query text, history, prompts, signed state and environment values are not recorded. Recognizable credentials, bearer values, emails, phone/address patterns and context tokens are redacted.

This is opt-in fictional-data debugging, not a general PII detector: name/address redaction is heuristic and cannot guarantee identification of every personal datum. Do not enable it for real customer conversations. Delete artifacts after reviewing them; this is not a retained production audit service. Remove the process flag and restart to disable:

```powershell
Remove-Item Env:TOOL_DEBUG_ENABLED
```

The public response still contains only reply and existing conversation fields. INFO logs use correlation and safe counters/reason codes, never drafts or state tokens. Diagnostic write failures do not break chat.

## Offline comparison

Snapshots and hashes are retained at `.qa/tool-repair/before/`, `before-sha256.json`, and `case-freeze.json`. This directory is not a Git repository; no commits or Git initialization were made. `changes.patch` contains reviewable diffs for snapshotted implementation files. The default pipeline's source, frontend source, provider adapters, retrieval improvement and merchant records were preserved.

The original eight conversation families were frozen before repair. New three-domain cases have independent expected prices, exclusions, facts, comparison meaning and behavior, rather than using the engine checker as their oracle. They were frozen after initial implementation but before their first execution. They are self-authored reserved controls, **not an external blind holdout**. Live runs ignore all supplied plans, drafts and answer-group metadata.

| Controlled set | Default baseline factual probes | Frozen pre-repair tools | Repaired tools |
| --- | ---: | ---: | ---: |
| Original development + reserved, 33 turns / 8 conversations | 14/33; 1/8 whole conversations | 32/33; 7/8 | 33/33; 8/8 |
| New development + reserved, 18 turns / 6 conversations | 6/18; 0/6 | 15/18; 4/6 | 18/18; 6/6 |

These are supplied-tool-plan/provider-draft **mechanical controls**, not natural-language or live accuracy measurements. The pre-repair tools do not support `details`; the new source-rendering contract is an intentional part of the intervention. Most tool plans are otherwise supplied identically. The baseline has no supplied interpreter; it executes its real deterministic interpretation against those questions and its own previous replies. This asymmetry prevents attributing these differences to model interpretation quality.

The original set's strict no-recovery conversation probe remains **7/8** for repaired tools: the adversarial descriptive draft is rejected and recovered from source. Surface factual success is 8/8, but that does not erase recovery. Repaired tools use 59 model-double calls versus 58 before repair across the original 33 turns; the extra call reflects bounded rejection of the fabricated description. New controls use 32 calls versus 39 before repair. No operational provider failures occur in these successful scripted controls; separate failure doubles exercise transport, timeout, validation and internal failures.

The harness retains operational `end_to_end_success` separately from answer probes. `strict_completion_probe` additionally requires passing assertions without recovery, and conversation summaries report both. Failed requests are excluded from answer-quality scores but cannot pass completion. Invalid-tool counts, clarification, recovery, unsupported surface flags, calls, token usage, cost when configured, and latency are retained. Missing token usage/cost in doubles stays unknown. CPU/double latency is not live provider latency. Human review is still required for factual errors, relevance, unnecessary clarification, completeness and unsupported assertions beyond these probes.

Two repeated offline runs produced stable probe/recovery counts. First reserved results are preserved in `repair-heldout-first.json`. Subsequent changes are recorded separately: trace-metric compatibility with older string traces; the independent currency-association probe; explicit source-price conflict checks; conservative latest-catalogue recovery when relationships are unresolved; conversational copula/auxiliary guards; diagnostic hard-size fallback and private artifact placement. These were code-review/regression fixes, not changes to reserved questions or expected facts. Final reruns are repeats, not fresh unseen tests.

Artifacts: `.qa/tool-repair/tools-final.json`, `tool-repair-final.json`, frozen controls, first-reserved and repeated-run JSON files. The local `compare_frozen.py` replays the saved pre-repair tools through the same current harness; it accepts only offline suite names and cannot enable live evaluation.

Checks: **412 backend + experimental tests passed**, **304 backend tests passed in the original backend environment**, **21 frontend tests passed**, TypeScript check and production build passed. The original environment reports the existing Starlette/httpx deprecation warning; dependencies were not upgraded. Backend checks explicitly blocked reads of the actual `backend/.env` while allowing temporary settings fixtures.

## Repeating the evaluation

From the project root, offline:

```powershell
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tools --split all --output .qa/tool-repair/tools-repeat.json
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tool-repair --split all --output .qa/tool-repair/repair-repeat.json
.\backend\.venv-experiment\Scripts\python.exe .qa/tool-repair/compare_frozen.py tools
.\backend\.venv-experiment\Scripts\python.exe .qa/tool-repair/compare_frozen.py tool-repair
```

Smallest useful existing live follow-up comparison, **not run**:

```powershell
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tools --scenario tools-followups --max-turns 2 --live --allow-paid --provider openai --model gpt-4.1-mini --output .qa/tool-repair/live-small.json
```

This is two conversation turns per arm, at most **10 generation requests** total (2 baseline + 3 tools per turn), plus bounded local query recomputations. It is a smoke test, not full-conversation adoption evidence. Remove `--max-turns 2` for that complete five-turn conversation: at most 25 generation requests. A complete new four-turn reserved conversation uses:

```powershell
.\backend\.venv-experiment\Scripts\python.exe -m backend.experiments.evaluate --suite tool-repair --split heldout --scenario repair-reserved-forma --live --allow-paid --provider openai --model gpt-4.1-mini --output .qa/tool-repair/live-forma-full.json
```

Maximum 20 generation requests. The full new suite is 18 turns per arm, at most 90 requests. Each arm uses its own actual generated history, the same merchant snapshots and selected model; no oracle plans reach a real model. Review all saved replies, tool selections and failures manually, not just summary percentages. No further calls are authorized by implementation/testing itself.

**Credentials differ by entry point:** the widget uses normal backend `Settings`: explicit constructor values, then process environment, then `backend/.env`, then defaults. Its tool adapter receives that selected key explicitly. CLI evaluation does not load dotenv and uses its own process `OPENAI_API_KEY`; process `OPENAI_MODELS` defaults to `gpt-4.1-mini`. A working widget does not prove the terminal has the correct credential. If needed, enter the intended credential without printing it or putting its value in shell history:

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Intended OpenAI key for this CLI session' -AsSecureString)).Password
```

This optional command was not run and does not alter `.env` or an existing backend process. The SDK still uses existing process endpoint/proxy configuration; no connection overrides were changed. For Ollama, repeat with `--provider ollama --model YOUR_INSTALLED_MODEL`, omit `--allow-paid`, and explicitly allow that model in the CLI process `OLLAMA_MODELS`. Keep the server on loopback. Token prices are optional existing harness flags; absent prices produce unknown cost rather than a fabricated estimate.

To test in the widget, run the backend as usual and `npm run dev`; open `http://127.0.0.1:5173/?conversation=tools`, select the working provider/model, and Reset. The default URL still uses the baseline. Existing reset, expiry, provider/model namespace and stale-reply protections remain. After backend reload the process signing key changes; Reset invalid context instead of reusing it.

## Decision and remaining limits

Keep the default and evaluate this repaired candidate live before adoption. This repairs demonstrated evidence/validation/recovery defects within the existing architecture; it is not a production reliability claim.

The model still chooses operations, constraints, replacement links and answer groups. Incorrect/missing choices, context truncation, an identity index larger than the bounded seed, or malformed final JSON can still cause clarification, incomplete replies or recovery. Descriptive source rendering is strongest when the model selects `details`; general free prose validation remains conservative and English-pattern based, can reject supported paraphrases, and does **not** prove arbitrary statements. Claims outside recognized predicates may remain unsupported without being caught. Explicit price consistency checks do not resolve all semantic conflicts between prose and arbitrary merchant facts. Source excerpts can be verbose, and unresolved mixed catalogue recovery intentionally sacrifices completeness for scope safety. No promotion is justified while critical claim failures remain in authorized live evaluation.

Do not delete old candidates, import a larger merchant dataset, add search infrastructure, or deploy publicly on these offline results. Those are later decisions under the supplied plan.
