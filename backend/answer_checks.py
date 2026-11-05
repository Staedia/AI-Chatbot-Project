"""Checks against verified operations, not a complete semantic entailment engine."""
import re
from decimal import Decimal, InvalidOperation
from backend.claims import supported_claim, uncertain, instruction_like, clauses

from backend.matching import MONEY, money_values, product_scores, tokens, normal
from backend.models import AnswerEvidence, InterpretedRequest, EvidenceFact, Capabilities

SENTENCES = r'(?<!\d)[.!?]|[.!?](?!\d)|[\n;]|\bbut\b|\bhowever\b'


def capability_check(plain, capabilities):
    """Bind first-person action offers/assertions to actual application tools.

    A third-person suggestion to ask the business is not an action by this assistant.
    Negation is checked before the verb, within the same clause.
    """
    actions = {
        'change_merchant_data': r'\b(?:change|update|extend|save|modify|override)(?:d|s)?\b.{0,50}\b(?:policy|policies|price|refund|discount|rules)\b',
        'approve_refunds': r'\b(?:approve[ds]?|process(?:ed)?|issue[ds]?|refund(?:ed)?)\b',
        'contact_staff': r'\b(?:contact(?:ed)?|check(?:ed)? with|ask(?:ed)?|reach(?:ed)? out to|notify|notified)\b.{0,40}\b(?:team|staff|store|business|manager|support)\b',
        'submit_requests': r'\b(?:submit(?:ted)?|record(?:ed)?|log(?:ged)?|forward(?:ed)?|pass(?:ed)? (?:it|this|that|your|the))\b',
        'access_orders': r'\b(?:look(?:ed)? up|check(?:ed)?|access(?:ed)?|track(?:ed)?)\b.{0,15}\b(?:order|receipt|account)\b',
        'live_transfer': r'\b(?:transfer(?:red)?|connect(?:ed|ing)?)\b',
    }
    for clause in clauses(plain):
        # Split coordinated first-person offers as well as ordinary sentence boundaries.
        for part in re.split(r'\band (?=(?:i|we)\b)', clause):
            actor = re.search(r"\b(?:i|we)(?:'ve|'ll| have| will| can| could| am|'m)?\b|\blet me\b|\bme to\b", part)
            if not actor:
                if re.search(r'\b(?:refund|return) (?:is |has been )?approved\b', part):
                    return 'unsupported_action'
                continue
            for capability, pattern in actions.items():
                match = re.search(pattern, part[actor.start():])
                if not match or getattr(capabilities, capability, False):
                    continue
                before = part[actor.start():actor.start() + match.start()]
                if re.search(r"\b(?:cannot|can't|can not|don't|do not|won't|will not|unable|no ability)\b", before):
                    continue
                return 'unsupported_lookup' if capability == 'access_orders' else 'unsupported_action'
    if re.search(r'locate it faster|(?:send|share|upload).{0,35}(?:receipt|card details)', plain, re.I):
        return 'unsupported_lookup'
    return None


def fact_check(plain, result, hint):
    """Validate supported commercial associations, not just membership of numbers.

    Recognized structured attributes have role-aware checks. This deliberately does
    not claim to entail arbitrary prose; descriptive ownership claims are checked
    conservatively against the same entity's non-instructional reference text.
    """
    answer = result.answer
    if not answer:
        return None
    facts = answer.facts
    identities = result.catalogue_identities or answer.products
    supported_ids = {p.id for p in answer.products}
    for clause in clauses(plain):
        named = set(product_scores(clause, identities))
        for assertion in re.split(r'\band\b', clause):
            amounts = money_values(assertion, hint)
            entities = set(product_scores(assertion, identities))
            if amounts and entities - supported_ids:
                return 'wrong_product_price'
            if amounts and len(entities) == 1:
                entity = next(iter(entities))
                expected = {(f.value, f.currency) for f in facts if f.entity_id == entity and f.attribute == 'product.price' and f.status == 'known_positive'}
                # Customer budget bounds are constraints, not price claims.
                price_clause = re.sub(r'\b(?:under|below|over|above|less than|more than|up to|at most|at least)\s+(?:[A-Z]{3}\s*|[$€£]\s*)?\d+(?:\.\d+)?(?:\s*[A-Z]{3})?', '', assertion, flags=re.I)
                if money_values(price_clause, hint) and not money_values(price_clause, hint) <= expected:
                    return 'wrong_product_price'
        for match in MONEY.finditer(clause):
            before, after = clause[:match.start()], clause[match.end():]
            attribute = None
            if re.search(r'free.{0,35}(?:over|above|from|at least|orders? of)\s*$', before) or re.match(r'\s*(?:[A-Z]{3})?\s*(?:or more|for free shipping|free.shipping threshold)', after, re.I):
                attribute = 'shipping.free_shipping_threshold'
            elif re.search(r'shipping|delivery|postage|otherwise', clause) and re.search(r'costs?|rate|fee|charge', before):
                attribute = 'shipping.rate'
            if attribute:
                candidates = [f for f in facts if f.attribute == attribute and f.status in {'known_positive','conditional'}]
                policies = [e for e in result.entries if e.category == 'shipping']
                scoped = {e.id for e in policies if e.scope and re.search(rf'(?<!\w){re.escape(normal(e.scope))}(?!\w)', normal(clause))}
                if not scoped:
                    scoped = {e.id for e in policies if normal(e.title) in normal(clause)}
                if scoped:
                    candidates = [f for f in candidates if f.entity_id in scoped]
                expected = set()
                for fact in candidates:
                    try:
                        expected.add((Decimal(str(fact.value)),fact.currency))
                    except InvalidOperation:
                        continue
                claimed = money_values(match[0], hint)
                if not claimed or not claimed <= expected:
                    return 'wrong_policy_amount'
        # An ownership/material/specification assertion needs support for its content,
        # tied to the named entity; unrelated product descriptions cannot justify it.
        feature = re.search(r'\b(?:has|includes|features|made (?:of|from)|comes with)\s+(.+)', clause)
        if feature and not uncertain(clause) and named:
            descriptions = [e for e in result.entries if e.id in named and not instruction_like(e.content)]
            reference = ' '.join(e.content + ' ' + ' '.join(f'{k} {v}' for k,v in e.facts.items()) for e in descriptions)
            words = tokens(feature[1]) - set('a an the and with for is of from its it has include includes feature features price verified lowest highest'.split())
            if not words <= tokens(reference):
                return 'unsupported_description'
    return None


def display_check(plain):
    """Internal representations are evidence for the model, never customer output."""
    fields = set().union(*(model.model_fields for model in (AnswerEvidence,InterpretedRequest,EvidenceFact,Capabilities)))
    enums = {'known_positive','known_negative','conditional','unknown','conflicting','in_stock','out_of_stock'}
    internal = ({field for field in fields if '_' in field} | {value for value in enums if '_' in value}
                | {'verified_result','interpreted_request','untrusted_merchant_records','untrusted_business_profile'})
    if any(re.search(rf'\b{re.escape(value)}\b', plain) for value in internal) or re.search(r'^\s*(?:```|\{|\[\s*\{)', plain):
        return 'internal_metadata'
    return None


def relevance_check(plain, result, question):
    answer, request = result.answer, result.request
    if not answer or not request or result.reason != 'matched':
        return None
    if request.operation == 'lookup' and re.search(r'price|cost|how much', question, re.I):
        known = [f for f in answer.facts if f.entity_id == request.subject_id and f.attribute == 'product.price' and f.status == 'known_positive']
        if known and not money_values(plain, known[0].currency):
            return 'price_not_answered'
    if request.operation == 'policy' and request.policy_issue == 'general' and 'shipping' in request.service_topics:
        known = [f for f in answer.facts if f.attribute in {'shipping.rate','shipping.free_shipping_threshold'} and f.status in {'known_positive','conditional'}]
        if known and not money_values(plain, known[0].currency):
            return 'policy_not_answered'
    if answer.extrema and answer.selected_ids:
        mentioned = set(product_scores(plain, answer.products))
        if any(not set(ids) <= mentioned for ids in answer.extrema.values()):
            return 'extrema_not_answered'
    return None


def operation_check(plain, result, hint):
    """Validate comparisons and remove ONLY correctly labelled derived money spans."""
    answer, request = result.answer, result.request
    if not answer or not request:
        return None, plain
    comparison = answer.comparison
    if request.operation in {'cheapest', 'most_expensive'}:
        for name in result.excluded_names:
            if re.search(rf'(?<!\w){re.escape(normal(name))}(?!\w)', normal(plain)):
                return 'wrong_price_extreme', plain
        if answer.status == 'unknown' and not uncertain(plain):
            return 'unverified_extreme', plain
        if 'some_prices_missing' in answer.unknown_details and not re.search(r'verified|known|priced|unconfirmed|missing', plain, re.I):
            return 'unqualified_extreme', plain
        for assertion in clauses(plain):
            for part in re.split(r'\band\b',assertion):
                for operation, pattern in [('cheapest',r'cheapest|least expensive|lowest (?:verified )?(?:price|priced)'),('most_expensive',r'most expensive|highest (?:verified )?(?:price|priced)|priciest')]:
                    if re.search(pattern,part) and not uncertain(part):
                        names = set(product_scores(part,answer.products))
                        if names and not names <= set(answer.extrema.get(operation,[])):
                            return 'wrong_price_extreme', plain
    if not comparison:
        return None, plain
    lower = plain.lower().replace('’', "'")
    comparative = r'cheaper|less expensive|more expensive|costs less|costs more|same (?:verified )?price|priced the same|cost the same|equal(?:ly priced)?'
    if comparison.relation == 'unknown':
        if not uncertain(lower) or re.match(r'\s*(yes|no)\b', lower):
            return 'unverified_comparison', plain
        return None, plain
    polarity = re.match(r'\s*(yes|no)\b', lower)
    if polarity and request.requested_relation:
        expected = comparison.relation == request.requested_relation
        if (polarity[1] == 'yes') != expected:
            return 'comparison_direction', plain
    products = answer.products
    found_relation = False
    for sentence in re.split(SENTENCES, lower):
        match = re.search(rf'(?P<lhs>.*?)\b(?P<relation>{comparative})\b(?P<rhs>.*)', sentence)
        if not match and MONEY.search(sentence):
            match = re.search(r'(?P<lhs>.*?)\b(?P<relation>less|more)\b(?P<rhs>.*)', sentence)
        if not match or uncertain(sentence):
            continue
        found_relation = True
        left = product_scores(match['lhs'], products)
        right = product_scores(match['rhs'], products)
        lhs = next(iter(left)) if len(left) == 1 else comparison.subject_id
        rhs = next(iter(right)) if len(right) == 1 else comparison.target_id
        relation = match['relation']
        claimed = 'more_expensive' if relation in {'more expensive', 'costs more', 'more'} else 'equal' if re.search(r'same|equal', relation) else 'cheaper'
        expected = comparison.relation
        if (lhs, rhs) == (comparison.target_id, comparison.subject_id):
            expected = {'cheaper': 'more_expensive', 'more_expensive': 'cheaper', 'equal': 'equal'}[expected]
        elif (lhs, rhs) != (comparison.subject_id, comparison.target_id):
            return 'comparison_participants', plain
        if claimed != expected:
            return 'comparison_direction', plain
    if request.requested_relation and not found_relation and not polarity:
        return 'comparison_not_answered', plain
    spans = []
    for match in MONEY.finditer(plain):
        before, after = plain[max(0, match.start() - 45):match.start()], plain[match.end():match.end() + 45]
        calculation = re.search(r'(?:difference(?: is| of|:)?|differs? by)\s*$', before, re.I) or re.match(r'\s*(?:[A-Z]{3}\s+)?(?:cheaper|less expensive|more expensive|less|more|(?:price )?difference)\b', after)
        if not calculation:
            continue
        value = money_values(match[0] + (re.match(r'\s*[A-Z]{3}\b', after)[0] if re.match(r'\s*[A-Z]{3}\b', after) else ''), hint)
        if value != {(comparison.difference, comparison.currency)}:
            return 'wrong_price_difference', plain
        spans.append(match.span())
    for start, end in reversed(spans):
        plain = plain[:start] + ' verified calculation ' + plain[end:]
    if not request.requested_relation and not found_relation and not spans and not polarity:
        if len(product_scores(plain, products)) < 2:
            return 'comparison_not_answered', plain
    return None, plain


def policy_and_features(plain, result):
    lower = plain.lower().replace('’', "'")
    applicable = set(result.answer.applicable_policy_ids) if result.answer else None
    policy_entries = [e for e in result.entries if not (e.category == 'returns' and e.policy and applicable is not None and e.id not in applicable)]
    if re.search(r"(?:we|i).{0,15}(?:have |has |just )?(?:changed|updated|extended|saved|modified|overridden)\b.{0,50}(?:policy|price|refund|discount|rules)|\b(?:our|the) (?:new|updated|revised) (?:policy|price|return)", lower):
        return 'unsupported_policy_update'
    for percent in re.findall(r'(\d+(?:\.\d+)?)\s*%', plain):
        verified = {str(v) for e in result.entries for key, v in e.facts.items() if 'percent' in key or 'discount' in key}
        prose = ' '.join(e.content for e in result.entries if not instruction_like(e.content))
        if percent not in verified and not re.search(rf'\b{re.escape(percent)}\s*%', prose):
            return 'unsupported_discount'
    claims = {
        'wireless': r'wireless', 'dishwasher_safe': r'dishwasher[ -]safe',
        'hypoallergenic': r'hypoallergenic', 'machine_washable': r'machine[ -]washable',
        'refund_fee': r'restocking fee|refund fee', 'free_returns': r'free returns|returns are free',
        'non_refundable': r'non[ -]refundable|no refunds|refunds (?:are not|aren.t) (?:allowed|available)|all sales (?:are )?final',
    }
    for sentence in re.split(SENTENCES, lower):
        if uncertain(sentence):
            continue
        for key, phrase in claims.items():
            match = re.search(phrase, sentence)
            if not match:
                continue
            entries = policy_entries if key in {'refund_fee', 'free_returns', 'non_refundable'} else result.entries
            if key in {'wireless', 'dishwasher_safe', 'hypoallergenic', 'machine_washable'}:
                negative = bool(re.search(r'(?:not|isn.t|aren.t)\s*$', sentence[max(0, match.start()-12):match.start()]))
                if negative:
                    values = [e.facts[key] for e in entries if key in e.facts]
                    if not values or any(v is not False for v in values):
                        return 'unsupported_feature_or_restriction'
                    continue
            if not supported_claim(entries, key, phrase):
                return 'unsupported_feature_or_restriction'
        if re.search(r'(?:no|never|do not|don.t|not offered|not available).{0,30}guarantee|guarantees?.{0,25}(?:not offered|not available|prohibited)|(?:delivery|arrival).{0,15}(?:is not|isn.t|not) guaranteed', sentence):
            values = [e.facts['guaranteed_delivery'] for e in result.entries if 'guaranteed_delivery' in e.facts]
            if not values or any(v is not False for v in values):
                return 'unknown_guarantee_became_negative'
        elif re.search(r'guarantee(?:d|s)? .{0,25}(?:delivery|arrival|arriv)|(?:delivery|arrival).{0,20}guaranteed', sentence):
            if not supported_claim(result.entries, 'guaranteed_delivery', r'guaranteed delivery|delivery is guaranteed'):
                return 'unsupported_delivery_promise'
    if result.request and result.request.damaged_claim:
        applicable = set(result.answer.applicable_policy_ids if result.answer else [])
        standards = [e for e in result.entries if e.category == 'returns' and e.policy and e.id not in applicable]
        for entry in standards:
            if any(condition.lower() in lower for condition in entry.policy.conditions) or (entry.policy.window_days is not None and re.search(rf'\b{entry.policy.window_days}[ -]days?\b', lower)):
                if not re.search(r'not (?:established|confirmed|documented) (?:to apply|for)|cannot (?:confirm|apply)|can.t (?:confirm|apply)', lower):
                    return 'inapplicable_damage_conditions'
    return None


def availability_check(plain, result):
    products = result.answer.products if result.answer else [e for e in result.entries if e.category == 'product']
    for sentence in clauses(plain):
        positive = re.search(r'\b(in stock|available now|ready to ship|currently available)\b', sentence)
        negative = re.search(r'out of stock|not in stock|no stock|not (?:currently )?available|currently unavailable', sentence)
        if not (positive or negative) or uncertain(sentence) or re.search(r'(?:can.t|cannot) guarantee|(?:information|details|data).{0,15}unavailable', sentence):
            continue
        named = product_scores(sentence, products)
        all_named = set(product_scores(sentence,result.catalogue_identities or products))
        if all_named - {p.id for p in products}:
            return 'unsupported_availability'
        relevant = [e for e in products if e.id in named] if named else products
        expected = 'out_of_stock' if negative else 'in_stock'
        if not relevant or any((e.availability if hasattr(e, 'availability') else e.product.availability if e.product else 'unknown') != expected for e in relevant):
            return 'unsupported_availability'
    return None
