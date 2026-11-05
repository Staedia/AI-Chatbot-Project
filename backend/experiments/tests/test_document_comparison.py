"""The existing harness can isolate retrieval without graph/interpretation changes."""
import asyncio
from unittest.mock import patch
import pytest
from backend.experiments.evaluate import evaluate, main
from backend.experiments.schema import Proposal


def test_old_and_current_selector_arms_share_composition_and_restore_patch():
    from backend.pipeline import select_documents
    from backend import pipeline
    scenario = {'id':'document-only-control', 'merchant':'forma', 'split':'development', 'turns':[
        {'question':'Studio Floor Lamp price, and can I use coupon codes?',
         'proposal':Proposal().model_dump(mode='json'),
         'parts':['The Studio Floor Lamp costs $129 AUD. No discounts or coupon codes are documented.'],
         'expected':{'contains':['129','AUD']}}]}
    rows = asyncio.run(evaluate([scenario], arms=('document-baseline','baseline')))
    assert [r['arm'] for r in rows] == ['document-baseline','baseline']
    assert pipeline.select_documents is select_documents
    for row in rows:
        assert row['mode'] not in {'provider_error','internal_error','interpretation_error'}
        assert not row['interpretation_evaluable']
        assert 1 <= row['model_calls'] <= 2  # existing bounded composition/repair
        assert all(c['kind']=='compose' for c in row['calls'])
        assert row['merchant_sha256'] == rows[0]['merchant_sha256']
    assert rows[1]['correct']


def test_live_frozen_comparison_still_requires_paid_opt_in():
    with patch('backend.experiments.evaluate.LiveProvider') as provider:
        with pytest.raises(SystemExit) as exc:
            main(['--live','--arms','document-baseline','baseline'])
    assert exc.value.code == 2
    provider.assert_not_called()
