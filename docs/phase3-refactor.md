# Bounded Phase 3 architecture refactor

## Baseline and confirmed causes

The checkout initially passed 125 backend tests, 10 frontend tests, TypeScript and the production build. No applicable `AGENTS.md` was found. This workspace is not a Git repository, so Git working-tree comparison was unavailable. A source-only snapshot of the affected backend modules, selected tests and README was saved under ignored `.qa/architecture-baseline/` before engine changes. Credentials were not inspected or changed; no live/paid provider calls were made.

Nine new regressions were written and run against the original engine before fixes; all nine failed. They reproduced the complete stale-budget conversation, six accepted wrong answers, a rejected correct shipping/capability denial, and unhelpful shipping recovery.

Confirmed causes:

- Missing and explicitly cleared filters shared the same implicit state handling. The range survived “forget the budget”; one scalar operation discarded the second extreme.
- Retrieval interpreted requests and executed extrema before ranking, then executed them again after raw-document limits. Models and helper functions imported later stages, including the response/check circular dependency.
- Validation accepted monetary amounts found anywhere in evidence without consistently binding them to a product, policy attribute or scope. Matching only retrieved product names could not identify an unrelated named product.
- Global sentence uncertainty suppressed a separate stock assertion. Action matching did not reliably distinguish “can check” from “cannot check”.
- A summary status conflated different fact statuses. Feature checks covered selected known phrases; internal enum values and generic clarification had no sufficient relevance/display guard.
- Shipping recovery had no structured renderer, so repeated validation failure fell through to clarification despite sufficient facts.

## Responsibility changes

| Previously | Now |
| --- | --- |
| Storage, schemas and retrieval shared imports and responsibilities. | Shared schemas/matching are independent of stages; storage remains in `knowledge.py`. |
| Interpretation implicitly inherited/overwrote filters and performed relative-price arithmetic. | `reasoning.py` describes keep/set/clear updates and explicit scope, applies a separate state transition, and retains symbolic relative-price references. |
| Retrieval selected candidates, computed, ranked documents, then computed again. | `pipeline.py` orchestrates one snapshot; `catalogue.py` computes once on the full applicable scope; `documents.py` ranks supporting records afterward. |
| Validation checked many amounts/statuses as globally interchangeable. | Facts retain entity/attribute/value/unit/currency/scope/conditions/status/sources. Derived differences are separate. Validation binds recognized claims to those associations. |
| Capability and uncertainty checks overlapped response/check modules. | Shared clause/reference helpers have no backwards imports. Explicit false capabilities guide assertion/denial checks. |
| Failed generation could lose known policies or one requested extreme. | Recovery renders supported commercial facts, scoped shipping records and every requested extreme, with missing/conflicting/ambiguous cases kept distinct. |

Existing comparison behavior, optional citations, natural supported model wording, JSON/CLI interfaces, both provider adapters and the two-attempt shared deadline are retained. No existing test assertions were weakened or changed. The import graph is tested for cycles. Snapshot-read/execution call counts are tested. Required compact operation evidence survives raw-record limits; catalogue arithmetic is never rerun during generation, validation or recovery.

Supporting document topics selected after execution are checked for conflicts against the same snapshot, excluding the product/service dependencies already checked by catalogue execution. This covers relevant FAQ/store conflicts without recalculating business operations.

The frontend extracts existing history and request lifecycle logic into small testable functions. The hook uses the same lifecycle for reset/unmount cancellation and stale-completion suppression; the application key and storage identity both use the provider/model service key. Storefront components, chat components, styling, animation and merchant JSON remain unchanged. No dependency was added.

## Files changed

New backend modules:

- `backend/models.py`: shared models, explicit updates/scope, fact evidence and capabilities.
- `backend/matching.py`: extracted text/entity/currency helpers.
- `backend/claims.py`: dependency-neutral uncertainty, clause and reference support helpers.
- `backend/catalogue.py`: structured operations, fact construction and conflict helpers.
- `backend/documents.py`: document ranking/evidence limits.
- `backend/pipeline.py`: sole retrieval orchestration and evidence message construction.

Refactored backend modules:

- `backend/knowledge.py`: preserved storage API and compatibility re-exports.
- `backend/reasoning.py`: interpretation and explicit state transition.
- `backend/retrieval.py`: compatibility facade without stage ownership.
- `backend/responses.py`: grounding, validation orchestration and supported recovery.
- `backend/answer_checks.py`: fact associations, capability polarity, relevance and display checks.
- `backend/app.py`: reuse the same bounded-history function for generation and interpretation.
- `backend/tests/test_architecture_refactor.py`: reproduced regressions plus behavioral invariants and both-provider API cases.

Frontend and documentation:

- `src/features/chat/chatSession.ts`: extracted history/storage/lifecycle logic.
- `src/features/chat/useChat.ts`: use those tested session/lifecycle functions.
- `src/features/chat/services/apiChatService.ts`: use the tested request-history builder.
- `src/App.tsx`: use service session identity as the existing remount key.
- `tests/chatSession.test.ts`: restoration, bounded history, cancellation/reset races, model isolation and transport abort tests.
- `README.md`, `docs/phase3-refactor.md`: actual architecture, compatibility/defaults, diagnostic workflow and manual evaluation.

## Verification

- Backend: **176 passed**, including the original 125. One pre-existing Starlette/httpx deprecation warning remains.
- Frontend: **15 passed**, including the original 10.
- TypeScript: passed.
- Production Vite build: passed.

The added suite covers explicit filter clearing, whole-catalogue/current-instruction precedence, independent category state, combined extrema and role swapping, catalogue order invariance, changed prices, full-scope calculations, fact statuses/sources/conditions, scoped policy amounts, stock uncertainty, capability offers/denials, generic clarification, supporting-document conflicts, bounded ties, history truncation, and an acyclic core import graph. Existing fixtures and tests retain shared-alias/ordinal clarification, missing prices, multiple currencies, damaged claims, persistence, unsafe customer/retrieved instructions, read-only HTTP boundaries and provider errors/adapters.

Backend API tests use controlled provider doubles; Ollama transport and OpenAI SDK adapter tests are mocked. Passing those tests is **not a live GPT-4.1 Mini or Qwen evaluation**. Frontend lifecycle tests exercise the extracted logic used by the hook and the real HTTP service; they are not mounted-browser visual or React integration tests. No live-model calls or visual redesign were performed.

## Manual evaluation and remaining limits

Follow the README startup instructions. With the unchanged fictional Forma data, select GPT-4.1 Mini, reset, and run the six-question budget/whole-catalogue sequence in the README. Expect $48 AUD for the Ceramic Set and $289 AUD for the Weekend Chair after clearing; the final request must contain both. Ask the shipping policy (free over $100 AUD, otherwise $9.95 AUD), then ask whether the assistant can check an order or contact staff (it cannot). Reset and test lamp → cheaper than chair → stock; expect a $160 AUD difference and unknown stock. Repeat with the exact installed/allowlisted Qwen model name. Real OpenAI evaluation can incur charges and is left for the user to initiate.

Inspect INFO attempt/result/mode diagnostics to distinguish preserved generated wording, a repaired answer and deterministic recovery. CLI search is standalone and cannot reproduce a conversational state bug without API history. When results are incorrect, first inspect intent/update/scope, then structured catalogue facts and conflicts, selected documents, per-fact statuses and validation codes. Review the merchant records rather than adding merchant-specific engine conditions.

Interpretation and prose validation remain conservative English heuristics. They cannot prove arbitrary semantic entailment or complete injection resistance. The shipping fact contract supports one rate/over-threshold rule per scope and business-day ranges; richer eligibility/threshold/calendar rules require explicit structured extensions. Exact condition wording may cause repairs; unfamiliar phrasing can still evade checks. Raw records and local store size are bounded; long tie sets are summarized for display. Conversation continuity ends when relevant turns leave the 12-message/10,000-character suffix. No global cache hides that loss.

Separate future production requirements remain merchant/session-bound server state, authenticated administration, tenant isolation, data freshness/versioning, distributed limits/timeouts, privacy-aware operational monitoring and repeatable live-model evaluations. This refactor does not implement those requirements or claim production readiness.
