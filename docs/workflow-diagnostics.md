# Diagnosing the failed live comparison

The subsequent HTTP-400 composition probe exposed a remaining error-message extraction gap. See [the scoped composition request investigation](compose-request-investigation.md) for the fix, bounded sanitization and direct comparison against the widget adapter. The historical findings below remain preserved.

## What the original file establishes

`.qa/workflow-experiment/gpt41-mini-live-small.json` records two failed provider invocations: baseline composition and experimental interpretation. It contains no exception class, HTTP status, provider code, affected parameter, request ID or token usage. The graph trace stops at interpretation and recovery. It never reaches catalogue execution or answer composition.

**The historical underlying cause cannot be recovered from this artifact.** Authentication/quota/model access, endpoint/request configuration, transport, SDK handling and post-response parsing remain possible causes. Null token usage does not prove that no response or model output existed. No additional live or paid calls were made during this diagnostic change, and credentials or `.env` were not inspected.

The original file is preserved byte-for-byte. A separate offline summary is saved at `.qa/workflow-experiment/gpt41-mini-live-small-summary-v2.json`. It reports one end-to-end failure for each arm, each classified as **unclassified_call_failure**. Answer-quality and interpretation-validation rates are `null`, with zero eligible observations. It does not pretend to recover a historical HTTP cause.

## Where information was discarded

1. `LiveProvider._call()` replaced every non-timeout exception with `ModelError('provider_or_structured_output_error')`, using `raise ... from None`. Native HTTP exceptions' status, code, parameter, request ID and class were lost. OpenAI SDK timeout exceptions also reached this broad branch. Underlying transport causes were lost too.
2. Usage was recorded only after `responses.parse()` returned. The SDK can receive HTTP 200 and then raise Pydantic validation errors in its post-parser; the old code never reached usage recording in that case. Request IDs were never recorded, including for successful calls.
3. `Workflow.interpret()` caught `ValueError`, which includes `ModelError`, and changed provider errors into `invalid_interpretation`. `compose()` similarly changed them into `invalid_answer`, potentially spending a repair call on an HTTP/configuration failure.
4. The baseline driver allowed the wrapper exception to reach `evaluate()`. Its broad catch then replaced it with `provider_or_data_error`, combining provider, configuration, transport and merchant-file problems.
5. The evaluator scored the two generic failure replies as missing shipping amounts. The experimental service-error reply also inflated clarification and interpretation-error rates. Those scores did not establish model or framework quality.

## New categories and safe metadata

`backend/experiments/diagnostics.py` defines a shared safe failure record. Calls and rows retain the applicable fields:

- Category, internal diagnostic code and affected stage.
- Exception class and immediate cause class, without their messages.
- HTTP status.
- Provider error code and affected parameter, where supplied and safely representable.
- Request ID where available.
- Sanitized validation locations/types, with at most five issues.
- Explicit truncation reason/parameter when reported, such as `max_output_tokens` or `options.num_predict`.

No exception strings, raw response bodies, request messages, generated output, credentials, URLs, headers, validation input/context/message or arbitrary provider dictionaries are included in these diagnostic records. Only the `x-request-id` header value is selectively considered. Identifier/field-path validation rejects credential-shaped or unrecognized values; unknown validation locations are redacted. A custom endpoint is labelled as custom without logging its host or private path. The metadata-only probe does not save prompts or replies.

| Category | Meaning | Evaluation treatment |
| --- | --- | --- |
| `provider_http` | HTTP rejection, including authentication, quota, model access or rejected API parameters/schema. | Operational failure; no answer/interpretation quality observation. |
| `transport`, `timeout`, `cancelled` | Connection/transport/deadline/cancellation failure. | Operational failure; no claim about model understanding. |
| `configuration` | Client setup, unsupported adapter or client-side request construction failed. | Operational/configuration failure. |
| `provider_response` | Malformed HTTP envelope, non-JSON response, or API-reported failed response. | Protocol/service failure. |
| `invalid_model_output` | A successful response contains unusable output or malformed model JSON. | Separate output-contract failure, not a valid interpreted plan. |
| `schema_validation` | Model JSON cannot satisfy the requested Pydantic output schema. | Separate output-contract failure. |
| `refusal`, `incomplete_output` | Native refusal or explicitly truncated output. | Explicit output outcome, with available usage retained. |
| `interpretation` | A schema-valid proposal fails backend state/entity/capability validation. | A plan-validation failure, not a transport failure. |
| `data`, `internal` | Merchant-data or unexpected application/SDK problem. | Visible operational failure with safe class/stage metadata. |
| `unclassified_call_failure` | Historical `failed: true` without typed diagnostics. | Unknown cause; excluded from quality denominators and counted separately. |

The workflow does not repair operational failures. A composition HTTP 400/401/429/500 results in a visible service failure after one provider invocation. Bad model JSON/schema can still use the existing bounded composition repair. Refusals are not sent through a coaxing repair. An unusable interpretation never silently falls back to pattern execution. Error text shown to a customer remains generic; diagnostic details belong to development artifacts only.

## Request audit

Tests use the **real installed OpenAI SDK 2.54.0** with `httpx.MockTransport`, explicit synthetic credentials and a fake endpoint. They inspect the actual serialized body and response parsing, rather than only asserting Python mock keyword arguments. A metadata-only local audit is saved in `.qa/workflow-experiment/request-audit-offline.json`.

| Stage | Actual request | Output cap | Format |
| --- | --- | ---: | --- |
| Baseline composition | `POST /v1/responses`, `model`, `input`, `store: false` | 512 | No structured format. |
| Experimental interpretation | Same endpoint/base fields | 1,600 | `text.format`: strict `json_schema`, name `Proposal`. |
| Experimental composition | Same endpoint/base fields | 512 | `text.format`: strict `json_schema`, name `Draft`. |

Every object in the SDK-generated strict schema has `additionalProperties: false` and all its properties listed in `required`. Schema hashes are recorded in the local audit. The change uses the SDK's public `with_raw_response` helpers with the same request settings; HTTP metadata and usage are extracted **before** its Pydantic post-parser runs. Thus a post-response schema failure retains HTTP 200, request ID and available token counts. Responses marked failed, refused or incomplete are detected independently of schema parsing.

Ollama tests verify `GET /api/tags` discovery and actual `POST /api/chat` bodies: `stream: false`, `think: false`, `temperature: 0`, and `num_predict` 1,600 for interpretation or 512 for composition. Structured calls send the Pydantic JSON schema in `format`. Discovery, HTTP, malformed-envelope, malformed-output, schema and length-stop failures are classified separately. Available prompt/evaluation counts are recorded before schema validation.

These audits verify local construction and parsing. They do not establish that the user's actual endpoint/account/model accepts a request, and do not identify the old failure. No speculative parameter/schema/model changes were made to explain an exception that was not recorded. The default application adapters and pipeline remain unchanged.

Official references: [OpenAI Python SDK errors and request IDs](https://developers.openai.com/api/reference/python), [OpenAI structured output and refusal/incomplete handling](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), and [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs). The installed SDK source was also inspected for strict-schema transformation and post-parser timing.

## Evaluation schema version 2

New artifacts retain all rows and introduce explicit denominators:

- `end_to_end_success_rate` and `end_to_end_failed_turns` show pipeline completion/failure. Completion is distinct from a correct answer.
- `failure_categories`, `operational_failure_turns`, `unclassified_failure_turns` and `output_contract_failure_turns` expose separate causes.
- `answer_quality_turns` and `answer_quality_excluded_turns` identify which final replies can be scored. Operational, unknown and uncompleted-answer failures are excluded. Empty quality denominators produce `null`, never a misleading 0% or 100% quality score.
- `interpretation_validation_turns` and `interpretation_validation_failure_rate` use only schema-valid proposals actually submitted to the backend transition. A provider failure during interpretation has no observation here. A composition failure can preserve a previously successful plan-validation observation.
- The compatibility field `interpretation_error_rate` now uses that same post-schema validation denominator. It is **not** a semantic intent-accuracy score. Schema admission/plan validation does not prove that the model correctly understood the customer.
- `correctness_rate` remains labelled final-reply fixture correctness, including deterministic recovery when available. It is not a score of native model generations alone; consult result modes/recovery rates. Fixture assertions remain incomplete and require manual review for real-model conclusions.
- Provider invocations, failed attempts, latency, available tokens and optional cost estimates remain recorded. An invocation can fail locally before a request is sent; `model_calls` is an invocation count, not proof of a billable generation. Missing usage/cost remains unknown.

The saved v1 file is not rewritten. The new summary function can conservatively summarize historical failed calls, but cannot reconstruct missing diagnostics or adjudicate their model quality. The old controlled report remains historical; a fresh all-case offline v2 run is saved separately at `.qa/workflow-experiment/diagnostics-controlled-v2.json`.

## Verification and changed files

The change is confined to experimental diagnostics, adapters, workflow exception handling, baseline harness helper, evaluator, metadata-only probe, experimental tests and documentation. `baseline_messages()` is shared by the baseline driver and composition probe so the probe exercises the same input assembly. Public `/api/chat`, existing provider classes, business arithmetic, merchant JSON and frontend are unchanged. Dependency pins are unchanged; no package was added.

Tests cover native SDK wire serialization, safe HTTP 400/401/404/429/500 metadata, transport and timeout classes, setup/request configuration, post-response invalid JSON/schema with retained usage, native refusals/incomplete/failed responses, custom-endpoint redaction, malicious diagnostic values, both Ollama request/output paths, data failures, schema-valid invalid plans, fail-fast operational handling, v1 summaries, quality denominators and single-call probe guards. Existing experimental assertions were updated to require the appropriate category instead of treating every failure as interpretation failure; the no-execution assertions remain intact.

Final verification: **268 backend tests passed** (176 original application tests, 53 prior experimental tests, 39 diagnostic tests), **15 frontend tests passed**, TypeScript passed and the production build passed. All 44 protected original source/data hashes and the original live artifact hash remain unchanged. The 144-row offline v2 control run retains the previous labelled control outcomes; it makes no live calls. No dependency or default-pipeline changes were needed.

Repeat offline checks from the project root:

```powershell
backend/.venv-experiment/Scripts/python.exe -m pytest backend/tests backend/experiments/tests -q
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.evaluate --split all --output .qa/workflow-experiment/repeated-controls-v2.json
npm test
npm run typecheck
npm run build
```

## Smallest next live diagnostic — not run

Use the same terminal with the process `OPENAI_API_KEY` already configured. The SDK consumes it only after the explicit live/paid opt-ins. No `.env` is loaded by this command.

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.diagnose --live --allow-paid --stage compose --model gpt-4.1-mini
```

This makes **at most one provider generation request**, with SDK retries disabled and no answer repair, interpreter or graph execution. It exercises the baseline composition request first because the original unstructured call also failed. It prints only safe request settings, diagnostics and usage, and saves them to:

`.qa/workflow-experiment/openai-compose-diagnostic.json`

If that succeeds, a subsequent separately authorized `--stage interpret` probe isolates strict interpretation/schema handling and saves to `openai-interpret-diagnostic.json`. The stage is an API/protocol check, not an answer-quality evaluation. It exits 0 on success and 1 on a captured failure. A live request can incur charges. Neither probe was executed during this change.
