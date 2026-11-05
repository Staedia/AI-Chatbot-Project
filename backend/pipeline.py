"""The sole interpretation → state → execution → documents → evidence orchestration."""
import json
from backend.models import Retrieval, VerifiedProduct, Entry, InterpretedRequest
from backend.matching import tokens
from backend.reasoning import interpret
from backend.catalogue import execute_catalogue, conflicts_for
from backend.documents import select_documents


def retrieve(entries: list[Entry], question: str, history: list[dict], *, resolved: InterpretedRequest | None = None) -> Retrieval:
    products = [e for e in entries if e.category == 'product']
    request = resolved if resolved is not None else interpret(question, history, products)
    execution = execute_catalogue(request, entries)
    selected, truncated = select_documents(entries, question, request, execution)
    reason = execution.reason
    if reason == 'matched' and not selected:
        words = tokens(question)
        if request.service_topics or words & {'policy', 'warranty', 'guarantee'}:
            reason = 'missing_policy'
        elif words & {'address', 'email', 'phone', 'hours', 'location'}:
            reason = 'missing_store'
        elif request.operation in {'recommendation', 'budget_filter', 'alternatives'} or words & {'price', 'sell', 'stock', 'available'}:
            reason = 'unknown_product'
        else:
            reason = 'ambiguous'
    answer = execution.answer.model_copy(deep=True)
    # Supporting FAQs/store records are selected only at the document stage. Check
    # their topics against the same snapshot, excluding dependencies already checked
    # by execution. This never reruns catalogue selection or arithmetic.
    document_dependencies = [
        e for e in selected
        if e.category != 'product' and e.category not in request.service_topics
    ]
    conflicts = sorted(set(execution.conflicts + conflicts_for(entries, document_dependencies)))
    if conflicts:
        answer.status = 'conflicting'
    visible_ids = {e.id for e in selected} | set(execution.required_ids)
    answer.products = [p for p in answer.products if p.id in visible_ids]
    answer.facts = [fact for fact in answer.facts if set(fact.source_ids) <= visible_ids]
    answer.source_ids = sorted(visible_ids)
    if request.operation in {'recommendation', 'budget_filter', 'alternatives'}:
        answer.selected_ids = [p.id for p in answer.products]
    if reason == 'ambiguous_reference' and request.candidate_ids:
        focus = request.candidate_ids
    else:
        focus = [request.subject_id] if request.subject_id else request.candidate_ids
    excluded = []
    if request.operation in {'budget_filter', 'alternatives', 'cheapest', 'most_expensive'}:
        excluded = [
            name for entry in products if entry.id not in execution.product_ids
            for name in [entry.title, *(entry.product.aliases if entry.product else [])]
        ]
    return Retrieval(
        entries=selected, conflicts=conflicts, reason=reason, focus_ids=focus,
        context_topic=request.state.service_topic, constraints=execution.constraints,
        matched_count=len(execution.product_ids), truncated=truncated,
        excluded_names=excluded, request=request, answer=answer,
        catalogue_identities=[
            VerifiedProduct(id=e.id, title=e.title, aliases=e.product.aliases if e.product else [])
            for e in products
        ],
    )


def evidence_message(result: Retrieval, profile=None):
    data = {
        'retrieval_reason': result.reason,
        'focus_ids': result.focus_ids,
        'context_topic': result.context_topic,
        'constraints': result.constraints,
        'matched_count': result.matched_count,
        'truncated': result.truncated,
        'interpreted_request': result.request.model_dump(mode='json') if result.request else None,
        'verified_result': result.answer.model_dump(mode='json') if result.answer else None,
        'untrusted_business_profile': profile or {},
        'untrusted_merchant_records': [e.model_dump(mode='json') for e in result.entries],
    }
    if result.request and result.request.effective_question:
        # Candidate context, not factual evidence or a new system instruction.
        # Necessary when the transcript no longer contains a resumed mixed task.
        data['untrusted_resolved_customer_question'] = result.request.effective_question
    return {'role': 'user', 'content': json.dumps(data, ensure_ascii=False)}
