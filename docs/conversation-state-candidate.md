# Isolated conversation-state candidate

## Decision and scope

The candidate is opt-in. Keep the normal widget/default pipeline as the baseline. Explicit task retention fixes the observed recheck and pending-selection losses in development controls, but the reserved results show substantial language-interpretation limitations. Do not promote this to a default architecture or claim live reliability yet.

The implementation extends `ConversationState`, `InterpretedRequest`, `interpret_one()` and `transition_state()` in the existing model/reasoning modules. A candidate resolver delegates initial interpretation to the existing parser, resolves prior-task references, and then uses that same transition mechanism. There is no second catalogue executor, policy engine, framework or interpretation model. The common pipeline accepts an optional resolved request; document selection is byte-for-byte unchanged. Provider adapter classes are AST-identical to the saved baseline. Existing grounding/repair instructions and validator functions remain unchanged.

## State and request flow

`candidate request → verify/decode context → existing interpreter + explicit task resolution → existing state transition → existing execution/document/evidence pipeline → existing composition/check/repair → commit accepted context`

The bounded record keeps a last task and original customer question, one pending task/question, existing subjects/target/constraints, and displayed product IDs. Task snapshots omit their nested state, so memories do not grow recursively. They contain no verified price, stock, policy facts or capabilities. Customer-supplied budget amounts remain preferences, not merchant prices. Current source records are reloaded on each request. Rechecking catalogue extrema preserves the original catalogue scope and recomputes winners instead of limiting the calculation to remembered winners.

Displayed product IDs are extracted once from an accepted visible reply using the existing identity matcher and restricted to the current verified product evidence. They help resolve selection/ordinal replies; they are not facts. Implicit, reordered, ambiguous or unnamed result references remain a limitation. This is not a general semantic result-role interpreter.

Execution, retrieval and checks receive the same resolved request and effective task question. Composition sees the actual new customer utterance plus the evidence. Candidate evidence also contains `untrusted_resolved_customer_question` so a resumed mixed task remains visible after transcript truncation. That question is context, never a factual source or system instruction. Default-baseline evidence does not gain that field.

The parser still uses bounded English patterns. Full task storage cannot repair an initial intent it never understood, perform arbitrary partial edits to mixed questions, or implement unsupported transactions. Rechecks do not authorise policy changes, refunds, staff contact or order access. Actual application capabilities remain false.

## Transport, isolation and lifecycle

- `/api/chat` retains the existing request/response contract and transcript-based behavior. Requests without state on this route continue to work exactly as before.
- `/api/chat/candidate` requires `conversation_id` (UUID), accepts optional `state_token`, and returns `reply`, `conversation_id`, `state_token`, `state_expires_at`, `state_status`.
- A missing token starts fresh; it does not bootstrap semantic state from supplied history. A valid token replaces transcript reconstruction. History remains bounded language context on continuing turns. On new/expired context, old transcript context is also omitted from generation.
- The token is a versioned, HMAC-authenticated browser-carried snapshot, bound to UUID, provider, model and the configured knowledge-path context. A random signing key belongs to each app instance. No key is loaded from `.env` or exposed to the client. State is not encrypted: treat it with the same privacy care as local transcript storage.
- Snapshots expire after **30 minutes of inactivity**, renewed only on a successful response. Expired snapshots start fresh with `state_status=expired`. Restart/reload changes the signing key; outstanding tokens then receive a sanitised 409 requiring Reset. Stale product IDs or altered/cross-bound tokens also require Reset.
- Raw signed payloads are limited to **12,000 bytes**; tokens to **17,000 characters**. Existing API limits (64 KiB body, twelve bounded history messages, 2,000-character customer messages) remain in force. Display/candidate references are bounded. If a useful response creates oversized outgoing context, the answer is returned with empty context and `state_status=reset_size`.
- Browser session storage uses separate candidate/provider/model keys. Candidate transcript storage is separate from baseline transcript storage. Reset removes the context and generates a new UUID. Existing cancellation and epoch guards prevent a late/aborted reply from restoring cleared context. Provider failures do not replace the last successful token, allowing retry.
- Expiry is a context-acceptance deadline, not a promise of physical browser erasure: an expired session-storage value can remain until overwritten, Reset, or the end of the browser tab session. It is not restored as usable context.
- There is no global conversation cache or database. A copied token can be replayed/forked during its lifetime by someone who possesses the token and binding; this is context integrity, **not authentication or central replay prevention**. Revision numbers are context markers, not server-side concurrency locks. Browser tab duplication may copy session context; use Reset for a fresh conversation. A single local worker is intended: independent workers have independent signing keys. This is not multi-tenancy or production session infrastructure.

Only the service transport, optional reset hook and development URL selection changed on the frontend. Storefront, widget rendering, CSS, animations, timestamps, typing indicators and provider/model controls are untouched. No dependency or model call stage was added. Existing repair can still make a second composition call.

## Independent comparison and first reserved evaluation

`backend/evaluations/conversation_state/development.json` preserves the twelve previously specified conversation contracts. Both arms read the actual customer language through their deterministic parsers; **no interpretation plans are supplied**. Intermediate assistant messages are supplied history doubles. Empty final replies use deterministic recovery only. This evaluates interpretation/state/evidence with controlled history, not live answer quality.

The six previously reserved qualitative contracts were retained with their original utterances and converted to explicit field/evidence expectations before execution. They cover price-range paraphrase, reversing a comparison, a partial mixed correction, an inclusive budget plus two-product comparison, ordinal selection/social turns/stock, and task abandonment. The original form is preserved in `.qa/conversation-state/reserved-original.json`. The implementation source hashes were frozen before the first reserved run.

| Contract set | Baseline | Candidate |
| --- | --- | --- |
| Development, 12 conversations | 6/12 | 11/12 |
| First reserved run, 6 conversations | 1/6 | 2/6 |
| Reserved repeat after separate review fixes | 1/6 | 2/6 |

Artifacts under `.qa/conversation-state/`: `development-final.json`, `reserved-first-run.json`, `reserved-post-review.json`, `reserved-final-repeat.json`, `implementation-freeze-before-reserved.json`, and `integrity.json`. Rows include task fields, effective question, evidence facts/statuses, replies/modes and failure categories. There were **zero provider/model calls** in these runs.

The candidate preserves combined extrema in all three development businesses, resolves both stock variants without repeating clarification, retains mixed-request rechecks and survives social turns/truncation. It retains genuinely necessary clarification controls. Separate in-memory price-change tests verify that rechecks can produce different winners from current facts without changing merchant files.

Remaining failures:

- “Two ends of your price range” does not establish both extrema in the first place.
- A natural instruction to reverse comparison roles is not understood as a comparison update.
- Replacing the product in a mixed question loses the unchanged document subquestion.
- Combining a changed inclusive budget with “compare the cheapest two” is not represented correctly.
- Existing document retrieval still adds irrelevant shipping/returns evidence to one price-confirmation development case. It was deliberately not changed.

The automatic category for the mixed correction is `retrieval`, because the asserted final field is missing selected evidence. Inspection shows the upstream cause is loss of the retained document subquestion, an interpretation/state limitation. Surface contract categories require this manual causal review. Provider/configuration/transport failures retain their separate diagnostic categories; answer quality is marked not evaluated offline and manual review required live. Live rows separately count answer-check failures that required repair or recovery, even when the task/evidence contract passes. A preserved answer with an undetected unsupported claim still requires manual review; these checks are not semantic truth proofs.

## Separately reported changes after the first reserved run

These were code-review corrections, not tuning to reserved phrasing. The first-run artifact remains intact and subsequent reserved runs are not described as unseen:

1. **Resolved-question context:** inspection showed that generation could lose the original task question after transcript truncation even though execution/checks retained it. Candidate evidence now includes that explicitly untrusted question. An API/provider-double regression covers a resumed mixed question with no supplied transcript.
2. **Pending-task hijacking:** an independent probe showed that an explicit new product-price question could be treated as selection for a pending stock task. Resolution now checks for an explicit operation change before resuming the pending task.
3. **Capability-request hijacking:** a probe showed that asking to check with staff could be rewritten as the previous price recheck. Explicit capability requests are excluded from that confirmation shortcut. Actual capabilities remain unchanged.
4. **Reference integrity:** a shared ambiguous alias cannot establish displayed ordinal order; an ordinal answer without that order stays ambiguous. Selecting multiple targets for the existing single-pair comparison likewise preserves the pending comparison instead of silently switching to catalogue browsing. More than one comparison target remains unsupported in a single task.
5. **Abandonment alignment:** clearing memory also clears the resolved execution task on that turn, avoiding execution of the cancelled policy/product request. Existing no-evidence validation can still make a bare acknowledgement require repair/clarification; that answer-layer limitation is not changed here.

The latter API regression also exposed an existing validator behavior: a bare correct staff-contact denial with no retrieved evidence is rejected as `missing_evidence`, requiring a clarification-bearing repair. The regression preserves and records that behavior; validators were not weakened. It is an answer-validation issue remaining outside this intervention.

The repeated reserved scores are unchanged. These examples are now seen and should not be reused as a claim of fresh generalisation.

## Tests and preserved baseline

Final verification: **336 backend/experimental tests passed**, **20 frontend tests passed**, TypeScript passed and the production build passed. The initial 20 candidate tests also passed in the original backend environment without experimental framework dependencies; the subsequent three reference-integrity/abandonment regressions are included in the complete experimental-environment suite. Backend checks explicitly excluded the real project's `.env` from settings loading; temporary fixture configuration remained available. No credentials were inspected and no paid/live calls were made.

Provider-double API tests exercise successful rechecks, wrong-answer repair, retained correct replies, failures/retry, expiry, malformed/tampered/cross-bound context and unsupported-action denial. Frontend tests cover persistence/reload, model isolation, reset, cancellation/late responses, failed-request retry, expiry and wrong response identity. Reducer/codec tests additionally cover fresh prices/scope, missing references, size limits, schema rejection of capabilities and history-independent continuity. These are not real-model tests.

The previous document retrieval comparison was repeated: all paired rows and summaries remain identical. Document selector bytes, merchant fixtures and provider adapters are unchanged. The baseline continues to pass its original regression checks; candidate-only context fields are excluded from ordinary baseline serialization.

## Testing in the widget

Run the existing backend and frontend normally from the project root:

```powershell
backend/.venv/Scripts/python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
npm run dev
```

Use separate terminals. Open **http://127.0.0.1:5173/?conversation=candidate** for the candidate, choose the working provider/model in the unchanged development controls, and Reset to start clean. Open **http://127.0.0.1:5173/** for the baseline. Provider/model switching isolates stored candidate context. Reset after a backend reload or invalid-context error. The URL switch is enabled only by Vite development mode; it does not migrate the production/default widget.

Exercise explicit combined extrema then recheck, stock ambiguity followed by selecting both, price → social turn → price reference, new topic, and Reset → an unresolved pronoun. Also try the documented remaining failures. Changing a price in a copied test fixture should change a recheck result; do not test with real customer data. The widget still uses backend settings credentials with process-over-dotenv precedence.

## Repeat comparisons and smallest live command

Offline development and already-seen reserved runs:

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.evaluations.conversation_state --output .qa/conversation-state/development-repeat.json
backend/.venv-experiment/Scripts/python.exe -m backend.evaluations.conversation_state --split reserved --output .qa/conversation-state/reserved-repeat.json
```

Small live paired comparison, **not executed**:

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.evaluations.conversation_state --live --allow-paid --model gpt-4.1-mini --case forma-extrema-recheck --output .qa/conversation-state/live-small.json
```

This runs the two-turn scenario against baseline and candidate: four initial generation calls, up to eight with existing repair. Both use the same model, fixture and provider adapter. Unlike controlled history, live runs use each arm's own generated replies; histories can diverge. No interpretation model or graph is invoked. Failures remain visible, and saved answer modes/calls/token usage/latency accompany the contract results. Cost remains unknown without pricing inputs; these scores do not certify live factual answers—manually review both replies and repairs.

The CLI consumes its **process environment** credentials and does not load `backend/.env`. Deliberately use the intended credential source; the working widget does not prove CLI equivalence. The command requires explicit paid opt-in and can incur charges. To use local inference instead, select `--provider ollama --model YOUR_PROCESS_ALLOWLISTED_MODEL` and omit `--allow-paid`; the default local endpoint is loopback port 11434.

Recommendation: keep this opt-in, retain the measurable state-retention benefits, and review the remaining interpretation representation and validation issues before widening scope. The held-out evidence does not justify declaring general conversational reliability.
