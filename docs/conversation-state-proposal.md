# Conversation continuity: investigation and bounded proposal

Status: investigation only. No application behavior, prompts, merchant data, provider adapters or UI were changed. No model/provider was called; the project `.env` was neither read nor modified. The current document-retrieval intervention is the fixed baseline for this proposed experiment.

## Confirmed architecture and causes

1. **The API carries transcript text, not durable task state.** `app.py:60–69` accepts provider/model/message/history and returns only reply. `apiChatService.ts:71` sends that shape. Browser session storage holds up to 25 messages; `chatSession.ts:28` sends twelve prior messages, each sliced to 2,000 characters. `reasoning.py:11` then takes a contiguous suffix limited to twelve messages/10,000 characters. `interpret()` starts a new `ConversationState` for every request (`reasoning.py:202`). This is request-local reconstruction, not retained application task state.

2. **The retained state cannot represent the complete prior task.** `ConversationState` (`models.py:84`) contains subject, comparison target, candidates, filters/categories, one service topic and a comparison/alternatives pending slot. The request can contain both extrema operations (`models.py:96`), but those operations, their original scope, the full question and completed result bindings are not retained in state. `AnswerEvidence` holds extrema, selected IDs and verified facts for the current execution (`models.py:160`); it is neither returned to the browser as state nor replayed on the next request. `transition_state()` clears subject/candidates for extrema/recommendation/filter tasks (`reasoning.py:182`).

3. **Assistant wording reconstructs focus, but cannot reconstruct task meaning.** `reasoning.py:208` extracts named products from assistant history and assigns subjects/candidates or reorders pending choices. This uses identities, not historical price values: it is not evidence that assistant prices become authoritative. However, changing just assistant wording changes the reconstructed candidates. Even wrong product identities from a prior reply can become candidates. There is no saved mapping of winner IDs to cheapest/most-expensive roles or of displayed choices to a completed request.

4. **Follow-up and clarification support is structurally narrow.** `interpret_request()` primarily resolves one subject for follow-ups recognised by its English reference/ellipsis patterns (`reasoning.py:115`). It does not resume a complete prior operation. An ambiguous stock query with multiple named variants is converted to `clarification` before its original stock task is retained. Pending state is supported only for comparison/alternatives (`reasoning.py:169` onwards). A reply selecting both choices therefore cannot reliably resume the stock request. Constraint keep/set/clear and several named corrections already work; these should be consolidated, not discarded.

5. **Downstream behavior amplifies lost interpretation.** `pipeline.py:12` interprets first, then executes and retrieves. With no resolved task/subjects it may select no records and classify the request as ambiguous. `app.py:243` validates generation against that current evidence; `responses.py:88/166` recovers using that same incomplete request. In the reproduction, a correct extrema answer is rejected as `unsupported_amount`, because the follow-up has no selected price evidence. A prompt exhortation cannot repair that missing application contract.

6. **Bounded history can erase otherwise valid continuity.** With sufficient intervening content, the original subject is removed and a subsequent price reference becomes ambiguous. An explicit reset also loses history by design. Those are different events and currently have no separate durable semantic record.

The observed generic fallback text can be reproduced deterministically. The exact path taken by the user's live model remains unconfirmed: without that turn's diagnostics we cannot tell whether the model initially clarified, failed a check, or reached deterministic recovery. Provider issues and model-quality defects are not established by these probes.

## Offline evidence, with no candidate implementation

Artifacts:

- `.qa/conversation-review/reproduction.json`: four follow-ups after the reported combined result.
- `.qa/conversation-review/development-cases.json` and `baseline-probes.json`: twelve independently specified conversations across Forma, electronics and courses. Required operations, entity IDs, constraints and clarification decisions are asserted; exact reply wording is not scored.
- `.qa/conversation-review/structural-controls.json`: assistant-wording variants, truncation, current-data recalculation, existing experimental reducer controls and a separate document-selector comparison.
- `.qa/conversation-review/reserved-cases.json`: six reserved conversation contracts, two per business, not executed or tuned against. They vary comparison direction, partial mixed corrections, inclusive bounds, ordinal clarification, social turns and explicit task abandonment.

Assistant messages in the baseline probes are scripted history doubles. No composition provider double or real model was invoked. Twelve final-turn contracts produced six passes, five interpretation/reference-resolution failures, and one retrieval-irrelevance failure. This tiny authored set is diagnostic, not a general accuracy benchmark.

| Probe group | Baseline observation |
| --- | --- |
| Combined extrema rechecks in all three businesses | Loses both requested operations; unnecessary clarification or empty evidence |
| Stock ambiguity followed by selecting both variants | Retrieves the two variants but continues clarifying rather than resuming stock lookup |
| Mixed seminar price + recording-access recheck | Loses the mixed request and retrieves no supporting entries |
| Budget replacement then clearing; named subject correction; comparison → stock; explicit topic switches | Selected controls preserve expected task/subject behavior |
| Fresh ambiguous router reference; reference with no context | Correctly requires clarification |
| Frustration between a named price question and confirmation | Preserves subject, but adds irrelevant shipping/returns records |

The last row is a **separate retrieval issue**: swapping only the frozen document selector removes those extra records while leaving the interpreted request identical. It must not be credited as a state improvement or fixed in this intervention. The document-retrieval code remains fixed for the next comparison.

Controlled assistant wording changes candidate sets while keeping merchant facts fixed. Truncation retains five 2,000-character messages and loses the earlier subject. In a separate in-memory price update, an explicitly stated extrema query correctly recalculates new winners. No merchant files were changed. Thus deterministic current-data execution is reusable; remembered winning IDs must not replace re-execution.

## Established pattern and existing reusable mechanisms

[Anthropic's guidance](https://www.anthropic.com/research/building-effective-agents) favours simple composed workflows and adding complexity only when warranted. [Haystack's conversational guide](https://haystack.deepset.ai/tutorials/48_conversational_rag) and [notebook source](https://github.com/deepset-ai/haystack-tutorials/blob/main/tutorials/48_Conversational_RAG.ipynb) demonstrate conversation-scoped history and contextual retrieval; the guide marks its ChatMessageStore components as archived and recommends application-owned state for new work. Neither a history store nor a framework interprets task changes automatically.

Our existing experiment already has `Memory.last`, `Memory.pending`, full proposals, explicit constraint updates and a validate-before-mutation transition (`experiments/schema.py:58`, `workflow.py:65`). Oracle transition controls preserve both extrema and catalogue scope in all three businesses, and preserve a pending stock task when both variants are explicitly selected. These checks prove existing reducer mechanics only: a human supplied the structured proposal. They do not show that the ordinary parser understands those utterances.

Adapt those state-management ideas in ordinary Python/Pydantic. Do not promote the experimental workflow: it also introduces model interpretation, sectioned composition, separate policy normalization and graph orchestration. Reusing it wholesale would confound this experiment. No upstream code copy or new dependency is proposed.

## Smallest coherent design

**Retain one typed conversation record separately from the transcript, and make a resolved task the common input to execution, evidence and checks.** Extend the existing state/request types and transition function rather than adding a conversation-category router.

The record needs:

- A schema version and conversation revision.
- The current/resumable request: supported operations with their parameters, original scope, active constraints and original customer question. Preserve a mixed question in full rather than discarding its document portion because the primary operation was a price lookup.
- Subject/target and ordered result references, including backend-computed role bindings such as cheapest/most-expensive. Keep identifiers and provenance, not prices or policy conclusions.
- A pending full request, unresolved slots and bounded candidate IDs. Resolution fills those slots while keeping the original task and constraints.

The existing interpreter should accept this previous record directly and propose a field update. One transition applies explicit keep/set/replace/clear semantics, validates IDs/constraints and resolves available reference bindings. This is one parsing/reduction boundary, not a new classifier or a branch per conversational category. Existing language patterns will still need principled, shared reference/update recognition; state storage alone cannot understand arbitrary English.

General behavior follows from that record:

| Behavior | State rule |
| --- | --- |
| Recheck/confirmation | Resume the prior resolved task with its original scope/constraints; rerun current merchant execution. A catalogue recheck must not narrow to the previous two winners. |
| References to a list or result | Resolve against the applicable displayed choices or result roles. Do not treat every returned retrieval record as a displayed choice. |
| Clarification answer | Fill the pending request's unresolved selection, including multiple allowed selections, then resume that request. If still ambiguous, preserve it and clarify the remaining slot. |
| Constraint continuation/correction | Apply only explicitly changed fields; distinguish omitted fields from clearing. Preserve strict/inclusive operators. |
| New topic or named replacement | Replace only the task/focus the customer clearly changed; do not let a comparison target silently become the subject. Retain explicit mixed-request portions where resolution is supported. |
| Social conversation or frustration | Allow a natural reply without overwriting a meaningful task or automatically repeating it. Frustration alone does not establish a new task or abandon the old one. |
| Genuine ambiguity, abandonment or missing context | Clarify; explicit abandonment clears the resumable task. Do not guess a referent from a stale topic. |

**Displayed choices require special care.** Current generation can reorder or mention only some retrieved products. Initially reuse `ordered_mentions` once on an accepted displayed reply, restricting IDs to that turn's verified evidence, to record visible reference order. It must not infer prices, policy facts or extrema roles from the prose. Ambiguous aliases or implicit unnamed options do not establish a trustworthy display order; ask when needed. Remove the repeated reconstruction from old assistant messages. This one-time identity capture is a narrow reuse of an existing function, not a second language-model stage.

**Minimal transport proposal:** backend code computes a bounded versioned state snapshot and returns it alongside `reply`; browser transport stores it opaquely with the existing tab/provider/model session and returns it on the next request. Visual UI and provider SDK adapters remain unchanged. Treat the returned snapshot as untrusted client context: validate schema, sizes, record IDs and business context every time. It conveys no permissions and cannot authorise changes or establish business facts. This avoids a new server cache, session database or infrastructure. It is application-defined context, not authenticated server persistence. A requirement for server-authoritative sessions would be a separate decision.

Reset clears transcript and state. Provider/model or configured business-context switches isolate both. History truncation affects language context but does not silently erase the bounded resumable task; explicit reset/abandonment does. Removed records invalidate affected references and require clarification; changed prices/policies trigger fresh execution, not replayed results. State size remains bounded to the active task, last displayed references and one pending task; older unresolved references can legitimately become unavailable.

State and reply must commit together through the existing cancellation lifecycle. Failed or cancelled requests must not advance completed-result state; retries use the same prior revision. Clarification commits the pending task only when that response is delivered. No previous assistant assertion becomes a verified fact.

## Replacement and dependencies

Replace full-history reconstruction in `reasoning.interpret()` with direct state input for the candidate path. Consolidate constraint precedence and pending-request handling in `transition_state()`. Replace historical assistant-message scans with the bounded accepted-display reference capture. Reuse `InterpretedRequest`, catalogue execution, document selection and factual validation contracts; do not maintain a second executor or bespoke reply templates.

This cannot be a change to `ConversationState` alone. The current API discards state, and retrieval/validation/fallback receive the raw follow-up rather than a shared resolved task. An eventual implementation requires additive request/response transport fields, session persistence/reset handling, and a resolved-request entry point into the pipeline. Retrieval and existing text-sensitive checks/fallback must use the same resolved task and effective task question while generation still sees the actual customer utterance. That is input alignment, not permission to weaken checks or change policy arithmetic. Characterise any resulting validator differences separately.

First prototype these dependencies inside an isolated caller-owned conversation adapter with the current parser/composer. Do not wire the widget or change the default pipeline until the paired checks establish value. For legacy clients, an eventual optional-state compatibility path can retain bounded history replay when no snapshot is present; do not merge transcript-inferred focus over an available validated record. Plan to retire that temporary replay path rather than accumulating two permanent state engines.

Partial corrections to mixed questions are the main representational risk. A saved original question prevents wholesale loss, but the existing single primary operation cannot express every independently editable subrequest. Do not claim that adding `last_request` solves arbitrary mixed conversation. Evaluate whether existing operations plus bound document query suffice; if a list of independently editable requests becomes necessary, demonstrate it with the reserved cases and treat that schema/execution extension as a separately reviewed dependency. No automatic promotion of the experimental six-task plan format is proposed.

## Validation before adoption

Keep current document selection, merchant snapshots, prompts, provider/model, execution rules and repair limit identical in both arms. Compare today's post-retrieval baseline with only the candidate conversation adapter; do not compare against the broader graph/plain experiment as a substitute.

1. Deterministic transition/reference tests: both extrema/scope; constrained result lists; comparison direction; explicit set/replace/clear; pending multi-selection; named correction; topic changes; mixed request preservation; social turns; necessary ambiguity; reset, truncation and cancellation. Assert task fields and current verified facts, not exact text. Mutate prices/policies only in copied fixtures to test freshness; inject wrong assistant prices/IDs and malformed state to test authority boundaries.
2. Identical scripted histories in paired replay isolate state reconstruction. Separate closed-loop runs use each arm's own generated/double replies to expose display-order and accumulating-history differences. Label those two designs distinctly.
3. Provider-double/API tests: preserve independently correct responses, reject incorrect prices/policies and unsupported actions, and commit state correctly for success, repair, fallback, cancellation and failure. Keep operational failures visible. Doubles are not live-language-quality evidence.
4. Evaluate the six reserved contracts once after implementation choices are fixed. Do not tune on them and continue calling them unseen. Expand each business with paraphrases, shuffled topic order and fresh necessary-clarification controls. Inspect unresolved ambiguous cases rather than penalising all clarification.
5. Only with later authorisation, run paired real GPT-4.1 Mini conversations with the same intended credential source; repeat with configured Ollama. Report intent/reference correctness, evidence recall/noise, factual answer correctness, necessary/unnecessary clarification, recovery, provider calls, latency and available token/cost data.

Failure taxonomy: provider/transport/configuration or timeout; interpretation/reference/state failure; retrieval missing/irrelevant/conflicting evidence with a correct resolved task; and composition/validation/recovery answer failure despite correct task/evidence. Include raw and post-repair outcomes. Wrong task causing absent evidence is primarily an interpretation failure, not automatically a retrieval defect. Unlabelled cases require manual review.

No candidate scores or live answer-quality claims are available at this stage. The evidence justifies testing explicit task retention first; it does not justify a framework, another model stage or a claim of complete conversational understanding.
