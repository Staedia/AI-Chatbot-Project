"""Public schema, deterministic evidence, protocol doubles and offline trace replay.

Nothing here measures natural-language tool selection by a real model.
"""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from backend.business_tools import ARGUMENTS,tool_schemas,public_query
from backend.tool_candidate import checked_tool,final_check,selected_answer,run,ToolMemory,SavedCall
from backend.tool_protocol import ToolCall,ToolTurn
from backend.tests.test_tools import entries
from backend.tool_debug import rejected_arguments


class NativeDouble:
    """Uses the current public interface directly; no fixture migration."""
    def __init__(self,*turns):self.turns=iter(turns);self.calls=[]
    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        self.calls.append((messages.copy(),tools,allow_tools));return next(self.turns)


def select(records,ids=None,**args):
    result,saved=checked_tool('catalogue',{'operation':'price_range','product_ids':ids,**args},records)
    assert result['ok'] and saved
    return result


def test_public_schemas_remove_contradictory_fields_and_nested_metadata():
    schemas={s['name']:s['parameters'] for s in tool_schemas()}
    assert set(schemas)=={'catalogue','products','compare_prices','search_catalogue','documents','shipping'}
    assert set(schemas['catalogue']['properties'])=={'operation','product_ids','filters','supersedes'}
    assert not {'scope','query','extremes','requested_relation'}&schemas['catalogue']['properties'].keys()
    assert 'supersedes' not in schemas['catalogue']['$defs']['Filters']['properties']
    assert set(schemas['products']['properties'])=={'product_ids','view','supersedes'}
    for schema in schemas.values():
        assert schema['additionalProperties'] is False
        assert set(schema['required'])==schema['properties'].keys()


@pytest.mark.parametrize('args',[
    {'operation':'price_range'}, {'operation':'price_range','product_ids':[]},
    {'operation':'price_range','product_ids':['unknown']},
    {'operation':'price_range','product_ids':['product-chair'],'scope':'catalogue'},
    {'operation':'filter','product_ids':None,'filters':None}])
def test_missing_invalid_or_old_scope_cannot_broaden(args):
    data,saved=checked_tool('catalogue',args,entries())
    assert not data['ok'] and saved is None and not data['facts_missing']


def test_null_whole_catalogue_and_explicit_subset_are_distinct():
    records=entries()
    global_result=select(records)
    restricted=select(records,['product-lamp','product-chair'])
    assert global_result['scope']=='catalogue' and global_result['scope_product_ids'] is None
    assert restricted['scope']=='subset' and restricted['scope_product_ids']==['product-lamp','product-chair']
    assert global_result['derived'][0]['value']=='241'
    assert restricted['derived'][0]['value']=='160'
    assert final_check('The price gap is 241 AUD.',[restricted],records)=='unsupported_amount'


@pytest.mark.parametrize('fixture,low,high,value,currency',[
    ('forma','product-ceramic','product-chair','241','AUD'),
    ('electronics','sensor','router-pro','185.05','USD'),
    ('courses','seminar','workshop','165','EUR')])
def test_range_derived_evidence_and_money_roles(fixture,low,high,value,currency):
    records=entries(fixture);result=select(records)
    calculation=result['derived'][0]
    assert calculation['value']==value and calculation['currency']==currency
    assert calculation['scope']=={'mode':'catalogue','product_ids':None}
    assert {i['entity_id'] for i in calculation['inputs']}=={low,high}
    assert set(calculation['source_ids'])=={low,high}
    assert all(i['source_ids']==[i['entity_id']] and i['currency']==currency for i in calculation['inputs'])
    assert final_check(f'The price gap is {value} {currency}.',[result],records) is None
    assert final_check(f'{value} {currency} separates them.',[result],records) is None
    assert final_check(f'The difference is 1 {currency}.',[result],records) is not None
    # A genuine product price is NOT a valid difference.
    price=next(i['price'] for i in calculation['inputs'] if i['entity_id']==low)
    assert final_check(f'The difference is {price} {currency}.',[result],records)=='wrong_derived_value_or_subjects'
    other='EUR' if currency!='EUR' else 'USD'
    assert final_check(f'The difference is {value} {other}.',[result],records)=='unsupported_amount'
    title=next(e.title for e in records if e.id==low)
    assert final_check(f'{title} costs {value} {currency}.',[result],records)=='wrong_product_price'


def test_supplied_live_correct_drafts_are_preserved_without_repair():
    records=entries();fixture=json.loads((Path(__file__).parent/'fixtures/tool_live_drafts.json').read_text())
    for draft in fixture['extrema_drafts']:
        provider=NativeDouble(ToolTurn(calls=[ToolCall('a','catalogue',{'operation':'price_range','product_ids':fixture['product_ids']})]),ToolTurn(draft))
        result=asyncio.run(run(provider,'test',records,'Identify the price endpoints and how far apart they are.',[],ToolMemory()))
        assert result['reply']==draft
        assert result['model_calls']==2 and result['answer_error'] is None
        assert result['mode']=='tool_answer'


def test_calculated_relationship_checks_participants_direction_and_scope():
    records=entries();data=select(records)
    assert final_check('The chair is 241 AUD more expensive than the ceramic set.',[data],records) is None
    assert final_check('The chair is 241 AUD cheaper than the ceramic set.',[data],records)=='wrong_comparison_direction'
    assert final_check('The lamp and chair have a price difference of 241 AUD.',[data],records) is not None
    # Keep price association through comma fragments, but not across sentences or entities.
    assert final_check('Everyday Ceramic Set, priced at 48 AUD. The Weekend Chair, priced at 289 AUD.',[data],records) is None
    assert final_check('Everyday Ceramic Set, priced at 289 AUD. The Weekend Chair, priced at 48 AUD.',[data],records)=='wrong_product_price'


def test_unknown_prices_mixed_currency_and_conflicts_do_not_establish_a_range():
    for change in ['missing','currency','conflict']:
        records=entries('courses')
        if change=='missing':records[0].product.price=None
        elif change=='currency':records[0].product.currency='USD'
        else:
            other=records[0].model_copy(deep=True);other.id='disputed';other.product.price=other.product.price+1;records.append(other)
        data=select(records)
        assert not data['derived']


@pytest.mark.parametrize('fixture,id',[('forma','product-chair'),('electronics','sensor'),('courses','seminar')])
def test_detail_tool_returns_sourced_content_not_name_inferences(fixture,id):
    records=entries(fixture);source=next(e for e in records if e.id==id)
    provider=NativeDouble(ToolTurn(calls=[ToolCall('a','products',{'product_ids':[id],'view':'details'})]),
        ToolTurn(json.dumps({'parts':[{'evidence_ids':['current-1'],'text':''}]})))
    result=asyncio.run(run(provider,'test',records,'What information is actually documented about this?',[],ToolMemory()))
    assert source.content in result['reply'] and result['model_calls']==2 and result['answer_error'] is None
    assert result['evidence'][0]['result']['products'][0]['description']['source_id']==id


@pytest.mark.parametrize('draft',[
    'Based on the name, it is likely designed for comfort. Would you like more information?',
    'It is probably stylish and intended for relaxing.',
    'This seems to be a premium offering, although I could not retrieve the details.'])
def test_failed_lookup_never_authorizes_speculation_even_with_uncertainty_or_question(draft):
    provider=NativeDouble(ToolTurn(calls=[ToolCall('a','products',{'product_ids':[],'view':'details'})]),ToolTurn(draft))
    result=asyncio.run(run(provider,'test',entries(),'Describe it.',[],ToolMemory()))
    assert result['reply']!=draft and not any(s in result['reply'] for s in ['stylish','premium','designed for comfort'])
    assert result['mode']=='verified_recovery' and result['answer_error']=='failed_evidence'
    assert result['model_calls']==2
    assert result['trace'][0]['category']=='argument_validation'


def test_failure_and_missing_documentation_have_separate_results():
    records=entries('electronics')
    failed,_=checked_tool('products',{'view':'details','product_ids':['not-a-record']},records)
    unknown,_=checked_tool('products',{'view':'availability','product_ids':['sensor']},records)
    assert not failed['ok'] and not failed['facts_missing'] and failed['stage']=='reference_validation'
    assert unknown['ok'] and unknown['facts_missing'] and unknown['result']['status']=='unknown'


def test_social_conversation_is_still_possible_after_refreshed_context():
    memory=ToolMemory(calls=[SavedCall(name='catalogue',arguments={'operation':'lookup','scope':'subset','product_ids':['product-chair']})])
    for text in ['It has been a frustrating conversation.','I understand.','Hello! What can I help with?']:
        result=asyncio.run(run(NativeDouble(ToolTurn(text)),'test',entries(),'I am frustrated.',[],memory))
        assert result['reply']==text and result['model_calls']==1


def test_failure_in_mixed_request_is_scoped_and_visible():
    records=entries()
    provider=NativeDouble(ToolTurn(calls=[ToolCall('a','products',{'view':'details','product_ids':[]}),
        ToolCall('b','documents',{'query':'returns'})]),
        ToolTurn(json.dumps({'parts':[{'evidence_ids':['current-1'],'text':''},
                                    {'evidence_ids':['current-2'],'text':''}]})))
    result=asyncio.run(run(provider,'test',records,'Describe it and explain returns.',[],ToolMemory()))
    assert 'could not retrieve' in result['reply'] and 'return' in result['reply'].lower()
    assert result['mode']=='verified_recovery' and result['answer_error']=='invalid_tool_arguments'
    assert result['model_calls']==2


def test_rejected_arguments_are_useful_bounded_and_sanitized(tmp_path):
    raw={'operation':'price_range','scope':'catalogue','product_ids':['product-chair'],
         'query':'person@example.com sk-private-secret','api_key':'private-value','filters':{'maximum':'100','currency':'AUD'}}
    provider=NativeDouble(ToolTurn(calls=[ToolCall('a','catalogue',raw)]),ToolTurn('A plausible answer?'))
    result=asyncio.run(run(provider,'test',entries(),'Unused private content.',[],ToolMemory(),diagnostic_dir=tmp_path))
    artifact=json.loads((tmp_path/(result['correlation_id']+'.json')).read_text())
    attempt=artifact['trace'][0]
    assert attempt['arguments']['scope']=='catalogue'
    assert attempt['arguments']['product_ids']==['product-chair']
    assert attempt['arguments']['filters']['maximum']=='100'
    assert {'field':'scope','type':'extra_forbidden'} in attempt['result']['validation_errors']
    assert attempt['category']=='argument_validation'
    assert attempt['arguments']['query']=='[omitted]'
    text=json.dumps(artifact)
    assert not any(v in text for v in ['private-value','person@example.com','sk-private-secret','Unused private content'])
    assert rejected_arguments('products',{'product_ids':['someone@example.com'],'view':'details'},entries())['product_ids']==['[unverified_reference]']
    assert rejected_arguments('products','{"credentials": "not valid',entries())['encoding']=='invalid_json'


def test_prior_query_presentation_uses_current_public_schema():
    name,args=public_query('catalogue',{'operation':'compare','scope':'subset','product_ids':['sensor','router']})
    assert name=='compare_prices' and 'scope' not in args
    assert ARGUMENTS[name].model_validate(args)


def test_followups_recheck_changed_facts_and_replace_constraints():
    records=entries('courses')
    first=asyncio.run(run(NativeDouble(ToolTurn(calls=[ToolCall('a','catalogue',{
        'operation':'filter','product_ids':None,'filters':{'maximum':'300','currency':'EUR'}})]),
        ToolTurn('Under 300 EUR: Research Seminar costs 210 EUR.')),'test',records,'Show options within this cap.',[],ToolMemory()))
    second_provider=NativeDouble(ToolTurn(calls=[ToolCall('b','catalogue',{'operation':'price_range','product_ids':None})]),
        ToolTurn('Research Seminar costs 210 EUR. Methods Workshop costs 375 EUR. The gap is 165 EUR.'))
    second=asyncio.run(run(second_provider,'test',records,'Drop the cap; show both endpoints and the spread.',[],first['memory']))
    assert second['answer_error'] is None and second['model_calls']==2
    # A recheck uses current verified inputs, not the previous assistant's numbers.
    next(e for e in records if e.id=='workshop').product.price+=25
    third=asyncio.run(run(NativeDouble(ToolTurn('Research Seminar costs 210 EUR. Methods Workshop costs 400 EUR. The gap is 190 EUR.')),
        'test',records,'Would you verify both conclusions?',[],second['memory']))
    assert third['answer_error'] is None and '190' in third['reply']


def test_execution_exception_retains_attempt_and_safe_stage(tmp_path):
    provider=NativeDouble(ToolTurn(calls=[ToolCall('a','products',{'view':'details','product_ids':['product-chair']})]))
    with patch('backend.tool_candidate.execute_tool',side_effect=RuntimeError('private exception content')):
        with pytest.raises(Exception):
            asyncio.run(run(provider,'test',entries(),'Details?',[],ToolMemory(),diagnostic_dir=tmp_path))
    raw=next(tmp_path.glob('*.json')).read_text();artifact=json.loads(raw)
    assert 'private exception content' not in raw
    assert artifact['trace'][0]['name']=='products'
    assert artifact['trace'][0]['arguments']['product_ids']==['product-chair']
    assert artifact['trace'][-1]['diagnostic']['stage']=='tool_execution'
    assert artifact['trace'][-1]['diagnostic']['exception_class']=='RuntimeError'


def test_widget_endpoint_uses_real_sdk_protocol_with_offline_transport(tmp_path):
    """The same HTTP route, settings/provider/SDK and state boundary as the widget.

    Only upstream HTTP is mocked; tool selection and prose are still supplied, so
    this tests integration, not real-model interpretation.
    """
    import httpx
    from uuid import uuid4
    from openai import AsyncOpenAI
    from fastapi.testclient import TestClient
    from backend.app import create_app,Settings
    from backend.knowledge import KnowledgeStore,LexicalRetriever
    from backend.tests.test_tool_protocol import envelope
    captured=[]
    text='Everyday Ceramic Set is cheapest at 48 AUD. The Weekend Chair is most expensive at 289 AUD. The price gap is 241 AUD.'
    def upstream(request):
        body=json.loads(request.content);captured.append(body)
        if len(captured)==1:
            output=[{'type':'function_call','id':'fc_smoke','call_id':'call_smoke','name':'catalogue',
                'arguments':json.dumps({'operation':'price_range','product_ids':None,'filters':None,'supersedes':[]})}]
        else:output=[{'type':'message','id':'msg_smoke','role':'assistant','status':'completed',
                      'content':[{'type':'output_text','text':text,'annotations':[]}]}]
        return httpx.Response(200,json=envelope(output))
    def factory(**kwargs):
        return AsyncOpenAI(base_url='https://unit.test/v1',organization='unit',project='unit',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(upstream),trust_env=False),**kwargs)
    store=KnowledgeStore(tmp_path/'knowledge.json');store.save(entries())
    settings=Settings(_env_file=None,openai_api_key='offline-placeholder',knowledge_path=store.path)
    client=TestClient(create_app(settings,retriever=LexicalRetriever(store)))
    body={'provider':'openai','model':'gpt-4.1-mini','message':'Show the price endpoints and spread.',
          'history':[],'conversation_id':str(uuid4())}
    with patch('backend.tool_protocol.AsyncOpenAI',side_effect=factory):
        response=client.post('/api/chat/tools',json=body)
        assert response.status_code==200 and response.json()['reply']==text
        body.update(message='Double-check both.',state_token=response.json()['state_token'],
                    history=[{'role':'user','content':body['message']},{'role':'assistant','content':text}])
        followup=client.post('/api/chat/tools',json=body)
        assert followup.status_code==200 and followup.json()['reply']==text
    assert len(captured)==3
    tools={t['name']:t for t in captured[0]['tools']}
    assert 'scope' not in tools['catalogue']['parameters']['properties']
    result=json.loads(next(i['output'] for i in captured[1]['input'] if i.get('type')=='function_call_output'))
    assert result['derived'][0]['value']=='241'
    context=json.loads(next(i['content'] for i in captured[2]['input'] if i['role']=='user' and i['content'].startswith('{')))
    assert context['prior_queries'][0]['arguments']['operation']=='price_range'
    assert 'scope' not in context['prior_queries'][0]['arguments']


@pytest.mark.parametrize('ids,relation,prefix',[
    (['product-lamp','product-chair'],'cheaper','Yes'),
    (['product-chair','product-lamp'],'cheaper','No'),
    (['product-lamp','product-chair'],'more_expensive','No'),
    (['product-chair','product-lamp'],'more_expensive','Yes')])
def test_public_comparison_keeps_order_and_yes_no_meaning(ids,relation,prefix):
    records=entries()
    data,_=checked_tool('compare_prices',{'subject_id':ids[0],'target_id':ids[1],'requested_relation':relation},records)
    assert data['ok'] and data['derived'][0]['value']=='160'
    assert data['result']['comparison']['subject_id']==ids[0]
    assert final_check(prefix+'. The verified price difference is 160 AUD.',[data],records) is None
    opposite='No' if prefix=='Yes' else 'Yes'
    assert final_check(opposite+'. The verified price difference is 160 AUD.',[data],records)=='wrong_comparison_confirmation'


def test_filtered_range_calculation_cannot_borrow_another_scope():
    records=entries()
    whole=select(records);whole.update(evidence_id='current-1',origin='current',role='current-result')
    filtered=select(records,filters={'maximum':'100','currency':'AUD'})
    filtered.update(evidence_id='current-2',origin='current',role='current-result')
    assert filtered['derived'][0]['value']=='17'
    assert filtered['derived'][0]['filters']['maximum']=='100'
    draft={'parts':[{'evidence_ids':['current-1'],'text':'The price gap is 241 AUD.'},
                    {'evidence_ids':['current-2'],'text':'The price gap is 17 AUD.'}]}
    assert selected_answer(json.dumps(draft),[whole,filtered],records)[1] is None
    draft['parts'][1]['text']='The price gap is 241 AUD.'
    assert selected_answer(json.dumps(draft),[whole,filtered],records)[1]=='unsupported_amount'


def test_fixture_migration_preserves_frozen_old_interface_replays():
    from backend.experiments.providers import ScriptedTools,tool_fixture_call
    plan=[[{'name':'catalogue','arguments':{'operation':'compare','scope':'subset','product_ids':['sensor','router']}}]]
    current=asyncio.run(ScriptedTools(plan,'').tool_turn('test',[],tool_schemas()))
    historical=asyncio.run(ScriptedTools(plan,'').tool_turn('test',[],[{'name':'catalogue'}]))
    assert current.calls[0].name=='compare_prices'
    assert historical.calls[0].name=='catalogue' and historical.calls[0].arguments['scope']=='subset'
    invalid={'operation':'lookup','scope':'subset','product_ids':['sensor'],'query':'must not be discarded'}
    assert tool_fixture_call('catalogue',invalid)==('catalogue',invalid)
