"""Small source-aware shipping contract. No merchant-specific values or corrections."""
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from backend.models import Entry
from backend.matching import money_values


@dataclass
class Shipping:
    source_id: str
    currency: str | None = None
    rate: Decimal | None = None
    threshold: Decimal | None = None
    operator: str | None = None
    packing_days: str | None = None
    dispatch_days: str | None = None
    transit_days: str | None = None
    guaranteed_delivery: bool | None = None
    fee: Decimal | None = None
    issues: list[str] = field(default_factory=list)

    def data(self):
        return {k: str(v) if isinstance(v, Decimal) else v for k,v in asdict(self).items()}


OPERATORS = {'over':'gt','above':'gt','more than':'gt','at least':'gte','or more':'gte','and over':'gte'}


def shipping_policy(entry: Entry, total=None, currency=None) -> Shipping:
    facts = entry.facts
    result = Shipping(source_id=entry.id, currency=facts.get('currency'))
    for key, attr in [('rate','rate'),('free_shipping_threshold','threshold')]:
        try:
            value = Decimal(str(facts[key]))
            if not value.is_finite() or value < 0:
                raise ValueError()
            setattr(result,attr,value)
        except (KeyError,InvalidOperation,ValueError):
            result.issues.append(f'{key} is missing or invalid')
    explicit = facts.get('free_shipping_operator')
    if explicit in {'gt','gte'}:
        result.operator = explicit
    # Parse only a documented threshold clause attached to the structured amount.
    normalized = entry.content.lower().replace('–','-').replace('—','-')
    clauses = re.split(r';|(?<!\d)[.!?]|[.!?](?!\d)',normalized)
    prose_ops = set()
    for clause in clauses:
        amounts = money_values(clause,result.currency)
        if 'free' in clause and amounts and result.threshold is not None and (result.threshold,result.currency) not in amounts:
            result.issues.append('Free-shipping threshold disagrees between fields and prose')
            result.threshold = None
        if re.search(r'costs?|rate|fee',clause) and amounts and result.rate is not None and (result.rate,result.currency) not in amounts:
            result.issues.append('Shipping rate disagrees between fields and prose')
            result.rate = None
        if 'free' in clause and result.threshold is not None:
            if (result.threshold,result.currency) in amounts:
                prose_ops |= {OPERATORS[match[0]] for match in re.finditer(r'\b(?:at least|and over|or more|more than|over|above)\b',clause)}
    if len(prose_ops) == 1:
        operator = next(iter(prose_ops))
        if result.operator and result.operator != operator:
            result.issues.append('Threshold operator disagrees between fields and prose')
            result.operator = None
        else:
            result.operator = operator
    if len(prose_ops) > 1:
        result.issues.append('Conflicting threshold operators in prose')
        result.operator = None
    for clause in clauses:
        match = re.search(r'(\d+\s*-\s*\d+|\d+)\s*business days?',clause)
        if not match:
            continue
        days = re.sub(r'\s','',match[1])
        if re.search(r'\bpack(?:ed|ing)?\b',clause):
            result.packing_days = days
        elif re.search(r'after dispatch|transit|usually.{0,30}deliver|deliver.{0,30}usually',clause):
            result.transit_days = days
        elif re.search(r'\bdispatch(?:ed|ing)?\b',clause):
            result.dispatch_days = days
    for attr in ['packing_days','dispatch_days']:
        value = facts.get(attr)
        if value is not None:
            value = str(value).replace('–','-').replace(' ','')
            prose = getattr(result,attr)
            if attr == 'dispatch_days' and not prose and value == result.packing_days:
                result.issues.append('dispatch_days describes packing in prose; dispatch timing is unconfirmed')
            elif prose and value != prose:
                result.issues.append(f'{attr} disagrees between fields and prose')
                setattr(result,attr,None)
            elif not prose:
                setattr(result,attr,value)
    transit = facts.get('transit_days',facts.get('delivery_days'))
    if transit is not None:
        if result.transit_days and str(transit) != result.transit_days:
            result.issues.append('Transit timing disagrees between fields and prose')
            result.transit_days = None
        elif not result.transit_days:
            result.transit_days = str(transit)
    guarantee = facts.get('guaranteed_delivery')
    result.guaranteed_delivery = guarantee if isinstance(guarantee,bool) else None
    if total is not None and currency == result.currency and result.rate is not None and result.threshold is not None and result.operator:
        eligible = total > result.threshold if result.operator == 'gt' else total >= result.threshold
        result.fee = Decimal('0') if eligible else result.rate
    return result


def render_shipping(policy: Shipping, total=None):
    sentences = []
    code = policy.currency or '(currency unconfirmed)'
    if policy.fee is not None:
        sentences.append(f'For an order of {total} {code}, standard shipping costs {policy.fee} {code}.')
    elif total is not None:
        sentences.append('I cannot confirm shipping eligibility from the documented conditions and currency.')
    if policy.rate is not None:
        sentences.append(f'The standard shipping rate is {policy.rate} {code}.')
    if policy.threshold is not None and policy.operator:
        operator = 'over' if policy.operator == 'gt' else 'at least'
        sentences.append(f'Shipping is free on orders {operator} {policy.threshold} {code}.')
    for value,label in [(policy.packing_days,'Packing'),(policy.dispatch_days,'Dispatch'),(policy.transit_days,'Usual transit after dispatch')]:
        if value:
            sentences.append(f'{label}: {value} business days.')
    if policy.guaranteed_delivery is None:
        sentences.append('A delivery guarantee is not documented.')
    elif policy.guaranteed_delivery is False:
        sentences.append('Delivery is explicitly not guaranteed.')
    if policy.issues:
        sentences.append('The records disagree about timing or conditions; packing is not a dispatch guarantee. Please ask the business team to confirm the inconsistent details.')
    return ' '.join(sentences) or 'I do not have documented shipping information for that request.'
