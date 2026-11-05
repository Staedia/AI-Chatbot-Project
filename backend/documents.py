"""Independent merchant-document matching plus verified catalogue evidence; no arithmetic."""
from backend.matching import tokens
from backend.models import Entry, InterpretedRequest, CatalogueResult


def document_scores(entries: list[Entry], question: str) -> dict[str, float]:
    """Retrieve non-product text without requiring an interpreted operation/topic.

    Reuse the lexical vocabulary and metadata weighting. Body-only matches receive
    half the metadata weight; repeated words do not inflate a document's score.
    Body-only admission needs two distinct matching terms, avoiding a lone common
    word (for example a price term) pulling unrelated policies into the evidence.
    Product records remain exclusively governed by the catalogue executor.
    """
    query = tokens(question)
    scores = {}
    for entry in entries:
        if entry.category == 'product':
            continue
        metadata = tokens(entry.title + ' ' + ' '.join(entry.keywords))
        body_only = tokens(entry.content) - metadata
        metadata_matches = len(query & metadata)
        body_matches = len(query & body_only)
        score = metadata_matches + .5 * body_matches if metadata_matches or body_matches >= 2 else 0
        if score:
            scores[entry.id] = score
    return scores


def select_documents(entries: list[Entry], question: str, request: InterpretedRequest,
                     execution: CatalogueResult) -> tuple[list[Entry], bool]:
    query = tokens(question)
    eligible = set(execution.product_ids)
    required = set(execution.required_ids)
    categories = set(request.service_topics)
    focus = {id for id in (request.subject_id,request.target_id) if id} | set(request.candidate_ids)
    tag_matches = {e.id for e in entries if e.product and query & tokens(' '.join(e.product.tags)+' '+e.product.category)}
    documents = document_scores(entries, question)
    ranked = []
    for entry in entries:
        index = tokens(entry.title + ' ' + ' '.join(entry.keywords))
        score = len(query & index)
        if entry.category == 'product':
            if entry.id not in eligible:
                continue
            score += 20 if entry.id in focus and not execution.constraints else 15 if entry.id == request.target_id else 3
            if entry.id in tag_matches:
                score += 6
            # Merchant content expands natural-language matching without identifying
            # a product from a generic prose word such as "original" or "soft".
            score += len(query & tokens(entry.content)) / 10
        else:
            score = documents.get(entry.id, 0)
            # Preserve existing policy/follow-up priority without making it a
            # prerequisite for retrieving independently relevant documents.
            if entry.category in categories:
                score += 30 if entry.category in {'shipping', 'returns'} else 12
        if score:
            ranked.append((score, entry))
    ranked.sort(key=lambda pair: (pair[1].id not in required, -pair[0], pair[1].id))
    selected, used = [], 0
    for _, entry in ranked:
        # Bound actual JSON evidence, including optional merchant metadata.
        size = len(entry.model_dump_json())
        if len(selected) >= 6:
            break
        if used + size > 18000:
            continue
        selected.append(entry)
        used += size
    return selected, len(ranked) > len(selected)
