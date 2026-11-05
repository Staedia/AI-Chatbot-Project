# Provider connection investigation and credential precedence

## Latest evidence

The developer reports that OpenAI now works in the normal widget after removing the process-level `OPENAI_API_KEY` and restarting the backend. This is consistent with the application's verified credential precedence: the process override was selected ahead of `backend/.env`. No credential values were inspected, compared or printed during this investigation. The specific problem with the previous credential value is unknown.

No connection fix is necessary for the recovered widget. No model, request parameter, SDK configuration, endpoint, proxy setting, interpretation logic or default pipeline was changed. No paid request was made and the project's `.env` was not inspected or modified.

The historical experiment still records a native `BadRequestError` / HTTP 400 with no provider code, parameter or request ID. The newer saved message, `Error code: 400` from `exception.text`, is the SDK's fallback text, not a useful server rejection explanation. The old artifact omitted response MIME type, body length and body availability, so it cannot distinguish an empty body from an unreadable body. The widget's recovery does not retrospectively establish who produced that 400 or prove the experiment used the intended credential. An endpoint labelled `official_openai` is configuration metadata, not proof of upstream identity.

## Credential loading

For the documented Uvicorn startup command, `backend.app` creates `Settings()` at startup. Precedence is:

1. Explicit constructor arguments when settings are supplied programmatically.
2. Process environment variables.
3. `backend/.env`, resolved relative to `backend/app.py`.
4. Field defaults (an empty OpenAI key).

The widget sends provider/model/message/history to the backend and never sends an API credential. `OpenAIProvider` passes the resolved settings key explicitly to `AsyncOpenAI`. Removing an environment override from the launching shell requires restarting the backend; an existing process retains its environment and settings snapshot. If an unwanted variable is inherited again from another launcher or persistent OS configuration, it can return on a later restart. This investigation did not inspect or change persistent OS variables.

The experimental `LiveProvider` instead constructs `AsyncOpenAI` without an explicit key, after live/paid opt-in. It does not load a dotenv file. Its SDK obtains credentials from that CLI process environment. Removing `OPENAI_API_KEY` can fix the widget while leaving the experiment without its normal credential source. The experiment's `OPENAI_MODELS` allowlist is also process-based, with `gpt-4.1-mini` as its OpenAI default; the widget's allowlist comes from settings. No implicit dotenv loading or fallback was added to the experiment. Future live comparison requires deliberately supplying the intended credential to the experiment's process; the successful widget configuration alone is insufficient.

Only credential source labels and variable **presence** are recorded. Values, hashes, prefixes, lengths and comparisons of credentials are not recorded. The diagnostic source label describes loading policy; it does not certify that two processes used the same credential.

## App and experiment comparison

| Setting | Normal widget backend | Isolated experiment |
| --- | --- | --- |
| Model | Validated request selection against settings allowlist | CLI selection against process allowlist |
| Ordinary composition | Responses API; role/content input; `store=False`; 512 output tokens | Same wire body shape/settings for the same supplied messages/model |
| Credential | Explicit backend settings value | SDK process environment |
| Timeout / retries | Settings timeout, default 90 seconds; zero SDK retries | Configured timeout, default 90 seconds; zero SDK retries |
| Endpoint | SDK default or process `OPENAI_BASE_URL` | Same SDK rules |
| Organisation/project/custom headers | SDK process `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, `OPENAI_CUSTOM_HEADERS` | Same SDK rules |
| Proxies | Default HTTPX environment/system proxy support | Same for OpenAI; both Ollama adapters use `trust_env=False` |
| Response access | Ordinary `responses.create` | SDK raw-response accessor; adds `x-stainless-raw-response: true` |
| Structured interpretation | None | Strict JSON schema and a 1600-token interpretation cap |

The raw-response control marker is a concrete request difference already tested offline; it is not a demonstrated cause and was left unchanged. Strict interpretation settings are absent from both ordinary composition requests. Model prompts differ by task; no prompt content was logged. Both project virtual environments contain OpenAI 2.54.0 and HTTPX 0.28.1; that does not identify the interpreter used by a separate user terminal.

The SDK reads endpoint and other SDK environment overrides from the **process**, not from Pydantic's settings object. The settings file does not export its contents to `os.environ`. Unrecognised settings-file keys are ignored by `Settings`. External launchers that explicitly load dotenv into the process can change this situation and must be considered separately.

HTTPX can obtain proxy settings from `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` and, on Windows, system proxy configuration. `SSL_CERT_FILE`/`SSL_CERT_DIR` can also affect transport. The tool process inspected during this investigation had none of those variables or OpenAI credential/endpoint variables, and no system proxies were returned. This observation does not describe the separate Uvicorn or experiment terminal environments. No proxy bypass or endpoint change was applied.

## Diagnostic improvements retained

The actual application `safe()` error boundary previously discarded exceptions when mapping them to customer-safe 502/503/504 responses. It now writes one warning named `provider_request_failed` with the selected provider/model, public error code and safe metadata before making the same mapping. Empty/unusable reply failures are logged separately from native HTTP rejections. Model discovery failures carry their own phase. Generic untyped exceptions remain unclassified rather than being called interpretation failures.

The app and experiment share the existing bounded redaction/extraction utility in `backend/provider_diagnostics.py`; the experiment's previous module re-exports it for compatibility. This is diagnostic reuse only: no framework or experimental execution is imported into the application. No dependency was added.

Records contain exception/cause class, HTTP status, known provider error code/parameter, permitted request IDs and a bounded, sanitised provider explanation. New response fields describe received bytes independently of configured endpoint and declared MIME type:

- `response_content_type`: permitted MIME type, without parameters or other headers.
- `response_body_bytes`: number of buffered response bytes, after HTTPX decoding; not the wire `Content-Length` header.
- `response_body_kind`: `empty`, `json`, `html`, `plain_text`, `binary`, `json_like` for an oversized JSON-looking prefix, or `unavailable` when bytes cannot be read.

Zero bytes means an observed empty body. A null byte count means unknown, not empty. SDK-synthesised `Error code: 400` is no longer presented as a server explanation. Known JSON error fields are preserved; HTML is reduced and redacted. Excerpts are limited to 512 characters after bounded scanning and conservative redaction. Request messages are used transiently to remove echoes. This is pattern/context redaction, not a general detector of all sensitive prose.

Connection metadata reports source policy, environment-variable presence, a destination category and standard path, proxy schemes/bypass presence, and `trust_env`. It omits custom hostnames/paths, proxy addresses, environment values and headers. `proxy_route_verified` stays false: configuration cannot prove which intermediary or upstream handled a request. Warning records appear in the backend terminal with ordinary Uvicorn logging; no application log file is automatically created. Raw exception tracebacks and complete body/header dumps are not logged. Customer-facing responses remain unchanged.

## Offline verification and next step

Regression tests exercise the actual widget OpenAI adapter with native SDK exceptions from mocked HTTP transport: empty, JSON, HTML, plain text and mismatched MIME responses; transport/timeout failures; unusable output; request/credential redaction; and missing versus unreadable bodies. Temporary `.txt` fixtures verify process-over-file precedence and that settings-file loading does not export credentials into the SDK environment. They do not read or modify the project's `.env`.

Verification after the credential-precedence update: **299 backend/experimental tests passed**, **15 frontend tests passed**, and TypeScript checking passed. The original live artifacts and protected storefront, merchant-data and non-diagnostic backend source hashes remain unchanged. These are offline results; the restored live widget behavior is the developer's report.

Repeat offline checks from the project root:

```powershell
backend/.venv-experiment/Scripts/python.exe -m pytest backend/tests backend/experiments/tests -q
npm test
npm run typecheck
```

The recovered widget does not need another paid diagnostic. Keep it on the known working configuration. The next discriminating check for a future experiment is credential **source** consistency in its launch environment before any generation request. Do not infer experimental model/framework quality from the historical HTTP 400. If a failure recurs, preserve the new sanitised record to distinguish a provider response from transport or output failures; do not change request settings without that evidence.

References: installed `backend/app.py`, `backend/experiments/providers.py`, OpenAI SDK `_client.py` / `_base_client.py`, HTTPX `_utils.py`, and the [official OpenAI Python SDK documentation](https://developers.openai.com/api/reference/python).
