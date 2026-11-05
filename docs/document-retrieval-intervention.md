# Independent document retrieval intervention

## Scope

Only the production document selector changed (`backend/documents.py`). Non-product entries now match question tokens against their content as well as their title/keywords. The independent `document_scores(entries, question)` function requires no interpreted operation, conversation state or catalogue result. Metadata matches retain weight 1; distinct body-only matches have weight 0.5. Admission based solely on content needs two distinct terms to avoid pulling unrelated policies into a price lookup from a single shared price word. Repetition does not increase relevance.

Existing policy-topic boosts are preserved for compatibility with follow-ups. Product eligibility, product scores, required product priority, stable ID tie-breaking, the six-record limit and the 18,000-character serialized-record budget are unchanged. Product text cannot admit a product excluded by the catalogue executor.

No evidence schema or assembly change was needed. `pipeline.retrieve()` already merges selected records with verified structured results, filters visible facts by source ID and checks newly selected document dependencies for conflicts. It now receives independently matched documents through the same contract. A document match does not authorise a new policy calculation or establish an unknown product price. Newly found documents can affect existing conflict/validation outcomes through their evidence; those algorithms themselves are unchanged.

Protected-file hashes confirm that catalogue/policy execution, interpretation, conversation handling, grounding/repair prompts, validators, provider adapters, merchant JSON and frontend source were unchanged. No dependency or model stage was added. Existing bounded repair may still produce different call counts when evidence changes; no live call-count or cost improvement is claimed.

## Baseline and independent expectations

`backend/evaluations/document_retrieval/baseline_documents.py` is a byte-identical frozen copy of the selector immediately before this intervention. Its SHA-256 is pinned by a test. The comparison runs the same current, otherwise unchanged pipeline twice, substituting only that selector for the baseline arm. Scoped patches run serially in the development harness, never in the server.

`cases.json` contains 18 independently annotated queries across the existing Forma, electronics and courses fixtures. Required and acceptable evidence IDs were authored from fixture facts before running the evaluation, rather than generated from either selector's output. Nine development cases were evaluated first. Nine reserved paraphrases were then evaluated after regression checks; the algorithm was not tuned after observing reserved results. These are small authored examples, not a blind externally collected benchmark.

Cases cover document-only questions, mixed price/document requests, price comparison plus recording access, unknown products and missing information. Separate component tests cover required-product priority under document saturation, character/record caps, repeated terms, new document conflicts, and independently expected structured prices/currencies in all three businesses.

## Offline results

Full paired rows, source hashes and metric definitions: `.qa/document-retrieval/comparison.json`.

| Metric | Development baseline → candidate | Reserved baseline → candidate |
| --- | --- | --- |
| Cases | 9 → 9 | 9 → 9 |
| Required non-product document recall | 50.0% → 100.0% | 44.4% → 88.9% |
| Required combined document/product evidence recall | 66.7% → 100.0% | 61.5% → 92.3% |
| Irrelevant non-product records, total | 1 → 1 | 1 → 1 |
| Returned non-product records, total | 4 → 7 | 5 → 9 |
| Irrelevant fraction of returned documents | 25.0% → 14.3% | 20.0% → 11.1% |
| Mean serialized evidence characters | 2,058 → 2,522.2 | 2,253 → 2,764.8 |
| Maximum serialized evidence characters | 3,369 → 4,185 | 3,642 → 4,185 |

Across both splits, required document hits were **Forma 4/5 → 5/5**, **electronics 1/5 → 5/5**, and **courses 2/5 → 4/5**. The two irrelevant document occurrences were both in the course fixture and were present in both arms.

Recall is micro-averaged over independently required IDs. Cases with no required evidence do not add recall denominator, but any returned irrelevant documents count. Irrelevance uses the separately labelled acceptable IDs, not just the minimum required IDs. The irrelevant fraction fell because more relevant records were retrieved; the number of irrelevant records did **not** fall. The report also records UTF-8 bytes per row. Context size measures the full serialized `evidence_message` payload, including structured facts and metadata, without a merchant profile; it is not token usage or the complete provider prompt. The record-size budget remains distinct from this full payload size.

Both selectors unnecessarily retrieved the course refund policy for a recording-access duration question in each split. The candidate still misses “Can I revisit the videos later?” because the access record uses different vocabulary. Single-term content-only queries are deliberately conservative. Lexical retrieval is not semantic retrieval, and new matches can introduce noise or expose conflicts. Long catalogues can still exhaust the existing context budget. No claims are made about unseen industries, general factual entailment, live answers, latency or cost.

Interpretation and validation are intentionally unchanged. A mixed question may still receive the wrong operation or a generic clarification/fallback despite newly available evidence. Retrieval recall alone does not demonstrate that the model answers both parts or that existing validators accept only supported claims.

## Verification

313 backend/experimental tests passed, including native provider-double and guardrail regressions, 15 frontend tests passed, TypeScript passed and the production build passed. During backend tests, the settings file reader was patched only in the test process to return no settings for the real `backend/.env`; temporary test fixture settings remained available. The project `.env` was not read or modified. No live or paid requests were made.

Run the evidence comparison without importing application settings/providers:

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.evaluations.document_retrieval --split all --output .qa/document-retrieval/comparison-repeat.json
```

The new component tests can also run without importing application settings:

```powershell
backend/.venv-experiment/Scripts/python.exe -m pytest backend/tests/test_document_retrieval.py backend/experiments/tests/test_document_comparison.py -q
```

## Next live comparison — not executed

The existing evaluation CLI now accepts an additive `document-baseline` arm. Here `baseline` means the current application, including this intervention; `document-baseline` means the frozen pre-intervention selector with the same composition path. No interpreter or graph is involved in these two arms.

Small existing scenario that exercises changed evidence ordering/selection and policy/action boundaries:

```powershell
backend/.venv-experiment/Scripts/python.exe -m backend.experiments.evaluate --live --allow-paid --model gpt-4.1-mini --arms document-baseline baseline --scenario shipping-boundary-and-time --output .qa/document-retrieval/live-small.json
```

This runs three turns per arm, with the same merchant data and model. It can make six initial generation calls and up to twelve total with existing bounded repair. It is a small regression check, not full validation of the new document-only/mixed cases. Manually inspect saved replies and operational failures separately from answer scores before expanding to those cases and other businesses. For multi-turn runs, each arm retains its own generated history, so downstream histories can diverge; offline evidence comparisons above use identical empty history for each paired question.

The experimental CLI still reads credentials from its process environment and does not load `backend/.env`. Deliberately configure the intended credential source in that terminal; a working widget does not establish CLI credential equivalence. No credential-loading change was made. The command is opt-in, may incur charges and has not been executed. Replace the OpenAI options with `--provider ollama --model YOUR_ALLOWLISTED_MODEL` to repeat using the configured local model, keeping the same two arms and scenario.
