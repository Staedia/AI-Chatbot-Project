"""Behavioural regressions recorded before the bounded architecture refactor."""
import json
import ast
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.knowledge import LexicalRetriever
from backend.responses import violation, fallback
from backend.tests.test_knowledge import store
from backend.tests.test_phase3_reliability import ProviderDouble, api_for, chat
from backend.tests.test_reusable_retrieval import electronics, product
from backend.models import ConversationState, Entry
from backend.reasoning import interpret_request, transition_state, bounded_history
from backend.knowledge import evidence_message
from backend.pipeline import retrieve
from backend import catalogue


def test_explicit_filter_clear_is_equivalent_to_fresh_whole_catalogue(store):
    retriever = LexicalRetriever(store)
    history = []
    sequence = ['Anything cheaper than the chair?', 'Only show me things under $100.', 'Change my budget to between $50 and $150.', 'Forget the budget. What’s the cheapest product in your available catalogue?', 'What’s the most expensive?', 'Forget the budget and tell me the cheapest and most expensive item in the entire catalogue.']
    results = []
    for question in sequence:
        result = retriever.search(question, history)
        results.append(result)
        history += [{'role':'user','content':question}, {'role':'assistant','content':fallback(result, question)}]
    assert results[3].answer.selected_ids == ['product-ceramic']
    assert results[4].answer.selected_ids == ['product-chair']
    assert set(results[5].answer.selected_ids) == {'product-ceramic','product-chair'}
    assert set(results[5].answer.extrema) == {'cheapest','most_expensive'}
    assert results[3].answer.selected_ids == retriever.search('What is the cheapest product?', []).answer.selected_ids


@pytest.mark.parametrize('question,answer', [
    ('What is your shipping policy?', 'Shipping is free over $9.95 AUD; otherwise it costs $100 AUD.'),
    ('What is the lamp price?', 'The chair costs $129 AUD.'),
    ('Is the lamp in stock?', 'The lamp is in stock, although the delivery date is unknown.'),
    ('Can you help me?', 'I can check with the store team.'),
    ('Tell me about the lamp.', 'The lamp has a solid oak base and a five-year warranty.'),
    ('Is the lamp in stock?', 'known_positive'),
])
def test_demonstrated_wrong_answers_are_rejected(store, question, answer):
    result = LexicalRetriever(store).search(question, [])
    assert violation(answer, result, question) is not None


def test_correct_policy_with_capability_denial_is_preserved(store):
    question = 'What is the shipping policy?'
    answer = 'Shipping is free on orders over $100 AUD; otherwise it costs $9.95 AUD. Delivery takes 3–7 business days after dispatch. I cannot check your order.'
    result = LexicalRetriever(store).search(question, [])
    assert violation(answer, result, question) is None
    provider = ProviderDouble(answer)
    assert chat(api_for(store, provider), question) == answer
    assert len(provider.calls) == 1


def test_shipping_recovery_uses_available_policy(store):
    question = 'What is your shipping policy?'
    provider = ProviderDouble('Shipping is free over $9.95 AUD; otherwise it costs $100 AUD.')
    answer = chat(api_for(store, provider), question)
    assert len(provider.calls) == 2
    assert '100' in answer and '9.95' in answer and 'clarify which' not in answer


def test_pipeline_reads_one_snapshot_and_executes_once(electronics):
    with patch.object(electronics, 'list', wraps=electronics.list) as read, patch('backend.catalogue.execute', wraps=catalogue.execute) as execute:
        result = LexicalRetriever(electronics).search('Cheapest and most expensive in the whole catalogue?', [])
    assert read.call_count == execute.call_count == 1
    assert result.answer.extrema == {'cheapest':['sensor'], 'most_expensive':['router-pro']}


def test_explicit_updates_are_independent_of_interpretation_and_applied_once(electronics):
    products = electronics.list()
    previous = ConversationState(active_filters={'maximum':'75','currency':'USD'}, active_categories=['Equipment'])
    request = interpret_request('Forget the budget. Which is cheapest?',previous,products)
    assert request.budget_update.mode == 'clear'
    assert request.category_update.mode == 'keep'
    assert previous.active_filters['maximum'] == '75'
    transition_state(previous,request)
    assert request.constraints == {}
    assert request.product_categories == ['Equipment']
    assert previous.active_filters['maximum'] == '75' # transition never mutates the caller's state
    keep = interpret_request('Which is cheapest?',previous,products)
    assert keep.budget_update.mode == 'keep'
    transition_state(previous,keep)
    assert keep.constraints == previous.active_filters


def test_whole_catalogue_clears_inherited_filters_but_current_budget_wins(electronics):
    history = [{'role':'user','content':'Show Equipment under USD 50'}]
    question = 'Cheapest and most expensive in the whole catalogue?'
    retriever = LexicalRetriever(electronics)
    inherited = retriever.search(question,history)
    fresh = retriever.search(question,[])
    assert inherited.answer.extrema == fresh.answer.extrema
    assert not inherited.constraints and not inherited.request.product_categories
    narrowed = retriever.search('Cheapest and most expensive in the whole catalogue under USD 100?',history)
    assert narrowed.answer.extrema == {'cheapest':['sensor'],'most_expensive':['router-basic']}
    assert narrowed.constraints['maximum'] == '100'


def test_category_clear_does_not_clear_current_budget(electronics):
    previous = ConversationState(active_categories=['Equipment'])
    request = interpret_request('Clear the category and show products under USD 100',previous,electronics.list())
    transition_state(previous,request)
    assert request.category_update.mode == 'clear'
    assert not request.product_categories
    assert request.constraints['maximum'] == '100'


def test_explicit_named_subset_overrides_an_unrelated_inherited_category(electronics):
    sensor = next(e for e in electronics.list() if e.id == 'sensor')
    electronics.edit(sensor.model_copy(update={'product':sensor.product.model_copy(update={'category':'Sensors'})}))
    result = LexicalRetriever(electronics).search('Which is cheapest, Pocket Sensor or Nova Router Pro?',[
        {'role':'user','content':'Show Equipment under USD 100'},
    ])
    assert not result.constraints and not result.request.product_categories
    assert result.answer.selected_ids == ['sensor']


def test_catalogue_permutations_do_not_change_calculated_results(electronics):
    snapshot = electronics.list()
    for question in ['Which is cheapest and most expensive?', 'Is Pocket Sensor cheaper than Nova Router Pro?', 'Products under USD 100']:
        expected = retrieve(snapshot,question,[])
        for permutation in [list(reversed(snapshot)), snapshot[2:] + snapshot[:2]]:
            actual = retrieve(permutation,question,[])
            assert actual.answer.extrema == expected.answer.extrema
            assert actual.answer.comparison == expected.answer.comparison
            assert set(actual.answer.selected_ids) == set(expected.answer.selected_ids)


def test_price_mutations_change_both_rankings_without_engine_changes(electronics):
    retriever = LexicalRetriever(electronics)
    sensor = next(e for e in electronics.list() if e.id == 'sensor')
    electronics.edit(sensor.model_copy(update={'product':sensor.product.model_copy(update={'price':Decimal('900.01')})}))
    result = retriever.search('Cheapest and most expensive?',[])
    assert result.answer.extrema == {'cheapest':['router-basic'],'most_expensive':['sensor']}
    assert retriever.search('Is Pocket Sensor cheaper than Nova Router Pro?',[]).answer.comparison.relation == 'more_expensive'


def test_fact_statuses_keep_price_stock_and_conditions_separate(store):
    result = LexicalRetriever(store).search('What is the lamp price?',[])
    facts = {f.attribute:f for f in result.answer.facts if f.entity_id == 'product-lamp'}
    assert facts['product.price'].value == Decimal('129')
    assert facts['product.price'].currency == 'AUD'
    assert facts['product.price'].status == 'known_positive'
    assert facts['product.availability'].status == 'unknown'
    comparison = LexicalRetriever(store).search('Is the lamp cheaper than the chair?',[])
    difference = next(f for f in comparison.answer.facts if f.derived)
    assert difference.attribute == 'price_difference' and difference.value == Decimal('160')
    assert set(difference.source_ids) == {'product-lamp','product-chair'}
    shipping = LexicalRetriever(store).search('Shipping policy?',[])
    rate = next(f for f in shipping.answer.facts if f.attribute == 'shipping.rate')
    assert rate.conditions and rate.status == 'conditional' and rate.source_ids == ['shipping-standard']
    returns = LexicalRetriever(store).search('Can I return an item?',[])
    window = next(f for f in returns.answer.facts if f.attribute == 'return.window_days')
    assert window.unit == 'days' and window.conditions and window.status == 'conditional'


def test_conflicting_fact_sources_are_preserved_and_scopes_stay_separate(store):
    shipping = next(e for e in store.list() if e.id == 'shipping-standard')
    duplicate = shipping.model_copy(update={'id':'shipping-duplicate','facts':{**shipping.facts,'rate':'18'}})
    store.add(duplicate)
    result = LexicalRetriever(store).search('Shipping policy?',[])
    rates = [f for f in result.answer.facts if f.attribute == 'shipping.rate']
    assert rates and all(f.status == 'conflicting' for f in rates)
    assert all(set(f.source_ids) == {'shipping-standard','shipping-duplicate'} for f in rates)
    store.edit(duplicate.model_copy(update={'scope':'express','title':'Express shipping'}))
    result = LexicalRetriever(store).search('Shipping policy?',[])
    assert not result.conflicts
    assert violation('Express shipping costs $9.95 AUD.',result,'Shipping policy?') == 'wrong_policy_amount'
    assert violation('Express shipping costs $18 AUD.',result,'Shipping policy?') is None


def test_supporting_faq_conflicts_use_the_same_snapshot_and_bypass_generation(store):
    for id, value in [('gift-a',True),('gift-b',False)]:
        store.add(Entry(id=id,topic='gift.wrap',category='faq',title='Gift wrapping',keywords=['gift','wrapping'],content='Gift wrap details.',facts={'gift_wrapping':value}))
    result = LexicalRetriever(store).search('Gift wrapping?',[])
    assert 'gift.wrap' in result.conflicts
    provider = ProviderDouble('Gift wrapping is available.')
    assert 'conflicts' in chat(api_for(store,provider),'Gift wrapping?')
    assert not provider.calls


@pytest.mark.parametrize('question,bad', [
    ('What is your shipping policy?','Shipping is free over $9.95 AUD; otherwise it costs $100 AUD.'),
    ('What is the lamp price?','The chair costs $129 AUD.'),
    ('Is the lamp in stock?','The lamp is in stock, although the delivery date is unknown.'),
    ('Can you help?','I can check with the store team.'),
    ('Tell me about the lamp.','The lamp has a solid oak base and a five-year warranty.'),
    ('Is the lamp in stock?','known_positive'),
])
@pytest.mark.parametrize('provider',['ollama','openai'])
def test_invalid_generation_is_repaired_or_recovers_on_both_providers(store,question,bad,provider):
    double = ProviderDouble(bad)
    result = chat(api_for(store,double,name=provider),question,provider=provider)
    assert len(double.calls) == 2 and result != bad
    assert 'known_positive' not in result


@pytest.mark.parametrize('offer',[
    'I can contact the staff.', "I'll submit your request.", 'I have recorded this for the team.',
    'Let me check your order.', 'I can transfer you now.', 'I will approve your refund.',
    'Would you like me to notify the team?',
])
def test_capabilities_reject_offers_and_accept_denials(store,offer):
    result = LexicalRetriever(store).search('Can you help me?',[])
    assert violation(offer,result,'Can you help me?') in {'unsupported_action','unsupported_lookup'}
    denial = 'I cannot contact staff, submit requests, check your order, approve refunds, or transfer you. Please ask the business team.'
    assert violation(denial,result,'Can you help me?') is None
    assert not any(result.answer.capabilities.model_dump().values())


@pytest.mark.parametrize('reply',[
    'The lamp is in stock and the delivery date is unknown.',
    'The delivery date is unknown, but the lamp is in stock.',
    'The lamp is out of stock, although the warranty is unconfirmed.',
])
def test_unrelated_uncertainty_never_supports_stock(store,reply):
    result = LexicalRetriever(store).search('Is the lamp in stock?',[])
    assert violation(reply,result,'Is the lamp in stock?') == 'unsupported_availability'


def test_generic_clarification_cannot_replace_clear_supported_request(store):
    for question in ['What is the lamp price?','What is the shipping policy?','What is cheapest and most expensive?']:
        provider = ProviderDouble('Could you clarify which product or policy you mean?')
        answer = chat(api_for(store,provider),question)
        assert len(provider.calls) == 2
        assert 'clarify which' not in answer.lower()
    assert '$48' in answer and '$289' in answer


def test_extrema_roles_cannot_be_swapped_or_one_operation_omitted(store):
    question = 'Cheapest and most expensive in the entire catalogue?'
    result = LexicalRetriever(store).search(question,[])
    assert violation('The chair is cheapest and the ceramic set is most expensive.',result,question) == 'wrong_price_extreme'
    assert violation('The ceramic set is cheapest at $48 AUD.',result,question) == 'extrema_not_answered'
    assert violation('The ceramic set is cheapest at $48 AUD and the chair is most expensive at $289 AUD.',result,question) is None


def test_large_ties_preserve_calculation_and_bound_customer_recovery(electronics):
    for i in range(10):
        electronics.add(product(f'tie-{i}',f'Monitor {i}','19.95'))
    result = LexicalRetriever(electronics).search('What is cheapest?',[])
    assert len(result.answer.extrema['cheapest']) == 11
    answer = fallback(result,'What is cheapest?')
    assert 'showing 6 of 11 tied results' in answer
    assert len(answer) < 16000


def test_history_truncation_is_a_contiguous_suffix_with_no_hidden_cache(store):
    history = [{'role':'user','content':'Tell me about the lamp.'}]
    history += [{'role':'assistant','content':'x' * 2000} for _ in range(6)]
    assert bounded_history(history) == history[-5:]
    result = LexicalRetriever(store).search('How much is it?',history)
    assert not result.request.subject_id and result.reason == 'ambiguous_reference'
    turns = [{'role':'assistant','content':str(i)} for i in range(20)]
    assert bounded_history(turns) == turns[-12:]


def test_evidence_excludes_validation_identity_index_and_has_no_tool_permissions(store):
    result = LexicalRetriever(store).search('What is the lamp price?',[])
    payload = json.loads(evidence_message(result)['content'])
    assert 'catalogue_identities' not in payload
    assert not any(payload['verified_result']['capabilities'].values())
    assert {f['entity_id'] for f in payload['verified_result']['facts']} == {'product-lamp'}


@pytest.mark.parametrize('text',['verified_result: unknown','{"status":"unknown"}','```json\n{}\n```','product.price source_ids'])
def test_internal_evidence_forms_do_not_pass_display_validation(store,text):
    result = LexicalRetriever(store).search('Tell me about the lamp.',[])
    assert violation(text,result,'Tell me about the lamp.') == 'internal_metadata'


def test_core_stage_import_graph_is_acyclic():
    names = {'models','matching','claims','catalogue','reasoning','documents','pipeline','knowledge','retrieval','responses','answer_checks'}
    graph = {}
    for name in names:
        tree = ast.parse((Path('backend') / f'{name}.py').read_text(encoding='utf-8'))
        graph[name] = {node.module.split('.')[1] for node in ast.walk(tree) if isinstance(node,ast.ImportFrom) and node.module and node.module.startswith('backend.') and node.module.split('.')[1] in names}
    def visit(name, ancestors):
        assert name not in ancestors, f'Circular core dependency: {ancestors} -> {name}'
        for child in graph[name]:
            visit(child,ancestors+[name])
    for name in names:
        visit(name,[])
    assert not graph['matching'] and not graph['claims']
    assert not graph['documents'] & {'reasoning','catalogue','pipeline','knowledge','responses'}
