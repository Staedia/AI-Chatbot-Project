"""Deterministic interpretation followed by one explicit conversation-state transition."""
import re
from backend.models import ConversationState, InterpretedRequest, FilterUpdate, CategoryUpdate, SearchScope, Entry
from backend.matching import normal, product_scores, broad_request, service_topics, tokens
from backend.catalogue import parse_budget

MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CHARACTERS = 10000


def bounded_history(history):
    result, remaining = [], MAX_HISTORY_CHARACTERS
    for turn in reversed(history[-MAX_HISTORY_MESSAGES:]):
        if len(turn['content']) > remaining:
            break
        result.insert(0, turn)
        remaining -= len(turn['content'])
    return result


def ordered_mentions(text, products):
    """Catalogue identifiers only; never extract factual values from history."""
    found = product_scores(text, products)
    normalized = normal(text)
    positions, occupied = {}, []
    names = [(normal(name), entry.id) for entry in products if entry.id in found for name in [entry.title, *(entry.product.aliases if entry.product else [])]]
    for name, id in sorted(names, key=lambda pair: -len(pair[0])):
        if not name:
            continue
        for match in re.finditer(rf'(?<!\w){re.escape(name)}(?:s)?(?!\w)', normalized):
            if any(a <= match.start() and b >= match.end() and (a, b) != match.span() for a, b in occupied):
                continue
            positions[id] = min(positions.get(id, len(normalized)), match.start())
            occupied.append(match.span())
    def position(entry):
        if entry.id in positions:
            return positions[entry.id]
        names = [entry.title, *(entry.product.aliases if entry.product else [])]
        hits = [normalized.find(normal(name)) for name in names if normal(name) in normalized]
        return min(hits) if hits else len(normalized)
    return [e.id for e in sorted((e for e in products if e.id in found), key=position)]


def interpret_request(question: str, previous: ConversationState, products: list[Entry]) -> InterpretedRequest:
    """Resolve intent/IDs and describe updates; never calculate prices or mutate state."""
    direct = ordered_mentions(question, products)
    topics = service_topics(question)
    damaged = bool(re.search(r'\b(damaged|broken|defective|faulty)\b', question, re.I))
    if damaged:
        topics.add('returns')
    categories = sorted({e.product.category for e in products if e.product and e.product.category and re.search(rf'(?<!\w){re.escape(normal(e.product.category))}(?:s)?(?!\w)', normal(question))})
    request = InterpretedRequest(service_topics=sorted(topics), damaged_claim=damaged, product_categories=categories)
    request.policy_issue = 'damaged' if damaged else 'delivery_guarantee' if 'shipping' in topics and re.search(r'guarantee|promise', question, re.I) else 'general'
    ordinal = re.fullmatch(r'(?:the )?(first|second|third|fourth|last)(?: one| item| product)?[.!?]?', question.strip(), re.I)
    if ordinal and previous.candidate_ids:
        index = {'first':0, 'second':1, 'third':2, 'fourth':3, 'last':-1}[ordinal[1].lower()]
        direct = [previous.candidate_ids[index]] if index < len(previous.candidate_ids) else []
        if not direct:
            request.reason = 'ambiguous_reference'
            request.candidate_ids = list(previous.candidate_ids)
    selection = normal(question).removeprefix('the ').removesuffix(' please')
    named_selection = any(selection == normal(name).removeprefix('the ') for e in products if e.id in direct for name in [e.title, *(e.product.aliases if e.product else [])])
    if previous.pending_operation and len(direct) == 1 and (ordinal or named_selection) and (not previous.candidate_ids or direct[0] in previous.candidate_ids):
        request.operation, request.requested_relation = previous.pending_operation, previous.pending_relation
        request.subject_id = direct[0] if previous.pending_slot == 'subject' else previous.subject_id
        request.target_id = direct[0] if previous.pending_slot == 'target' else previous.comparison_target_id
    else:
        relative = re.search(r'\b(cheaper|less expensive|more expensive) than\s+(.+)', question, re.I)
        inverted = re.search(r'\b(cheaper|less expensive|more expensive) (?:is|are) (.+?) than (.+)', question, re.I) if not relative else None
        if relative or inverted:
            left, right, relation = (question[:relative.start()], relative[2], relative[1]) if relative else (inverted[2], inverted[3], inverted[1])
            lhs, rhs = ordered_mentions(left, products), ordered_mentions(right, products)
            request.operation = 'alternatives' if not lhs and re.search(r'anything|something|alternatives?|options?|products?|show|find|what ', left, re.I) else 'comparison'
            request.requested_relation = 'more_expensive' if relation.lower() == 'more expensive' else 'cheaper'
            request.subject_id = lhs[0] if len(lhs) == 1 else previous.subject_id if not lhs and re.search(r'\b(it|this|that)\b', left, re.I) else None
            request.target_id = rhs[0] if len(rhs) == 1 else previous.subject_id if not rhs and re.fullmatch(r'(?:it|that|this|that one|this one)[?.!]*', right.strip(), re.I) else None
            if len(lhs) > 1 or len(rhs) > 1 or not request.target_id or (request.operation == 'comparison' and not request.subject_id):
                request.reason = 'ambiguous_reference'
                request.candidate_ids = rhs if len(rhs) > 1 else lhs if len(lhs) > 1 else []
        else:
            budget = parse_budget(question, products, direct)
            extremes = []
            if re.search(r'\b(cheapest|least expensive|lowest priced)\b', question, re.I):
                extremes.append('cheapest')
            if re.search(r'\b(most expensive|highest priced|priciest)\b', question, re.I):
                extremes.append('most_expensive')
            if extremes:
                request.operation, request.operations = extremes[0], extremes
            elif budget:
                request.operation = 'budget_filter'
            elif re.search(r'\b(compare|versus|vs|difference)\b', question, re.I) and len(direct) == 2:
                request.operation = 'comparison'
                request.subject_id, request.target_id = direct
            elif topics:
                request.operation = 'policy'
            elif re.search(r'\b(stock|available|availability)\b', question, re.I):
                request.operation = 'availability'
            elif (broad_request(question) or any(e.product and tokens(question) & tokens(' '.join(e.product.tags) + ' ' + e.product.category) for e in products)) and not direct:
                request.operation = 'recommendation'
            if budget:
                request.budget_update = FilterUpdate(mode='set', values=budget)
            elif request.operation in {'cheapest','most_expensive'}:
                currencies = {e.product.currency for e in products if e.product and re.search(rf'\b{e.product.currency}\b', question, re.I)}
                if len(currencies) == 1:
                    request.budget_update = FilterUpdate(mode='set', values={'currency':next(iter(currencies))})
            if direct and not request.subject_id:
                if len(direct) == 1:
                    request.subject_id = direct[0]
                elif request.operation in {'cheapest','most_expensive','budget_filter','recommendation'}:
                    request.candidate_ids = direct
                else:
                    request.unresolved_operation = request.operation
                    request.reason, request.operation = 'ambiguous_reference', 'clarification'
                    request.candidate_ids = direct
            if not direct and request.operation in {'lookup','availability'}:
                reference = re.search(r'\b(it|its|that|this|those|them|confirm|sure|same)\b', question, re.I)
                elliptical = normal(question) in {'how much','how long','what price','what is the price','what is the cost'}
                if reference or elliptical or ordinal:
                    request.subject_id = previous.subject_id
                    if not request.subject_id and previous.candidate_ids:
                        request.unresolved_operation = request.operation
                        request.operation, request.reason = 'clarification', 'ambiguous_reference'
                        request.candidate_ids = list(previous.candidate_ids)
                    elif not request.subject_id and previous.service_topic:
                        request.operation, request.service_topics = 'policy', [previous.service_topic]
                    elif not request.subject_id:
                        request.reason = 'ambiguous_reference'
                elif re.search(r'\b(tell me about|how much is|price of|what about|do you sell)\b', question, re.I):
                    request.reason = 'unknown_product'
    # Explicit update precedence is independent of whichever operation was selected.
    whole = bool(re.search(r'\b(?:entire|whole|full) (?:available )?catalog(?:ue)?\b|\b(?:all products|everything)\b', question, re.I))
    clear_budget = bool(re.search(r'\b(?:forget|clear|remove|ignore|drop) (?:my |the |that |your )?(?:budget|price (?:filter|limit)|filters?)\b|\bno (?:budget|price limit)\b', question, re.I))
    clear_categories = bool(re.search(r'\b(?:forget|clear|remove|drop) (?:the |my )?(?:category|categories|all filters)\b', question, re.I))
    if request.operation == 'alternatives' and request.target_id and request.reason == 'matched':
        request.budget_update = FilterUpdate(mode='set', values={'reference_id':request.target_id,'relative':request.requested_relation})
    elif request.budget_update.mode != 'set':
        if clear_budget or whole or request.operation in {'comparison','policy'} or direct or categories and not re.search(r'(?:same|that) budget', question, re.I):
            request.budget_update = FilterUpdate(mode='clear')
        elif request.operation == 'recommendation':
            request.budget_update = FilterUpdate(mode='clear')
    if categories:
        request.category_update = CategoryUpdate(mode='set', values=categories)
    elif whole or clear_categories or request.operation in {'comparison','policy'} or direct:
        request.category_update = CategoryUpdate(mode='clear')
    if whole:
        request.scope = SearchScope(mode='catalogue')
    elif request.operation in {'comparison','lookup','availability','clarification'}:
        request.scope = SearchScope(mode='subset', product_ids=list(dict.fromkeys([*[id for id in (request.subject_id,request.target_id) if id], *request.candidate_ids])))
    elif direct and request.operation != 'alternatives':
        request.scope = SearchScope(mode='subset', product_ids=direct)
    if not request.operations:
        request.operations = [request.operation]
    return request


def transition_state(previous: ConversationState, request: InterpretedRequest) -> ConversationState:
    """Apply keep/set/clear and scope precedence once, before any selection/execution."""
    state = previous.model_copy(deep=True)
    if request.scope.mode == 'catalogue':
        state.active_filters, state.active_categories = {}, []
    for update, field in [(request.budget_update,'active_filters'),(request.category_update,'active_categories')]:
        if update.mode == 'clear':
            setattr(state, field, {} if field == 'active_filters' else [])
        elif update.mode == 'set':
            setattr(state, field, update.values.copy())
    if request.operation in {'budget_filter','alternatives','recommendation','cheapest','most_expensive'}:
        request.constraints = dict(state.active_filters)
        request.product_categories = list(state.active_categories)
    else:
        request.constraints = {}
    state.pending_operation = state.pending_slot = state.pending_relation = None
    if request.operation in {'comparison','alternatives'}:
        if request.operation == 'comparison':
            state.subject_id = request.subject_id
        state.comparison_target_id = request.target_id
        state.service_topic = None
        state.candidate_ids = list(request.candidate_ids) if request.reason == 'ambiguous_reference' else []
        if request.reason == 'ambiguous_reference':
            state.pending_operation, state.pending_relation = request.operation, request.requested_relation
            state.pending_slot = 'target' if not request.target_id else 'subject'
    elif request.operation == 'policy':
        state.subject_id, state.comparison_target_id, state.candidate_ids = request.subject_id, None, []
        state.service_topic = next((topic for topic in ('returns','shipping','faq') if topic in request.service_topics), None)
    elif request.operation in {'budget_filter','recommendation','cheapest','most_expensive'} or request.scope.mode == 'catalogue':
        state.subject_id, state.comparison_target_id, state.candidate_ids, state.service_topic = None, None, [], None
    elif request.subject_id:
        state.subject_id, state.comparison_target_id, state.candidate_ids, state.service_topic = request.subject_id, None, [], None
    elif request.candidate_ids:
        state.subject_id, state.candidate_ids = None, list(request.candidate_ids)
    elif request.reason == 'unknown_product':
        state.subject_id, state.candidate_ids, state.active_filters, state.active_categories = None, [], {}, []
    if request.constraints.get('error'):
        request.reason = request.constraints['error']
    request.state = state
    return state


def interpret_one(question, state, products, *, explicit=False):
    request = resolve_context(question, state, products) if explicit else interpret_request(question, state, products)
    if request.retain_task:
        request.state = state.model_copy(deep=True)
        return request
    if request.abandon_task:
        request.state = ConversationState()
        return request
    transition_state(state, request)
    return request


def resolve_context(question, previous, products):
    """The existing interpreter plus task/reference updates, with no transcript replay.

    This remains bounded English interpretation, not a semantic language model.
    Recognizers describe updates; transition_state still applies constraints once.
    """
    context = previous.model_copy(deep=True)
    if previous.displayed_ids:
        context.candidate_ids = previous.displayed_ids.copy()
    request = interpret_request(question, context, products)
    text = normal(question)
    direct = ordered_mentions(question, products)
    plural = bool(re.search(r'\b(both|all|those|them)\b', text))
    confirmation = bool(re.search(r'\b(recheck|check|verify|confirm|sure|certain|correct|accurate)\b', text))
    social = bool(re.search(r'\b(thanks|thank|hello|hi|hey|frustrating|frustrated|annoying|upset)\b', text))
    substantive = bool(direct or service_topics(question) or re.search(
        r'\b(price|cost|stock|availability|available|cheapest|expensive|budget|under|over|between|compare|shipping|returns)\b', text))
    if re.fullmatch(r'(?:please )?(?:forget|drop|cancel|leave|clear) (?:that|this|it|the request|my request)(?: please)?', text):
        # Clear the resolved task as well as its retained state. A cancellation
        # must not execute a stale product/policy request on this very turn.
        return InterpretedRequest(abandon_task=True, effective_question=question,
                                  scope=SearchScope(mode='subset'))
    if social and not substantive:
        request.subject_id, request.candidate_ids = None, []
        request.scope = SearchScope(mode='subset')
        request.reason, request.operation, request.operations = 'matched', 'lookup', ['lookup']
        request.retain_task = True
        return request
    pending = previous.pending_task
    operation_cue = bool(re.search(r'\b(price|cost|stock|availability|available|compare|cheaper|expensive|shipping|returns|budget|under|over|between)\b', text))
    proposed_operation = request.unresolved_operation or request.operation
    changes_pending_operation = bool(pending and operation_cue and proposed_operation != pending.operation)
    capability_request = bool(re.search(r'\b(contact|call|email|staff|team|manager|agent|order|refund|update|approve|submit|transfer|account)\b', text))
    choices = previous.displayed_ids or (pending.candidate_ids if pending else [])
    ordinal = re.fullmatch(r'(?:the )?(first|second|third|fourth|last)(?: one| item| product)?(?: please)?', text)
    chosen = [id for id in direct if id in choices]
    if ordinal and not previous.displayed_ids and pending:
        # Candidate IDs are not a displayed order. Preserve ambiguity instead of
        # inventing an ordinal binding from storage/catalogue iteration order.
        request = pending.model_copy(deep=True)
        request.reason = 'ambiguous_reference'
        request.effective_question = previous.pending_question
        return request
    if ordinal and choices:
        index = {'first':0, 'second':1, 'third':2, 'fourth':3, 'last':-1}[ordinal[1]]
        chosen = [choices[index]] if index < len(choices) else []
    if plural and choices and not direct:
        chosen = choices.copy()
    if pending and chosen and not changes_pending_operation and not capability_request:
        request = pending.model_copy(deep=True)
        request.operation = request.unresolved_operation or request.operation
        request.operations = [request.operation]
        if request.operation == 'comparison':
            if not request.subject_id and len(chosen) == 1:
                request.subject_id = chosen[0]
            elif not request.target_id and len(chosen) == 1:
                request.target_id = chosen[0]
            else:
                # A single comparison has one subject and one target. Multiple
                # selections must not silently turn it into catalogue browsing.
                request.reason = 'ambiguous_reference'
                request.effective_question = previous.pending_question
                return request
            ids = [id for id in (request.subject_id, request.target_id) if id]
        else:
            request.subject_id = chosen[0] if len(chosen) == 1 else None
            ids = chosen
        request.candidate_ids = chosen if len(chosen) > 1 else []
        request.scope = SearchScope(mode='subset', product_ids=ids)
        request.reason = 'matched'
        request.effective_question = previous.pending_question
    elif confirmation and previous.last_task and not direct and not substantive and not capability_request:
        request = previous.last_task.model_copy(deep=True)
        request.effective_question = previous.task_question
    elif chosen and not pending and (ordinal or plural) and request.operation in {'lookup','availability','clarification','recommendation'}:
        request.operation = 'availability' if re.search(r'\b(stock|availability|available)\b', text) else 'lookup'
        request.operations, request.reason = [request.operation], 'matched'
        request.subject_id = chosen[0] if len(chosen) == 1 else None
        request.candidate_ids = chosen if len(chosen) > 1 else []
        request.scope = SearchScope(mode='subset', product_ids=chosen)
    request.effective_question = request.effective_question or question
    return request


def remember_task(request, result, question, reply, products):
    """Commit only after delivery succeeds; no price/policy values enter memory."""
    state = request.state.model_copy(deep=True)
    if request.abandon_task:
        return ConversationState()
    if request.retain_task:
        return state
    task = request.model_copy(deep=True)
    task.state = ConversationState()
    task.effective_question = None
    # IDs are captured once from accepted display text, restricted to evidence.
    visible = {e.id for e in result.entries if e.category == 'product'}
    names = {}
    for product in products:
        for name in [product.title, *(product.product.aliases if product.product else [])]:
            names.setdefault(normal(name), set()).add(product.id)
    displayed = normal(reply)
    unambiguous = {next(iter(ids)) for name,ids in names.items() if len(ids)==1 and
                   re.search(rf'(?<!\w){re.escape(name)}(?:s)?(?!\w)', displayed)}
    state.displayed_ids = [id for id in ordered_mentions(reply, products) if id in visible & unambiguous][:20]
    effective = request.effective_question or question
    if request.reason == 'ambiguous_reference':
        if request.unresolved_operation:
            task.operation = request.unresolved_operation
            task.operations = [task.operation]
        state.pending_task, state.pending_question = task, effective
    elif request.reason not in {'ambiguous', 'ambiguous_currency'}:
        state.last_task, state.task_question = task, effective
        state.pending_task, state.pending_question = None, ''
    return state


def interpret(question, history, products):
    state = ConversationState()
    for turn in bounded_history(history):
        if turn['role'] == 'user':
            state = interpret_one(turn['content'], state, products).state
        else:
            mentions = ordered_mentions(turn['content'], products)
            if state.pending_operation and mentions:
                choices = [id for id in mentions if id in state.candidate_ids]
                if choices:
                    state.candidate_ids = choices + [id for id in state.candidate_ids if id not in choices]
            if state.subject_id is None and mentions:
                state.candidate_ids = mentions
                if len(mentions) == 1:
                    state.subject_id, state.candidate_ids = mentions[0], []
    return interpret_one(question, state, products)
