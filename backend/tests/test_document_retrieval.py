"""Evidence tests with independent expectations; never call a provider."""
from decimal import Decimal
from unittest.mock import patch

from backend.catalogue import execute_catalogue
from backend.documents import document_scores, select_documents
from backend.evaluations.document_retrieval.__main__ import FIXTURES, evaluate
from backend.evaluations.document_retrieval.baseline_documents import select_documents as baseline
from backend.knowledge import KnowledgeStore
from backend.models import Entry, InterpretedRequest, CatalogueResult
from backend.pipeline import retrieve, evidence_message
from backend.reasoning import interpret
import pytest


@pytest.mark.parametrize('fixture,question,expected', [
    ('forma', 'How long are orders packed for?', 'shipping-standard'),
    ('electronics', 'How long is transit after dispatch?', 'ship'),
    ('courses', 'How many days are recordings accessible?', 'access'),
])
def test_document_search_does_not_need_catalogue_interpretation(fixture, question, expected):
    entries = KnowledgeStore(FIXTURES[fixture]).list()
    scores = document_scores(entries, question)
    assert expected in scores
    assert not set(scores) & {e.id for e in entries if e.category == 'product'}
    # Even an empty catalogue result / unrelated request cannot gate matching text.
    selected, _ = select_documents(entries, question, InterpretedRequest(), CatalogueResult())
    assert expected in {e.id for e in selected}


@pytest.mark.parametrize('fixture,question,product,price,currency,document', [
    ('forma', 'Studio Floor Lamp price, and can I use coupon codes?', 'product-lamp', '129', 'AUD', 'faq-payments'),
    ('electronics', 'Pocket Sensor price and packing time?', 'sensor', '19.95', 'USD', 'ship'),
    ('courses', 'Research Seminar price, and how long are recordings accessible?', 'seminar', '210', 'EUR', 'access'),
])
def test_mixed_evidence_retains_verified_price(fixture, question, product, price, currency, document):
    entries = KnowledgeStore(FIXTURES[fixture]).list()
    result = retrieve(entries, question, [])
    assert {product, document} <= {e.id for e in result.entries}
    fact = next(f for f in result.answer.facts if f.entity_id == product and f.attribute == 'product.price')
    assert Decimal(str(fact.value)) == Decimal(price)
    assert fact.currency == currency
    assert fact.source_ids == [product]
    with patch('backend.pipeline.select_documents', baseline):
        previous = retrieve(entries, question, [])
    assert previous.request == result.request
    assert previous.answer.comparison == result.answer.comparison
    assert previous.answer.products == result.answer.products


def test_body_matching_is_generic_bounded_and_does_not_inflate_repetition():
    doc = Entry(id='instructions', topic='help', category='faq', title='Help', keywords=['help'],
                content='Calibration requires a level surface. Calibration calibration calibration.')
    assert document_scores([doc], 'Calibration on a level surface?') == {'instructions': 1.5}
    assert document_scores([doc], 'calibration') == {}  # conservative body-only admission
    assert document_scores([doc], 'help') == {'instructions': 1.0}


def test_unmatched_product_is_not_admitted_from_body():
    entries = KnowledgeStore(FIXTURES['forma']).list()
    result = retrieve(entries, 'Do you sell a refrigerator?', [])
    assert not result.answer.products
    assert not any(e.category == 'product' for e in result.entries)


def test_limits_and_required_products_survive_many_document_matches():
    entries = KnowledgeStore(FIXTURES['electronics']).list()
    entries += [Entry(id=f'help-{i}', topic=f'help.{i}', category='faq', title='Help', keywords=['help'],
                      content='Calibration requires a level surface.') for i in range(12)]
    question = 'Compare Pocket Sensor versus Nova Router Pro prices; calibration level surface?'
    products = [e for e in entries if e.category == 'product']
    request = interpret(question, [], products)
    execution = execute_catalogue(request, entries)
    selected, truncated = select_documents(entries, question, request, execution)
    assert set(execution.required_ids) <= {e.id for e in selected}
    assert len(selected) <= 6
    assert sum(len(e.model_dump_json()) for e in selected) <= 18000
    assert truncated
    assert execute_catalogue(request, entries) == execution


def test_new_document_conflicts_use_existing_conflict_boundary():
    entries = [Entry(id='one', topic='help', category='faq', title='Help', keywords=['help'],
                     content='Recordings remain accessible.', facts={'duration': '10'}),
               Entry(id='two', topic='help', category='faq', title='Help', keywords=['help'],
                     content='Recordings remain accessible.', facts={'duration': '20'})]
    result = retrieve(entries, 'Are recordings accessible?', [])
    assert {e.id for e in result.entries} == {'one', 'two'}
    assert result.conflicts
    assert result.answer.status == 'conflicting'


def test_evaluator_uses_independent_ids_and_true_serialized_context_size():
    case = {'id':'independent', 'fixture':'courses', 'split':'development',
            'question':'How many days do recordings remain accessible?',
            'expected':['access'], 'allowed':['access']}
    rows = evaluate([case])
    assert rows[0]['arm'] == 'baseline' and rows[1]['arm'] == 'candidate'
    result = retrieve(KnowledgeStore(FIXTURES['courses']).list(), case['question'], [])
    assert rows[1]['context_characters'] == len(evidence_message(result)['content'])
    assert rows[1]['document_hits'] == 1


def test_frozen_selector_is_byte_identical_to_recorded_baseline():
    import hashlib
    import json
    from pathlib import Path
    from backend.evaluations.document_retrieval.__main__ import ROOT
    # Pin the archived selector itself, independently of the evolving app module.
    assert hashlib.sha256((ROOT / 'baseline_documents.py').read_bytes()).hexdigest() == '28f97019a0568f162ded131885122c37cca08f653717aabbc2829a5b35474c4f'
