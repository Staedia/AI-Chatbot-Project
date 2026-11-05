"""Structured catalogue operations, independent of document ranking."""
import re
from decimal import Decimal
from backend.models import AnswerEvidence, VerifiedProduct, PriceComparison, EvidenceFact, CatalogueResult, Entry, InterpretedRequest
from backend.matching import NUMBER, SYMBOLS, DOLLAR_CODES, money_values, normal

def parse_budget(question, products, focus_ids):
    """Parse supported comparisons with Decimal; never infer a price from prose."""
    lower = question.lower()
    if not re.search(r'\b(under|below|less than|at most|up to|over|above|more than|at least|between|budget|no more than)\b', lower):
        return {}
    catalogue_currencies = {e.product.currency for e in products if e.product}
    codes = '|'.join(sorted(catalogue_currencies | set(SYMBOLS.values()) | DOLLAR_CODES))
    code = rf'(?:{codes}|(?-i:[A-Z]{{3}}))'
    atom = rf'(?:US\$|\$|€|£|{code})?\s*{NUMBER}(?:\s*{code})?'
    between = re.search(rf'\bbetween\s+({atom})\s+and\s+({atom})', question, re.I)
    comparisons = list(re.finditer(rf'\b(no more than|less than|more than|at most|up to|at least|under|below|over|above|budget(?: of| is)?)\s+({atom})', question, re.I))
    comparison = comparisons[0] if comparisons else None
    if not between and not comparison:
        # A word such as "over" without an amount is not necessarily a budget request.
        return {'error': 'invalid_budget'} if re.search(r'[$€£]|\d', question) else {}
    last_match = between or comparison
    if re.match(r'\s*(?:business )?(?:days?|weeks?|months?|years?|hours?)\b', question[last_match.end():], re.I) and not re.search(r'[$€£]|\b[A-Z]{3}\b', last_match[0]):
        return {}
    if not between and len(comparisons) > 1:
        if re.search(r'\bor\b', question[comparisons[0].end():comparisons[-1].start()], re.I):
            return {'error': 'invalid_budget'}
        combined = {}
        for match in comparisons:
            part = parse_budget(match[0], products, focus_ids)
            if part.get('error'):
                return part
            if combined and part['currency'] != combined['currency']:
                return {'error': 'ambiguous_currency'}
            combined['currency'] = part['currency']
            for key in ('minimum', 'maximum'):
                if key in part:
                    old, new = combined.get(key), part[key]
                    tighter = old is None or (Decimal(new) > Decimal(old) if key == 'minimum' else Decimal(new) < Decimal(old))
                    if tighter:
                        combined[key], combined[key + '_inclusive'] = new, part[key + '_inclusive']
                    elif Decimal(new) == Decimal(old):
                        combined[key + '_inclusive'] &= part[key + '_inclusive']
        if 'minimum' in combined and 'maximum' in combined:
            if Decimal(combined['minimum']) > Decimal(combined['maximum']) or (combined['minimum'] == combined['maximum'] and not (combined.get('minimum_inclusive') and combined.get('maximum_inclusive'))):
                return {'error': 'invalid_budget'}
        return combined
    values = list(between.groups()) if between else [comparison[2]]
    values = [re.sub(rf'\b({codes})\b', lambda match: match[0].upper(), value, flags=re.I) for value in values]
    prices = [str(Decimal(re.search(NUMBER, value)[0].replace(',', ''))) for value in values]
    if between and Decimal(prices[0]) > Decimal(prices[1]):
        return {'error': 'invalid_budget'}
    currencies = {code for value in values for _, code in money_values(value) if code}
    if len(currencies) > 1:
        return {'error': 'ambiguous_currency'}
    currency = next(iter(currencies), None)
    if not currency and len(catalogue_currencies) == 1:
        currency = next(iter(catalogue_currencies))
    if not currency:
        return {'error': 'ambiguous_currency'}
    if any('$' in value and currency not in DOLLAR_CODES for value in values):
        return {'error': 'ambiguous_currency'}
    if between:
        if Decimal(prices[0]) > Decimal(prices[1]):
            return {'error': 'invalid_budget'}
        return {'minimum': prices[0], 'maximum': prices[1], 'currency': currency,
                'minimum_inclusive': True, 'maximum_inclusive': True}
    operator = comparison[1].lower()
    minimum = operator in {'over', 'above', 'more than', 'at least'}
    return {'minimum' if minimum else 'maximum': prices[0], 'currency': currency,
            'minimum_inclusive': operator == 'at least',
            'maximum_inclusive': operator in {'at most', 'up to', 'no more than'} or operator.startswith('budget')}


def within_budget(product, constraint):
    if not product or product.price is None or product.currency != constraint.get('currency'):
        return False
    for key, inclusive, lower in [('minimum', 'minimum_inclusive', True), ('maximum', 'maximum_inclusive', False)]:
        if key not in constraint:
            continue
        bound = Decimal(constraint[key])
        if lower and (product.price < bound or (product.price == bound and not constraint.get(inclusive, False))):
            return False
        if not lower and (product.price > bound or (product.price == bound and not constraint.get(inclusive, False))):
            return False
    return True


def record_facts(entry):
    facts = dict(entry.facts)
    if entry.product:
        if entry.product.price is not None:
            facts['product.price'] = (entry.product.currency, str(entry.product.price.normalize()))
        if entry.product.availability != 'unknown':
            facts['product.availability'] = entry.product.availability
    if entry.policy:
        if entry.policy.window_days is not None:
            facts['policy.window_days'] = entry.policy.window_days
        if entry.policy.conditions:
            for condition in entry.policy.conditions:
                facts['policy.condition:' + normal(condition)] = True
    return facts


def conflicts_for(entries, selected):
    conflicts = []
    for topic, scope in {(e.topic, e.scope) for e in selected}:
        seen = {}
        for entry in entries:
            if (entry.topic, entry.scope) != (topic, scope):
                continue
            for key, value in record_facts(entry).items():
                if key in seen and (type(seen[key]) is not type(value) or seen[key] != value):
                    conflicts.append(topic + (f'/{scope}' if scope else ''))
                seen[key] = value
    return sorted(set(conflicts))



def execute(request, selected, all_products, conflicts):
    result = AnswerEvidence(source_ids=[e.id for e in selected])
    product_evidence = list(selected)
    if request.operation in {'comparison', 'availability'}:
        required = {id for id in (request.subject_id, request.target_id if request.operation == 'comparison' else None) if id}
        for entry in all_products:
            if entry.id in required and not any(e.id == entry.id for e in product_evidence):
                product_evidence.append(entry)
                result.source_ids.append(entry.id)
    product_evidence.sort(key=lambda e: (e.id != request.subject_id, e.id != request.target_id, e.id))
    result.products = [VerifiedProduct(id=e.id, title=e.title, price=e.product.price if e.product else None,
                       currency=e.product.currency if e.product else None,
                       availability=e.product.availability if e.product else 'unknown', aliases=e.product.aliases if e.product else []) for e in product_evidence if e.category == 'product']
    result.selected_ids = [e.id for e in result.products]
    if conflicts:
        result.status = 'conflicting'
        return result
    if request.operation == 'comparison' and request.subject_id and request.target_id:
        by_id = {e.id: e for e in all_products}
        lhs, rhs = by_id[request.subject_id], by_id[request.target_id]
        comparison = PriceComparison(subject_id=lhs.id, target_id=rhs.id)
        if not lhs.product or not rhs.product or lhs.product.price is None or rhs.product.price is None:
            comparison.unknown_reason = 'missing_price'
        elif lhs.product.currency != rhs.product.currency:
            comparison.unknown_reason = 'different_currencies'
        else:
            delta = lhs.product.price - rhs.product.price
            comparison.relation = 'cheaper' if delta < 0 else 'more_expensive' if delta > 0 else 'equal'
            comparison.difference, comparison.currency = abs(delta), lhs.product.currency
            result.status = 'known_positive' if not request.requested_relation or request.requested_relation == comparison.relation else 'known_negative'
        result.comparison = comparison
        if comparison.unknown_reason:
            result.unknown_details.append(comparison.unknown_reason)
    elif request.operation == 'availability' and request.subject_id:
        product = next((e for e in result.products if e.id == request.subject_id), None)
        if product:
            result.status = {'in_stock': 'known_positive', 'out_of_stock': 'known_negative', 'unknown': 'unknown'}[product.availability]
    elif result.products:
        result.status = 'known_positive'
    for entry in selected:
        if entry.category == 'returns' and entry.policy:
            applies = entry.policy.applies_to in ({'damaged', 'all'} if request.damaged_claim else {'standard', 'all'})
            if applies:
                result.applicable_policy_ids.append(entry.id)
                result.status = 'conditional' if entry.policy.conditions else 'known_positive'
            else:
                result.unknown_details.append('standard_return_conditions_not_established_for_damage')
    extrema = [op for op in (request.operations or [request.operation]) if op in {'cheapest','most_expensive'}]
    if extrema:
        known = [p for p in result.products if p.price is not None]
        currencies = {p.currency for p in known}
        result.selected_ids = []
        for operation in extrema:
            winners = []
            if len(currencies) > 1:
                result.status = 'unknown'
                if 'different_currencies' not in result.unknown_details:
                    result.unknown_details.append('different_currencies')
            elif known:
                best = (min if operation == 'cheapest' else max)(p.price for p in known)
                winners = sorted(p.id for p in known if p.price == best)
                if len(known) != len(result.products):
                    result.status = 'conditional'
                    if 'some_prices_missing' not in result.unknown_details:
                        result.unknown_details.append('some_prices_missing')
            else:
                result.status = 'unknown'
                if 'missing_price' not in result.unknown_details:
                    result.unknown_details.append('missing_price')
            result.extrema[operation] = winners
            result.selected_ids.extend(id for id in winners if id not in result.selected_ids)
    if request.policy_issue == 'delivery_guarantee':
        known = [e.facts['guaranteed_delivery'] for e in selected if e.category == 'shipping' and 'guaranteed_delivery' in e.facts]
        if not known:
            result.status = 'unknown'
            result.unknown_details.append('delivery_guarantee_not_documented')
        else:
            result.status = 'known_positive' if all(v is True for v in known) else 'known_negative' if all(v is False for v in known) else 'conditional'
    return result


def collect_facts(entries, request, comparison=None):
    """Attach identities/attributes/units/status/source to facts; never use customer claims."""
    facts = []
    for entry in entries:
        def add(attribute, value, status='known_positive', currency=None, unit=None, conditions=None):
            facts.append(EvidenceFact(entity_id=entry.id, attribute=attribute, value=value,
                status=status, currency=currency, unit=unit, scope=entry.scope or (entry.policy.applies_to if entry.policy else ''),
                conditions=conditions or [], source_ids=[entry.id]))
        if entry.category == 'product':
            metadata = entry.product
            add('product.price', metadata.price if metadata else None,
                status='known_positive' if metadata and metadata.price is not None else 'unknown',
                currency=metadata.currency if metadata else None)
            availability = metadata.availability if metadata else 'unknown'
            add('product.availability', availability,
                status={'unknown':'unknown','in_stock':'known_positive','out_of_stock':'known_negative'}[availability])
        for key, value in entry.facts.items():
            currency = entry.facts.get('currency') if key in {'rate','free_shipping_threshold','refund_fee','price'} else None
            attribute = f'{entry.category}.{key}'
            conditions = []
            if entry.category == 'shipping' and key == 'rate' and 'free_shipping_threshold' in entry.facts:
                conditions = ['When the documented free-shipping threshold condition is not met; see shipping.free_shipping_threshold.']
            add(attribute, value, status='conditional' if conditions else 'known_negative' if value is False else 'known_positive',
                currency=currency, unit='business_days' if key in {'delivery_days','transit_days','packing_days','dispatch_days'} else None, conditions=conditions)
        if entry.policy:
            applies = entry.policy.applies_to in ({'damaged','all'} if request.damaged_claim else {'standard','all'})
            if applies:
                add('return.window_days', entry.policy.window_days, status='conditional' if entry.policy.window_days is not None else 'unknown', unit='days', conditions=entry.policy.conditions)
                add('return.conditions', None, status='conditional', conditions=entry.policy.conditions)
            add('policy.applies_to', entry.policy.applies_to)
        if request.policy_issue == 'delivery_guarantee' and entry.category == 'shipping' and 'guaranteed_delivery' not in entry.facts:
            add('shipping.guaranteed_delivery', None, status='unknown')
    # Overlapping contradictory facts carry their own status and source references.
    by_id = {e.id:e for e in entries}
    groups = {}
    for fact in facts:
        entry = by_id[fact.entity_id]
        groups.setdefault((entry.topic,entry.scope,fact.attribute),[]).append(fact)
    for group in groups.values():
        known = [f for f in group if f.status != 'unknown' and f.value is not None]
        if len({(type(f.value),str(f.value),f.currency) for f in known}) > 1:
            for fact in group:
                fact.status = 'conflicting'
                fact.source_ids = sorted({id for other in group for id in other.source_ids})
    if comparison:
        facts.append(EvidenceFact(entity_id='comparison', attribute='price_difference',
            value=comparison.difference, currency=comparison.currency, derived=True,
            status='unknown' if comparison.relation == 'unknown' else 'known_positive',
            source_ids=[comparison.subject_id,comparison.target_id]))
    return facts


def execute_catalogue(request: InterpretedRequest, entries: list[Entry]) -> CatalogueResult:
    """Execute once against the complete applicable snapshot, before document limits."""
    products = [e for e in entries if e.category == 'product']
    by_id = {e.id:e for e in products}
    constraints = dict(request.constraints)
    reason = request.reason
    if constraints.get('relative'):
        reference = by_id.get(constraints.get('reference_id'))
        if not reference or not reference.product or reference.product.price is None:
            constraints = {'error':'unpriced_reference'}
        else:
            constraints = {'minimum' if constraints['relative']=='more_expensive' else 'maximum':str(reference.product.price),
                'minimum_inclusive':False,'maximum_inclusive':False,'currency':reference.product.currency,'reference_id':reference.id}
    if constraints.get('error'):
        return CatalogueResult(reason=constraints['error'],constraints=constraints)
    catalogue_operation = request.operation in {'recommendation','budget_filter','alternatives','cheapest','most_expensive'}
    if request.scope.mode == 'subset':
        scope = [e for e in products if e.id in request.scope.product_ids]
    elif catalogue_operation or request.scope.mode == 'catalogue':
        scope = list(products)
    else:
        scope = [e for e in products if e.id in {request.subject_id,request.target_id,*request.candidate_ids}]
    if request.product_categories and catalogue_operation:
        scope = [e for e in scope if e.product and e.product.category in request.product_categories]
    if any(key in constraints for key in ('minimum','maximum')):
        scope = [e for e in scope if within_budget(e.product,constraints)]
    elif constraints.get('currency'):
        scope = [e for e in scope if e.product and e.product.currency == constraints['currency']]
    extrema = any(op in {'cheapest','most_expensive'} for op in request.operations)
    required = {id for id in (request.subject_id,request.target_id) if id} if request.operation in {'lookup','availability','comparison'} else set()
    if required:
        scope = [by_id[id] for id in sorted(required) if id in by_id]
    policies = [e for e in entries if e.category in request.service_topics]
    dependencies = [*scope,*policies]
    conflicts = conflicts_for(entries, dependencies)
    answer = execute(request,dependencies,products,conflicts)
    answer.facts = collect_facts(entries,request,answer.comparison)
    winners = answer.selected_ids if extrema and answer.selected_ids else [e.id for e in scope]
    if extrema:
        required.update(winners)
    if constraints and not scope:
        reason = 'no_budget_matches'
    return CatalogueResult(product_ids=winners,required_ids=sorted(required),constraints=constraints,
                           conflicts=conflicts,reason=reason,answer=answer)
