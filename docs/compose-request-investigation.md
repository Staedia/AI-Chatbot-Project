# Scoped investigation of the composition HTTP 400

## Confirmed findings

The supplied `openai-compose-diagnostic.json` confirms HTTP 400 / `BadRequestError` in ordinary composition. It records no structured output format. It does **not** retain the rejection explanation, so the original reason remains unknown. Null code/parameter/request ID could mean absent fields or previously redacted values; that file cannot distinguish them.

The demonstrated defect is incomplete diagnostic extraction. The previous extractor deliberately ignored all provider messages and error types. It primarily used SDK exception attributes, while the SDK can unwrap an `error` field and leave useful outer response fields behind. The extraction also silently converted unrecognized metadata to null. No request-body defect or model/key/framework cause was established.

The fix is confined to experimental error extraction, safe diagnostic metadata and offline tests. No model, body parameter, endpoint, credential source, default widget adapter, workflow architecture or merchant information was changed. No live or paid request was made. The original diagnostic is preserved byte-for-byte.

## What is now captured

HTTP failures can include `provider_message`, limited to **512 characters**, plus its source and redaction/truncation flags. Extraction checks known message fields in nested/flat exception bodies and readable response bodies, including message-only JSON, string errors and plain text. Explicit structured message fields take precedence over a generic unwrapped `error: "Bad Request"`. HTML is reduced to headings and up to two explanatory paragraphs; debug blocks are not dumped. A structured body without a known message is never rendered as an exception string or JSON dictionary.

Redaction runs before final truncation. It removes recognizable credentials, Bearer/Basic values, cookies, API-key headers, token assignments, emails, URLs/private paths, long private numbers, quoted data, matching request echoes and embedded request dumps. Known public parameter/type names remain readable, so messages such as “Unsupported parameter: 'max_output_tokens'” and “Invalid input: expected an array” survive. The actual request messages are used transiently to recognize echoes and are not recorded in diagnostic metadata. This is conservative pattern/context redaction, not a general semantic PII detector.

Nested body code, parameter, type and request-ID fields are fallbacks when SDK attributes are empty. `provider_type` preserves an available error type even if `code` is null. `metadata_redacted_fields` distinguishes rejected metadata values from values that were unavailable. Existing identifier/path filters remain in place. Headers and complete requests are never dumped; no credential is inspected or hashed to compare configurations.

These details are development artifacts only. Error explanations are not passed to models or exposed through the default customer chat.

## Comparison with the working widget adapter

The parity regression compiles **only the existing trusted `OpenAIProvider` class** from `backend/app.py` for the test. It does not execute that module's global settings/app initialization or load `.env`. Both adapters then use the real installed SDK against a local `MockTransport`, synthetic credentials and identical model/messages.

| Aspect | Default widget | Experimental composition | Evidence |
| --- | --- | --- | --- |
| Model | Caller-selected, allowlisted model | CLI-selected model, default `gpt-4.1-mini` | With the same explicit model, serialized values match. The running UI's selection was not inspected. |
| Input structure | List of system/user/assistant text-message dictionaries | Same structure | Entire JSON bodies match for identical supplied messages. |
| Input assembly | Grounding, bounded session history, configured KB/profile, customer message | Same baseline builders, empty history in the probe, default KB/profile paths | Widget configuration/history may differ; no private runtime configuration was inspected. |
| Body parameters | `model`, `input`, `max_output_tokens: 512`, `store: false` | Exactly the same keys/values | No structured format, temperature or extra body option is added to composition. |
| SDK configuration | Explicit key from backend settings; configurable timeout (default 90); retries 0 | SDK process-environment key; timeout 90; retries 0 | Constructor comparison confirms these source differences; key values were not inspected or compared. |
| Endpoint configuration | SDK default/process-environment base URL | Same SDK mechanism | Neither constructor passes `base_url`. The saved probe labels its target official and path `/v1/responses`; the running widget's actual endpoint was not inspected. |
| Response access | `responses.create()` | `responses.with_raw_response.create()` then parsing | Body/method/path match. The SDK's raw helper adds its `x-stainless-raw-response` control marker. |

The raw-response control marker is a concrete request difference, but **there is no evidence it caused this rejection**, so it remains unchanged. No complete header set or authorization value was printed or saved for this comparison.

Both project virtual environments contain Python **3.12.10**, OpenAI SDK **2.54.0** and HTTPX **0.28.1**. This does not establish which environment a separately launched widget process currently uses. Backend settings and the CLI process can have different configuration provenance; this is a difference to acknowledge, not evidence of a credential problem.

Future experimental request metadata now records the safe model identifier, timeout, retry count, credential-source label and HTTP/HTTPS scheme, in addition to the existing endpoint/format metadata. No secret value or private endpoint is logged. These are observations only; the request itself is unchanged.

## Offline regression coverage

`backend/experiments/tests/test_provider_message.py` covers:

- HTTP 400 with message-only nested JSON and null code/parameter/request ID—the observable shape of the supplied failure, without pretending to know its missing body.
- String errors, flat message objects, plain text and bounded HTML explanations.
- A generic unwrapped `error` alongside a more useful outer message.
- Nested code/parameter/type/request-ID fallback when SDK attributes are empty.
- Transparent metadata redaction, bounded output, credential/PII/request/header-dump redaction, and preservation of useful technical explanations.
- Actual serialized widget/experiment body, method, path and constructor-setting parity, with the SDK control marker explicitly identified.

Existing diagnostic privacy fixtures were updated to contain explicit request echoes rather than an arbitrary word labelled “PRIVATE”: provider error messages are now intentionally retained when safe, while sensitive values must still be removed. No no-execution, paid-call guard or default application assertion was weakened.

Verification: **282 backend tests passed**, including 14 scoped message-extraction/request-parity regressions. Protected default-code/frontend/merchant hashes and the supplied diagnostic hash are unchanged. No dependency was added and no live request was executed.

## Next diagnostic, not executed

A new live response is needed to learn the omitted server explanation. In the terminal where the existing process key is configured, run from the project root only when ready:

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.diagnose --live --allow-paid --stage compose --model gpt-4.1-mini --output .qa/workflow-experiment/openai-compose-message-diagnostic.json
```

It makes at most one generation request, with no SDK retry, interpretation, graph execution or repair. It can incur charges. The separate output filename preserves the original diagnostic. The SDK consumes the process credential; the command does not load or modify `.env`. Check `provider_message`, `provider_type`, `metadata_redacted_fields` and the existing safe metadata before changing any request settings. Neither a new key nor a model/framework change is prescribed without that evidence.
