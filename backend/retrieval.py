"""Backward-compatible entry points; core stages do not import this facade."""
from backend.matching import MONEY, NUMBER, SYMBOLS, DOLLAR_CODES, money_values, normal, product_scores, service_topics, broad_request, aliases_of
from backend.catalogue import parse_budget, within_budget, record_facts, conflicts_for
from backend.pipeline import retrieve
from backend.reasoning import interpret


def resolve_focus(question, history, products):
    request = interpret(question, history, products)
    return ([request.subject_id] if request.subject_id else request.candidate_ids), request.state.service_topic, request.reason == 'ambiguous_reference'
