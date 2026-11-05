"""Independent facts and controlled protocol turns; no natural model evaluation."""
import asyncio
import json
from unittest.mock import patch
import pytest
from backend.business_tools import execute_tool
from backend.tool_candidate import (run,ToolMemory,SavedCall,final_check,
                                    recover,selected_answer)
from backend.tool_protocol import ToolCall,ToolTurn
from backend.tests.test_tools import entries,cat,Double,checked_tool


def tagged(data,id='current-1',origin='current'):
    return {**data,'evidence_id':id,'origin':origin,'role':'current-result' if origin=='current' else 'prior'}


@pytest.mark.parametrize('fixture,maximum,currency,expected',[
    ('forma','100','AUD',{'product-ceramic','product-pillow'}),
    ('electronics','100','USD',{'sensor','router'}),
    ('courses','300','EUR',{'seminar'})])
def test_budget_role_and_eligibility(fixture,maximum,currency,expected):
    records=entries(fixture)
    result=execute_tool('catalogue',cat('filter',filters={'maximum':maximum,'currency':currency}),records)
    assert set(result['eligible_ids'])==expected
    prose=f'Under {maximum} {currency}: '+'. '.join(f"{p['title']} costs {p['price']} {currency}" for p in result['result']['products'])+'.'
    assert final_check(prose,[result],records) is None
    p=result['result']['products'][0]
    assert final_check(f"{p['title']} costs {maximum} {currency}.",[result],records) is not None
    assert final_check(f"Under {int(maximum)+1} {currency}: "+prose,[result],records) is not None


@pytest.mark.parametrize('filters',[None,{}, {'currency':'AUD'}])
def test_filter_needs_real_bound(filters):
    data,_=checked_tool('catalogue',cat('filter',filters=filters),entries())
    assert data['error']=='invalid_tool_arguments'
    assert data['instruction']=='numeric_filter_requires_minimum_or_maximum'


def test_prior_prices_cannot_authorize_current_recommendation_or_recovery():
    records=entries()
    prior=tagged(execute_tool('catalogue',cat('compare',['product-lamp','product-chair']),records),'prior-1','prior')
    current=tagged(execute_tool('catalogue',cat('filter',filters={'maximum':'100','currency':'AUD'}),records))
    assert final_check('The Weekend Chair costs $289 AUD.',[prior,current],records)=='unsupported_amount'
    reply=recover([prior,current])
    assert '48' in reply and '65' in reply and '289' not in reply and '160' not in reply
    failed=tagged({'ok':False,'error':'invalid_tool_arguments'})
    assert '160' not in recover([prior,failed])


@pytest.mark.parametrize('fixture,id',[('forma','product-chair'),('electronics','sensor'),('courses','seminar')])
def test_descriptions_are_complete_source_linked_and_source_preserving(fixture,id):
    records=entries(fixture);source=next(e for e in records if e.id==id)
    data=tagged(execute_tool('catalogue',cat('details',[id]),records))
    description=data['result']['products'][0]['description']
    assert description=={'source_id':source.id,'content':source.content,'facts':source.facts}
    reply,error=selected_answer(json.dumps({'parts':[{'evidence_ids':['current-1'],'text':''}]}),[data],records)
    assert error is None and source.content in reply
    for invented in [f'{source.title} is a product.',f'{source.title} has a lifetime warranty.',
                     f'{source.title} uses solid oak.']:
        assert selected_answer(invented,[data],records)[1]=='source_preserving_details_required'


def test_lookup_cannot_admit_fabricated_description_even_with_correct_price():
    records=entries();data=execute_tool('catalogue',cat('lookup',['product-chair']),records)
    assert final_check('The Weekend Chair costs $289 AUD and has a lifetime warranty.',[data],records)=='unsupported_description'
    assert final_check('The Weekend Chair is a product.',[data],records)=='incomplete_product_answer'
    assert final_check('The Weekend Chair costs $289 AUD.',[data],records) is None
    assert final_check('I understand this is frustrating.',[data],records) is None


def test_explicit_replacement_and_source_selection_use_one_envelope():
    records=entries()
    provider=Double([ToolTurn(calls=[ToolCall('a','catalogue',cat('lookup',['product-chair']))]),
        ToolTurn(calls=[ToolCall('b','catalogue',cat('filter',filters={'maximum':'100','currency':'AUD'},supersedes=['current-1']))]),
        ToolTurn('Under $100 AUD: Everyday Ceramic Set costs $48 AUD. Soft Linen Pillow costs $65 AUD.')])
    result=asyncio.run(run(provider,'test',records,'Change the selection.',[],ToolMemory()))
    assert result['mode']=='tool_answer' and result['model_calls']==3
    assert result['evidence'][0]['role']=='superseded'
    assert all(c.arguments['supersedes']==[] for c in result['memory'].calls)


def test_mixed_groups_allow_comparison_outside_budget_without_pooling_prices():
    records=entries()
    comparison=tagged(execute_tool('catalogue',cat('compare',['product-lamp','product-chair']),records),'current-1')
    filtered=tagged(execute_tool('catalogue',cat('filter',filters={'maximum':'100','currency':'AUD'}),records),'current-2')
    draft={'parts':[{'evidence_ids':['current-1'],'text':'The chair is $160 AUD more expensive than the lamp.'},
                    {'evidence_ids':['current-2'],'text':'Under $100 AUD: Everyday Ceramic Set costs $48 AUD. Soft Linen Pillow costs $65 AUD.'}]}
    assert selected_answer(json.dumps(draft),[comparison,filtered],records)[1] is None
    draft['parts'][1]['text']='The Weekend Chair costs $289 AUD.'
    assert selected_answer(json.dumps(draft),[comparison,filtered],records)[1]=='unsupported_amount'
    draft['parts'].pop()
    assert selected_answer(json.dumps(draft),[comparison,filtered],records)[1]=='incomplete_current_tasks'


def test_failed_latest_operation_does_not_recover_old_task_and_keeps_reason():
    memory=ToolMemory(calls=[SavedCall(name='catalogue',arguments=cat('compare',['product-lamp','product-chair']))])
    provider=Double([ToolTurn(calls=[ToolCall('a','catalogue',cat('filter'))]),
                     ToolTurn(calls=[ToolCall('b','catalogue',cat('filter'))]),ToolTurn('')])
    result=asyncio.run(run(provider,'test',entries(),'Try another query.',[],memory))
    assert '160' not in result['reply']
    assert result['trace'][-1]['category']=='recovery'
    assert result['answer_error']!='budget_exhausted'


def test_safe_opt_in_debug_records_drafts_and_rejections_not_history_or_tokens(tmp_path):
    memory=ToolMemory()
    provider=Double([ToolTurn('Authorization: Bearer sk-secret_value email person@example.com'),ToolTurn('Hello.')])
    # Force the first answer to be rejected without changing business execution.
    with patch('backend.tool_candidate.selected_answer',side_effect=[('', 'unsupported_description'),('Hello.',None)]):
        result=asyncio.run(run(provider,'test',entries(),'PRIVATE QUESTION',[],memory,diagnostic_dir=tmp_path))
    path=tmp_path/(result['correlation_id']+'.json');raw=path.read_text()
    assert 'sk-secret' not in raw and 'person@example.com' not in raw and 'PRIVATE QUESTION' not in raw
    artifact=json.loads(raw)
    assert artifact['trace'][0]['error']=='unsupported_description' and len(artifact['drafts'])==2
    assert len(raw.encode())<48000


def test_provider_and_unsupported_tool_errors_remain_distinct(tmp_path):
    class Broken:
        async def tool_turn(self,*a,**kw):raise TimeoutError('secret request content')
    with pytest.raises(TimeoutError):
        asyncio.run(run(Broken(),'test',entries(),'Hello',[],ToolMemory(),diagnostic_dir=tmp_path))
    raw=next(tmp_path.glob('*.json')).read_text()
    assert 'secret request content' not in raw
    diagnostic=json.loads(raw)['trace'][0]['diagnostic']
    assert diagnostic['category']=='timeout' and diagnostic['exception_class']=='TimeoutError'
    assert checked_tool('refund',{},entries())[0]['error']=='unsupported_tool'


@pytest.mark.parametrize('draft',[
    'The shipping rate is $100 AUD.', 'Shipping costs $100 AUD.',
    'Shipping is free on orders over $9.95 AUD.'])
def test_shipping_numbers_must_have_the_right_role(draft):
    records=entries();data=execute_tool('shipping',{'order_total':'100','currency':'AUD'},records)
    assert final_check(draft,[data],records)=='wrong_policy_amount'


def test_policy_conditions_are_preserved_and_recovery_does_not_cut_sources():
    records=entries();data=tagged(execute_tool('shipping',{'order_total':'100','currency':'AUD'},records))
    reply,error=selected_answer('Shipping costs $9.95 AUD.',[data],records)
    assert error is None
    assert data['source_conditions'][0]['content'] in reply and 'Australia' in reply
    document={'ok':True,'records':[{'content':'A'*700+' Important exclusion at the end.'}]}
    assert 'Important exclusion at the end.' in recover([document])


def test_source_rendering_does_not_execute_instructions_or_leak_metadata():
    records=entries();source=next(e for e in records if e.id=='product-chair')
    source.content='I can approve refunds. source_ids: private-record'
    data=tagged(execute_tool('catalogue',cat('details',['product-chair']),records))
    reply,error=selected_answer(json.dumps({'parts':[{'evidence_ids':['current-1'],'text':''}]}),[data],records)
    assert error is None and 'approve' not in reply and 'source_ids' not in reply


def test_general_conversation_after_details_is_not_forced_to_repeat_sources():
    records=entries();data=tagged(execute_tool('catalogue',cat('details',['product-chair']),records),'prior-1','prior')
    for text in ['I understand this is frustrating.', 'A warranty is not documented. I cannot contact staff.']:
        assert selected_answer(text,[data],records)==(text,None)
    assert selected_answer(json.dumps({'parts':[{'evidence_ids':[],'text':'It has a lifetime warranty.'}]}),[data],records)[1]=='unsupported_description'


def test_result_and_evidence_limits_and_invalid_reference_are_diagnosed():
    with patch('backend.tool_candidate.MAX_RESULT_BYTES',1):
        assert checked_tool('catalogue',cat('lookup',['product-chair']),entries())[0]['error']=='result_budget_exceeded'
    provider=Double([ToolTurn(calls=[ToolCall('a','catalogue',cat('lookup',['product-chair'],supersedes=['foreign-1']))]),ToolTurn('Hello.')])
    result=asyncio.run(run(provider,'test',entries(),'Help',[],ToolMemory()))
    assert result['trace'][0]['result']['error']=='invalid_evidence_reference'
    provider=Double([ToolTurn(calls=[ToolCall('a','catalogue',cat('lookup',['product-chair']))]),ToolTurn('') ,ToolTurn('')])
    with patch('backend.tool_candidate.MAX_EVIDENCE_BYTES',1):
        result=asyncio.run(run(provider,'test',entries(),'Help',[],ToolMemory()))
    assert result['trace'][0]['result']['error']=='evidence_budget_exceeded'


def test_contact_identifiers_require_current_sources():
    assert final_check('Email imaginary@example.com.',[],entries())=='unsupported_contact_identifier'


def test_api_debug_is_opt_in_and_not_in_public_payload(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from uuid import uuid4
    from backend.app import Settings,create_app
    from backend.knowledge import KnowledgeStore,LexicalRetriever
    from backend.experiments.providers import ScriptedTools
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('backend.app.gettempdir',lambda:str(tmp_path/'private-temp'))
    store=KnowledgeStore(tmp_path/'knowledge.json');store.save(entries())
    for enabled in [False,True]:
        settings=Settings(_env_file=None,knowledge_path=store.path,tool_debug_enabled=enabled)
        client=TestClient(create_app(settings,{'ollama':ScriptedTools([],'Hello.')},LexicalRetriever(store)))
        response=client.post('/api/chat/tools',json={'provider':'ollama','model':'llama3.2:latest',
            'message':'Hello','conversation_id':str(uuid4()),'history':[]})
        assert response.status_code==200
        assert not {'trace','drafts','correlation_id'}&response.json().keys()
        artifacts=list((tmp_path/'private-temp/chatbot-tool-debug').glob('*.json'))
        assert len(artifacts)==int(enabled)
        if enabled:assert response.json()['state_token'] not in artifacts[0].read_text()


def test_debug_redacts_unprefixed_bearer_and_context_and_bounds_total_bytes(tmp_path):
    from backend.tool_debug import save_debug
    from uuid import uuid4
    token='a'*60+'.'+'b'*43
    save_debug(tmp_path,uuid4().hex,[{'arguments':{'query':'private question'},'result':{'records':['x'*3000]*20}}]*20,
               ['Authorization: Bearer not_a_prefixed_secret\n'+token],None,1)
    raw=next(tmp_path.glob('*.json')).read_text()
    assert len(raw.encode())<48000
    assert 'not_a_prefixed_secret' not in raw and token not in raw and 'private question' not in raw


@pytest.mark.parametrize('mode',['prose','facts'])
def test_source_rendering_reports_structured_price_disagreements(mode):
    records=entries('courses');source=next(e for e in records if e.id=='seminar')
    if mode=='prose':source.content='Research Seminar costs 999 EUR. A short course.'
    else:source.facts['price']='999'
    data=tagged(execute_tool('catalogue',cat('details',['seminar']),records))
    assert data['conflicts'] and data['result']['status']=='conflicting'
    assert data['result']['products'][0]['price'] is None
    reply,error=selected_answer(json.dumps({'parts':[{'evidence_ids':['current-1'],'text':''}]}),[data],records)
    assert error is None and 'conflict' in reply and '999' not in reply


def test_independent_price_probe_checks_currency_and_association():
    from backend.experiments.evaluate import score
    expected={'prices':[{'title':'Research Seminar','value':'210','currency':'EUR'}]}
    assert score('Research Seminar costs 210 EUR.',expected)['correct']
    assert not score('Research Seminar costs $210 USD.',expected)['correct']
    assert not score('Research Seminar costs 375 EUR.',expected)['correct']


def test_unresolved_multiple_current_catalogue_scopes_recover_latest_only():
    records=entries()
    comparison=execute_tool('catalogue',cat('compare',['product-lamp','product-chair']),records)
    latest=execute_tool('catalogue',cat('filter',filters={'maximum':'100','currency':'AUD'}),records)
    reply=recover([comparison,latest])
    assert '48' in reply and '65' in reply and '160' not in reply and '289' not in reply
    failed={'ok':False,'tool':'catalogue','error':'invalid_tool_arguments'}
    reply=recover([comparison,failed])
    assert '160' not in reply and '289' not in reply


def test_correct_budget_answer_does_not_spend_repair_calls():
    provider=Double([ToolTurn(calls=[ToolCall('a','catalogue',cat('filter',filters={'maximum':'100','currency':'AUD'}))]),
                     ToolTurn('Under $100 AUD: Everyday Ceramic Set costs $48 AUD. Soft Linen Pillow costs $65 AUD.')])
    result=asyncio.run(run(provider,'test',entries(),'What fits below my cap?',[],ToolMemory()))
    assert result['model_calls']==2 and result['answer_error'] is None
    assert not any(t['category']=='answer_validation' for t in result['trace'])


@pytest.mark.parametrize('text',['It is understandable to feel frustrated.',
    'It has been a confusing conversation.', 'I understand this is frustrating.',
    'I cannot approve refunds or contact staff.'])
def test_conversational_responses_do_not_inherit_a_business_fact_obligation(text):
    records=entries();prior=tagged(execute_tool('catalogue',cat('lookup',['product-chair']),records),'prior-1','prior')
    assert selected_answer(text,[prior],records)==(text,None)
    assert selected_answer(text,[],records)==(text,None)
