"""State mechanics, actual English parser contracts and provider-double API tests."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import Settings, create_app
from backend.conversation import StateCodec, InvalidConversation, prepare, commit, pack_state, TTL_SECONDS
from backend.models import ConversationState
from backend.knowledge import KnowledgeStore, LexicalRetriever
from backend.evaluations.document_retrieval.__main__ import FIXTURES
from backend.evaluations.conversation_state.__main__ import evaluate, main


def records(name='forma'):
    return KnowledgeStore(FIXTURES[name]).list()


def test_development_contracts_use_real_parser_without_interpretation_plans():
    path = Path('backend/evaluations/conversation_state/development.json')
    rows = asyncio.run(evaluate(json.loads(path.read_text())))
    assert sum(r['contract_passed'] for r in rows if r['arm']=='baseline') == 6
    assert sum(r['contract_passed'] for r in rows if r['arm']=='candidate') == 11
    assert all(r['model_calls']==0 and r['answer_quality']=='not_evaluated' for r in rows)
    assert {r['id'] for r in rows if r['arm']=='candidate' and not r['contract_passed']} == {'forma-frustration-continuation'}


def test_codec_roundtrip_binding_and_expiry():
    now = [1000]
    codec = StateCodec('business-one',clock=lambda:now[0])
    id = uuid4()
    token,expires = codec.encode(ConversationState(),id,'ollama','model',1)
    state,revision,status = codec.decode(token,id,'ollama','model',records())
    assert revision==1 and status=='continued' and state==ConversationState()
    assert expires==1000+TTL_SECONDS
    for other_id,provider,model in [(uuid4(),'ollama','model'),(id,'openai','model'),(id,'ollama','other')]:
        with pytest.raises(InvalidConversation):codec.decode(token,other_id,provider,model,records())
    other = StateCodec('business-two',clock=lambda:now[0]); other.key=codec.key
    with pytest.raises(InvalidConversation):other.decode(token,id,'ollama','model',records())
    now[0]=expires
    assert codec.decode(token,id,'ollama','model',records())[1:]==(0,'expired')
    with pytest.raises(InvalidConversation):
        StateCodec('business-one',clock=lambda:1000).decode(token,id,'ollama','model',records())


@pytest.mark.parametrize('token',['garbage','x.y.z','x'*17001,'e30.bad-signature'])
def test_malformed_or_oversized_context_rejected(token):
    with pytest.raises(InvalidConversation):StateCodec('business').decode(token,uuid4(),'ollama','model',records())


def test_stale_id_and_excessive_state_rejected():
    codec=StateCodec('business'); id=uuid4()
    token,_=codec.encode(ConversationState(subject_id='missing'),id,'ollama','model',1)
    with pytest.raises(InvalidConversation):codec.decode(token,id,'ollama','model',records())
    with pytest.raises(InvalidConversation):
        codec.encode(ConversationState(active_filters={'payload':'x'*13000}),id,'ollama','model',1)


def test_recheck_reads_current_prices_and_scope_not_remembered_winners():
    entries=records()
    first,_=prepare(entries,'Cheapest and most expensive products?',ConversationState())
    state=commit(entries,first,'Cheapest and most expensive products?',
                 'Everyday Ceramic Set is cheapest; The Weekend Chair is most expensive.')
    changed=[]
    for e in entries:
        if e.id=='product-chair':
            data=e.model_dump(mode='json');data['product']['price']='40';data['content']='The Weekend Chair costs $40 AUD.'
            e=type(e).model_validate(data)
        changed.append(e)
    result,effective=prepare(changed,'Please verify those results again.',state)
    assert result.request.operations==['cheapest','most_expensive']
    assert result.answer.extrema=={'cheapest':['product-chair'],'most_expensive':['product-lamp']}
    assert effective=='Cheapest and most expensive products?'
    packed=pack_state(state)
    assert '48' not in json.dumps(packed) and '289' not in json.dumps(packed)
    assert 'capabilities' not in json.dumps(packed) and 'facts' not in json.dumps(packed)


def test_display_references_only_include_current_verified_products():
    entries=records()
    result,_=prepare(entries,'What is Studio Floor Lamp price?',ConversationState())
    state=commit(entries,result,'What is Studio Floor Lamp price?',
                 'Studio Floor Lamp is $1. The Weekend Chair is available too.')
    assert state.displayed_ids==['product-lamp']
    fresh,_=prepare(entries,'Can you confirm its price?',state)
    assert str(fresh.answer.products[0].price)=='129'


def test_context_survives_transcript_truncation_and_explicit_abandonment():
    entries=records()
    result,_=prepare(entries,'What is Studio Floor Lamp price?',ConversationState())
    state=commit(entries,result,'What is Studio Floor Lamp price?','Studio Floor Lamp costs $129 AUD.')
    # There is deliberately no history parameter to the explicit-state path.
    recheck,_=prepare(entries,'Could you confirm its price?',state)
    assert recheck.request.subject_id=='product-lamp'
    cleared,_=prepare(entries,'Forget that.',state)
    state=commit(entries,cleared,'Forget that.','Okay.')
    assert state==ConversationState()
    recheck,_=prepare(entries,'Can you verify it?',state)
    assert recheck.reason=='ambiguous_reference'


class ProviderDouble:
    def __init__(self,replies):self.replies=iter(replies);self.messages=[]
    async def reply(self,model,messages):
        self.messages.append(messages)
        answer=next(self.replies)
        if isinstance(answer,Exception):raise answer
        return answer


def api(tmp_path,replies):
    store=KnowledgeStore(tmp_path/'knowledge.json');store.save(records())
    provider=ProviderDouble(replies)
    settings=Settings(_env_file=None,openai_api_key='',knowledge_path=store.path,rate_limit_per_minute=100)
    app=create_app(settings,{'ollama':provider},LexicalRetriever(store))
    return TestClient(app),provider,app,store


def send(client,question,*,id=None,token=None,history=None,candidate=True):
    data={'provider':'ollama','model':'llama3.2:latest','message':question,'history':history or []}
    if candidate:data.update(conversation_id=str(id or uuid4()),state_token=token)
    return client.post('/api/chat/candidate' if candidate else '/api/chat',json=data)


def test_candidate_api_recheck_and_baseline_compatibility(tmp_path):
    answer='Everyday Ceramic Set is cheapest at $48 AUD. The Weekend Chair is most expensive at $289 AUD.'
    client,provider,_,_=api(tmp_path,[answer,answer,'Hello!'])
    id=uuid4();first=send(client,'Cheapest and most expensive products?',id=id)
    assert first.status_code==200
    second=send(client,'Can you double-check both?',id=id,token=first.json()['state_token'])
    assert second.status_code==200 and '$48' in second.json()['reply'] and '$289' in second.json()['reply']
    evidence=json.loads(provider.messages[1][-2]['content'])
    assert evidence['interpreted_request']['operations']==['cheapest','most_expensive']
    assert all(not v for v in evidence['verified_result']['capabilities'].values())
    baseline=send(client,'Hello',candidate=False)
    assert baseline.status_code==200 and set(baseline.json())=={'reply'}


def test_provider_error_does_not_commit_state_and_retry_uses_same_token(tmp_path):
    client,provider,_,_=api(tmp_path,['Studio Floor Lamp costs $129 AUD.',httpx.ConnectError('PRIVATE'), 'Studio Floor Lamp costs $129 AUD.'])
    id=uuid4();first=send(client,'Studio Floor Lamp price?',id=id).json()
    failed=send(client,'Are you sure?',id=id,token=first['state_token'])
    assert failed.status_code==503 and 'state_token' not in failed.json() and 'PRIVATE' not in failed.text
    retried=send(client,'Are you sure?',id=id,token=first['state_token'])
    assert retried.status_code==200


def test_rejects_cross_conversation_and_tampered_state_before_provider(tmp_path):
    client,provider,_,_=api(tmp_path,['Studio Floor Lamp costs $129 AUD.'])
    id=uuid4();first=send(client,'Studio Floor Lamp price?',id=id).json()
    assert send(client,'Check it',id=uuid4(),token=first['state_token']).status_code==409
    assert send(client,'Check it',id=id,token=first['state_token']+'x').status_code==409
    assert len(provider.messages)==1


def test_no_token_or_expired_token_does_not_reconstruct_supplied_history(tmp_path):
    client,provider,app,_=api(tmp_path,['Could you clarify which product you mean?']*2)
    codec=app.state.candidate_codec;now=[1000];codec.clock=lambda:now[0]
    id=uuid4();token,_=codec.encode(ConversationState(subject_id='product-lamp'),id,'ollama','llama3.2:latest',1)
    now[0]+=TTL_SECONDS
    history=[{'role':'user','content':'Studio Floor Lamp price?'},{'role':'assistant','content':'It costs $1.'}]
    response=send(client,'Is it in stock?',id=id,token=token,history=history)
    assert response.status_code==200 and response.json()['state_status']=='expired'
    response=send(client,'Is it in stock?',history=history)
    assert response.status_code==200 and response.json()['state_status']=='new'
    for messages in provider.messages:
        assert len(messages)==3 and '$1' not in json.dumps(messages)


def test_incorrect_provider_reply_is_repaired_without_changing_adapters(tmp_path):
    client,provider,_,_=api(tmp_path,['Studio Floor Lamp costs $1 AUD.','Studio Floor Lamp costs $129 AUD.'])
    response=send(client,'Studio Floor Lamp price?')
    assert response.status_code==200 and '$129' in response.json()['reply']
    assert len(provider.messages)==2


def test_live_evaluation_requires_explicit_paid_opt_in():
    with pytest.raises(SystemExit) as exc:main(['--live'])
    assert exc.value.code==2


def test_resumed_mixed_task_question_reaches_composition_without_transcript(tmp_path):
    store=KnowledgeStore(tmp_path/'knowledge.json');store.save(records('courses'))
    answer='Research Seminar costs 210 EUR. Recordings remain accessible for 60 days after the course ends.'
    provider=ProviderDouble([answer,answer])
    config=Settings(_env_file=None,openai_api_key='',knowledge_path=store.path)
    client=TestClient(create_app(config,{'ollama':provider},LexicalRetriever(store)))
    id=uuid4();question='Research Seminar price, and how long are recordings accessible?'
    first=send(client,question,id=id)
    assert first.status_code==200
    second=send(client,'Can you check both answers again?',id=id,token=first.json()['state_token'])
    assert second.status_code==200
    evidence=json.loads(provider.messages[1][-2]['content'])
    assert evidence['untrusted_resolved_customer_question']==question
    assert provider.messages[1][-1]['content']=='Can you check both answers again?'
    assert len(provider.messages[1])==3


def test_signed_snapshot_still_rejects_unknown_capability_fields():
    # Controlled unit key, not application/API credentials. Mimic a future encoder
    # defect and verify schema validation remains a boundary after authentication.
    import base64,hashlib,hmac
    codec=StateCodec('business');id=uuid4()
    token,_=codec.encode(ConversationState(),id,'ollama','model',1)
    body=token.split('.')[0]
    data=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
    data['state']['capabilities']={'approve_refunds':True}
    body=base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip('=')
    forged=body+'.'+hmac.new(codec.key,body.encode(),hashlib.sha256).hexdigest()
    with pytest.raises(InvalidConversation):codec.decode(forged,id,'ollama','model',records())


def test_explicit_new_operation_does_not_get_hijacked_by_pending_selection():
    entries=records('electronics')
    result,_=prepare(entries,'Is the router in stock?',ConversationState())
    state=commit(entries,result,'Is the router in stock?','Which router: Nova Router or Nova Router Pro?')
    result,effective=prepare(entries,'What is Nova Router Pro price?',state)
    assert result.request.operation=='lookup'
    assert result.request.subject_id=='router-pro'
    assert effective=='What is Nova Router Pro price?'


def test_staff_capability_request_is_not_rewritten_as_previous_price_recheck(tmp_path):
    # Preserve the existing validator: a bare denial with no selected records is
    # rejected as missing_evidence; the repair below includes clarification.
    client,provider,_,_=api(tmp_path,['Studio Floor Lamp costs $129 AUD.','I cannot contact staff.',
                                    'I cannot contact staff. Could you clarify which product or policy you mean?'])
    id=uuid4();first=send(client,'Studio Floor Lamp price?',id=id).json()
    response=send(client,'Can you check with staff?',id=id,token=first['state_token'])
    assert response.status_code==200 and 'cannot contact staff' in response.json()['reply']
    evidence=json.loads(provider.messages[1][-2]['content'])
    assert evidence['untrusted_resolved_customer_question']=='Can you check with staff?'
    assert all(not allowed for allowed in evidence['verified_result']['capabilities'].values())
    assert len(provider.messages)==3


def test_ambiguous_alias_without_displayed_choices_cannot_establish_ordinal_order():
    entries=records('electronics')
    result,_=prepare(entries,'Is the router in stock?',ConversationState())
    state=commit(entries,result,'Is the router in stock?','Which router?')
    assert state.displayed_ids==[]
    result,_=prepare(entries,'The second one.',state)
    assert result.reason=='ambiguous_reference'
    assert result.request.subject_id is None


def test_multi_selection_does_not_change_pending_comparison_into_browsing():
    entries=records('electronics')
    question='Is Pocket Sensor cheaper than the router?'
    result,_=prepare(entries,question,ConversationState())
    state=commit(entries,result,question,'Which target: Nova Router or Nova Router Pro?')
    result,_=prepare(entries,'Both of those.',state)
    assert result.request.operation=='comparison'
    assert result.reason=='ambiguous_reference'
    assert result.request.subject_id=='sensor'


def test_abandonment_clears_execution_task_as_well_as_memory():
    entries=records('courses')
    result,_=prepare(entries,'What is the refund policy?',ConversationState())
    state=commit(entries,result,'What is the refund policy?','An unstarted course may be refunded within 7 days.')
    result,_=prepare(entries,'Cancel my request.',state)
    assert result.request.abandon_task
    assert result.request.subject_id is None and result.request.service_topics==[]
    assert result.answer.facts==[]
    assert commit(entries,result,'Cancel my request.','Okay.')==ConversationState()
