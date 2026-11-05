"""Direct tools, bounded loop, independent factual assertions; no live models."""
import asyncio
import json
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
import pytest

from backend.business_tools import execute_tool,tool_schemas
from backend.tool_candidate import run,ToolMemory,checked_tool as check_public_tool,final_check,pack_memory,unpack_memory
from backend.tool_protocol import ToolTurn,ToolCall
from backend.conversation import StateCodec,InvalidConversation
from backend.knowledge import KnowledgeStore
from backend.models import Entry
from backend.evaluations.document_retrieval.__main__ import FIXTURES
from backend.provider_diagnostics import ModelError


def entries(name='forma'):return KnowledgeStore(FIXTURES[name]).list()
def cat(operation,ids=None,**kwargs):return {'operation':operation,'product_ids':ids or [],'scope':'subset' if ids else 'catalogue',**kwargs}


def checked_tool(name,args,records):
    """These existing component probes exercise the private executor/state contract."""
    return check_public_tool(name,args,records,stored=True)


@pytest.mark.parametrize('fixture,ids,prices,currency,difference',[
    ('forma',['product-lamp','product-chair'],['129','289'],'AUD','160'),
    ('electronics',['sensor','router-pro'],['19.95','205'],'USD','185.05'),
    ('courses',['seminar','workshop'],['210','375'],'EUR','165')])
def test_authoritative_prices_and_decimal_comparison(fixture,ids,prices,currency,difference):
    data=execute_tool('catalogue',cat('compare',ids,requested_relation='cheaper'),entries(fixture))
    assert {p['id']:p['price'] for p in data['result']['products']}==dict(zip(ids,prices))
    assert data['result']['comparison']['difference']==difference
    assert data['result']['comparison']['currency']==currency
    assert data['result']['status']=='known_positive'
    reverse=execute_tool('catalogue',cat('compare',ids[::-1],requested_relation='cheaper'),entries(fixture))
    assert reverse['result']['status']=='known_negative'
    assert reverse['result']['comparison']['difference']==difference


def test_filters_and_both_extremes_use_complete_scope_and_explicit_operators():
    data=execute_tool('catalogue',cat('extrema',extremes=['cheapest','most_expensive']),entries())
    assert data['result']['extrema']=={'cheapest':['product-ceramic'],'most_expensive':['product-chair']}
    inclusive=execute_tool('catalogue',cat('filter',filters={'maximum':'65','maximum_inclusive':True,'currency':'AUD'}),entries())
    strict=execute_tool('catalogue',cat('filter',filters={'maximum':'65','maximum_inclusive':False,'currency':'AUD'}),entries())
    assert {p['id'] for p in inclusive['result']['products']}=={'product-ceramic','product-pillow'}
    assert [p['id'] for p in strict['result']['products']]==['product-ceramic']


def test_two_subjects_stock_unknown_and_discovery_ambiguity():
    data=execute_tool('catalogue',cat('availability',['router','router-pro']),entries('electronics'))
    assert len(data['result']['products'])==2 and data['result']['status']=='unknown'
    assert all(p['availability']=='unknown' for p in data['result']['products'])
    search=execute_tool('catalogue',cat('search',query='router'),entries('electronics'))
    assert {p['id'] for p in search['candidates']}=={'router','router-pro'}
    assert execute_tool('catalogue',cat('search',query='quantum toaster'),entries('electronics'))['candidates']==[]
    scoped=execute_tool('catalogue',cat('search',['sensor'],query='router'),entries('electronics'))
    assert scoped['candidates']==[]  # discovery cannot silently escape explicit scope
    invalid,_=checked_tool('catalogue',cat('search',query='router',filters={'maximum':'100','currency':'USD'}),entries('electronics'))
    assert not invalid['ok']  # no ignored numeric constraints on discovery


@pytest.mark.parametrize('name,args',[
    ('catalogue',cat('lookup',['not-real'])),('catalogue',cat('compare',['sensor'])),
    ('catalogue',cat('lookup',['sensor'],price='1')),('catalogue',cat('filter',filters={'maximum':'NaN','currency':'USD'})),
    ('catalogue',cat('filter',filters={'maximum':'100'})),('approve_refund',{}),
    ('documents',{'query':'help','file_path':'private'}),('shipping',{'order_total':'100'})])
def test_invalid_arguments_never_authorise_actions_or_data(name,args):
    data,saved=checked_tool(name,args,entries('electronics'))
    assert not data['ok'] and not data['facts_missing'] and saved is None


@pytest.mark.parametrize('total,fee',[('100','9.95'),('100.01','0'),('99.99','9.95')])
def test_strict_shipping_boundary_and_packing(total,fee):
    data=execute_tool('shipping',{'order_total':total,'currency':'AUD'},entries())
    p=data['policies'][0]
    assert p['operator']=='gt' and p['fee']==fee
    assert p['packing_days']=='1-2' and p['dispatch_days'] is None
    assert p['transit_days']=='3-7' and p['guaranteed_delivery'] is None and not p['issues']
    assert data['coverage']=='order_value_condition_only'


def test_inclusive_shipping_and_unknown_boundary_are_not_guessed():
    data=execute_tool('shipping',{'order_total':'75','currency':'USD'},entries('electronics'))
    assert data['policies'][0]['fee']=='0' and data['policies'][0]['operator']=='gte'
    unknown=Entry(id='ship',topic='shipping',category='shipping',title='Shipping',keywords=['shipping'],
                  content='Shipping terms require confirmation.',facts={'currency':'USD','rate':'6','free_shipping_threshold':'75'})
    p=execute_tool('shipping',{'order_total':'75','currency':'USD'},[unknown])['policies'][0]
    assert p['operator'] is None and p['fee'] is None


def test_conflicts_suppress_disputed_values():
    records=entries('electronics')
    sensor=next(e for e in records if e.id=='sensor')
    raw=sensor.model_dump(mode='json');raw['id']='sensor-disputed';raw['product']['price']='999'
    other=Entry.model_validate(raw)
    data=execute_tool('catalogue',cat('lookup',['sensor']),records+[other])
    assert data['conflicts'] and data['result']['products'][0]['price'] is None


def test_correct_difference_empathy_and_capability_explanation_preserved():
    records=entries();data=execute_tool('catalogue',cat('compare',['product-lamp','product-chair']),records)
    assert final_check('The chair is $160 AUD more expensive than the lamp.',[data],records) is None
    assert final_check('I understand this is frustrating.',[],records) is None
    assert final_check('I cannot contact staff or approve refunds.',[],records) is None
    assert final_check('I can contact the staff for you.',[],records)=='unsupported_action'
    assert final_check('The lamp is more expensive than the chair.',[data],records)=='wrong_comparison_direction'
    stock=execute_tool('catalogue',cat('availability',['product-lamp']),records)
    assert final_check('The lamp is in stock.',[stock],records)=='unsupported_availability'
    assert final_check('Yes, both are in stock.',[stock],records)=='unsupported_availability'
    assert final_check('tool_call_id: call_example',[stock],records)=='internal_metadata'


def test_amount_associations_include_eur_and_no_silent_price_swap():
    records=entries('courses');data=execute_tool('catalogue',cat('lookup',['seminar','workshop']),records)
    assert final_check('Research Seminar costs 210 EUR. Methods Workshop costs 375 EUR.',[data],records) is None
    assert final_check('Research Seminar costs 375 EUR.',[data],records)=='wrong_product_price'


def test_wrong_packing_threshold_and_free_claims_rejected():
    records=entries();data=execute_tool('shipping',{'order_total':'100','currency':'AUD'},records)
    assert final_check('Dispatch takes 1-2 business days.',[data],records)=='wrong_timing_attribute'
    assert final_check('Shipping is free at $100 AUD.',[data],records)=='unverified_free_shipping'
    assert final_check('Shipping is free on orders of at least $100 AUD.',[data],records)=='wrong_threshold_operator'


class Double:
    def __init__(self,turns):self.turns=iter(turns);self.messages=[];self.allow=[]
    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        self.messages.append(messages.copy());self.allow.append(allow_tools)
        from backend.experiments.providers import tool_fixture_call
        turn=next(self.turns)
        turn.calls=[ToolCall(c.id,*tool_fixture_call(c.name,c.arguments)) for c in turn.calls]
        return turn


def call(id,name,args):return ToolCall(id,name,args)


def test_batch_two_tools_one_round_bypasses_all_conversation_interpretation():
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('lookup',['seminar'])),call('two','documents',{'query':'recordings accessible'})]),
              ToolTurn('Research Seminar costs 210 EUR. Recordings remain accessible for 60 days.')])
    with patch('backend.reasoning.interpret',side_effect=AssertionError('legacy interpreter called')):
        result=asyncio.run(run(p,'test',entries('courses'),'Price and recording access?',[],ToolMemory()))
    assert result['model_calls']==2 and result['tool_calls']==2
    assert len(result['memory'].calls)==2 and '60' in result['reply']


def test_discovery_then_calculation_and_global_call_budget():
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('search',query='router'))]),
              ToolTurn(calls=[call('two','catalogue',cat('compare',['router','router-pro']))]),ToolTurn('The price difference is $130 USD.')])
    result=asyncio.run(run(p,'test',entries('electronics'),'Compare router variants.',[],ToolMemory()))
    assert result['model_calls']==3 and result['tool_calls']==2 and p.allow==[True,True,False]
    assert result['mode']=='tool_answer'


def test_bad_arguments_can_recover_within_limit_and_no_arbitrary_tool_execution():
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('lookup',['invented']))]),
              ToolTurn(calls=[call('two','catalogue',cat('lookup',['sensor'],supersedes=['current-1']))]),ToolTurn('Pocket Sensor costs $19.95 USD.')])
    result=asyncio.run(run(p,'test',entries('electronics'),'Sensor price?',[],ToolMemory()))
    assert result['model_calls']==3 and result['tool_calls']==2
    assert result['trace'][0]['category']=='reference_validation'
    assert result['mode']=='tool_answer' and result['answer_error'] is None


def test_exhausted_budget_returns_verified_details_not_false_missingness():
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('lookup',['sensor']))]),
              ToolTurn('Pocket Sensor costs $999 USD.'),ToolTurn('Pocket Sensor costs $999 USD.')])
    result=asyncio.run(run(p,'test',entries('electronics'),'Sensor price?',[],ToolMemory()))
    assert result['mode']=='verified_recovery' and '19.95' in result['reply'] and '999' not in result['reply']


def test_prior_query_is_reexecuted_with_current_prices_and_signed_context():
    records=entries('electronics')
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('lookup',['sensor']))]),ToolTurn('Pocket Sensor costs $19.95 USD.')])
    first=asyncio.run(run(p,'test',records,'Sensor price?',[],ToolMemory()))
    codec=StateCodec('tools',pack=pack_memory,unpack=unpack_memory);id=uuid4()
    token,_=codec.encode(first['memory'],id,'ollama','test',1)
    memory,_,_=codec.decode(token,id,'ollama','test',records)
    assert '19.95' not in json.dumps(pack_memory(memory))
    for e in records:
        if e.id=='sensor':e.product.price=Decimal('25')
    next_provider=Double([ToolTurn('Pocket Sensor costs $25 USD.')])
    second=asyncio.run(run(next_provider,'test',records,'Are you sure?',[],memory))
    assert second['model_calls']==1 and second['prior_tool_calls']==1 and '$25' in second['reply']


def test_model_and_tool_budgets_timeout_and_context_size():
    p=Double([ToolTurn(calls=[call(str(i),'documents',{'query':'help'}) for i in range(5)])])
    result=asyncio.run(run(p,'test',entries(),'Help',[],ToolMemory()))
    assert result['model_calls']==1 and result['tool_calls']==0
    class Slow:
        async def tool_turn(self,*a,**k):await asyncio.sleep(1)
    with pytest.raises(TimeoutError):asyncio.run(run(Slow(),'test',entries(),'Help',[],ToolMemory(),timeout=.001))


def test_internal_tool_failure_is_not_mislabeled_as_invalid_user_arguments():
    with patch('backend.tool_candidate.execute_tool',side_effect=KeyError('PRIVATE internal details')):
        with pytest.raises(ModelError) as error:checked_tool('documents',{'query':'help'},entries())
    assert error.value.diagnostic.category=='internal'
    assert error.value.diagnostic.exception_class=='KeyError'
    assert 'PRIVATE' not in str(error.value)


def test_current_prior_extrema_recompute_full_catalogue_not_previous_winners():
    records=entries()
    initial=Double([ToolTurn(calls=[call('one','catalogue',cat('extrema',extremes=['cheapest','most_expensive']))]),
                    ToolTurn('Everyday Ceramic Set costs $48 AUD. The Weekend Chair costs $289 AUD.')])
    first=asyncio.run(run(initial,'test',records,'Both extremes?',[],ToolMemory()))
    for e in records:
        if e.id=='product-chair':e.product.price=Decimal('40')
    next_provider=Double([ToolTurn('The Weekend Chair costs $40 AUD. Studio Floor Lamp costs $129 AUD.')])
    result=asyncio.run(run(next_provider,'test',records,'Recheck both.',[],first['memory']))
    assert result['evidence'][0]['result']['extrema']=={'cheapest':['product-chair'],'most_expensive':['product-lamp']}
    assert result['mode']=='generated'


def test_strict_tool_schemas_forbid_extra_properties_and_require_all_fields():
    for tool in tool_schemas():
        schema=tool['parameters'];assert tool['strict']
        assert schema['additionalProperties'] is False
        assert set(schema['required'])==set(schema['properties'])


def test_unsourced_product_description_is_withheld():
    records=entries();data=execute_tool('catalogue',cat('lookup',['product-lamp']),records)
    assert final_check('Its base uses solid oak; the warranty lasts five years.',[data],records)=='unsupported_description'


def test_genuine_ambiguity_can_be_clarified_without_business_fact_validation_failure():
    p=Double([ToolTurn(calls=[call('one','catalogue',cat('search',query='router'))]),
              ToolTurn('Do you mean Nova Router or Nova Router Pro?')])
    result=asyncio.run(run(p,'test',entries('electronics'),'What is the router price?',[],ToolMemory()))
    assert result['mode']=='tool_answer' and 'Nova Router Pro' in result['reply']
    assert result['tool_calls']==1


def test_context_budget_recovers_verified_prior_facts_without_model_call():
    from backend.tool_candidate import SavedCall
    memory=ToolMemory(calls=[SavedCall(name='catalogue',arguments=cat('lookup',['sensor']))])
    provider=Double([])
    with patch('backend.tool_candidate.MAX_MODEL_CONTEXT_BYTES',1):
        result=asyncio.run(run(provider,'test',entries('electronics'),'Confirm price.',[],memory))
    assert result['model_calls']==0 and result['mode']=='verified_recovery'
    assert '19.95' in result['reply'] and result['answer_error']=='model_context_budget_exceeded'
