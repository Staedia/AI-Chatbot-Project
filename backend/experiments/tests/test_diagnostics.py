"""Wire-level SDK tests through local mock transports. No real keys or network calls."""
import asyncio
from contextlib import contextmanager
import json
from unittest.mock import patch
import httpx
from openai import AsyncOpenAI, OpenAIError
import pytest
from backend.knowledge import KnowledgeStore
from backend.experiments.schema import Proposal, Draft
from backend.experiments.providers import LiveProvider, ModelError, measurements, ScriptedProvider
from backend.experiments.diagnostics import Failure, exception_failure
from backend.experiments.workflow import Workflow, Conversation
from backend.experiments.evaluate import evaluate, load_cases, summarize
from backend.experiments.diagnose import probe, main


def run(coro):
    return asyncio.run(coro)


def envelope(text='A response.',**updates):
    return {'id':'resp_test','object':'response','created_at':1,'model':'gpt-4.1-mini','status':'completed',
        'output':[{'id':'msg_test','type':'message','role':'assistant','status':'completed',
                   'content':[{'type':'output_text','text':text,'annotations':[]}]}],
        'usage':{'input_tokens':100,'output_tokens':20,'total_tokens':120,'input_tokens_details':{'cached_tokens':5}},**updates}


@contextmanager
def openai_transport(handle):
    # Explicit synthetic credentials, project and transport prevent any real SDK auth/network.
    def factory(**kwargs):
        return AsyncOpenAI(api_key='offline-placeholder',organization='offline-org',project='offline-project',
            base_url='https://provider.test/v1',http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle),trust_env=False),**kwargs)
    with patch('backend.experiments.providers.AsyncOpenAI',side_effect=factory):
        yield


def live():
    return LiveProvider('openai','gpt-4.1-mini',allow_live=True,allow_paid=True)


@pytest.mark.parametrize('schema',[None,Proposal,Draft])
def test_actual_sdk_wire_request_settings_and_response_metadata(schema):
    requests=[]
    def handle(request):
        requests.append((request.method,request.url.path,json.loads(request.content)))
        text=json.dumps({'tasks':[{'kind':'shipping'}]}) if schema is Proposal else json.dumps({'parts':[{'task_index':0,'text':'An answer.'}]}) if schema else 'An answer.'
        return httpx.Response(200,json=envelope(text),headers={'x-request-id':'req_wire'})
    with openai_transport(handle):
        provider=live()
        result=run(provider.structured(provider.model,[{'role':'user','content':'PRIVATE CUSTOMER CONTENT'}],schema)) if schema else run(provider.reply(provider.model,[{'role':'user','content':'PRIVATE CUSTOMER CONTENT'}]))
    method,path,body=requests[0]
    assert len(requests)==1 and (method,path)==('POST','/v1/responses')
    assert body['model']=='gpt-4.1-mini' and body['store'] is False
    assert body['max_output_tokens']==(1600 if schema is Proposal else 512)
    assert set(body)=={'input','model','store','max_output_tokens'} | ({'text'} if schema else set())
    if schema:
        fmt=body['text']['format']
        assert fmt['name']==schema.__name__ and fmt['strict'] is True and fmt['type']=='json_schema'
        def inspect(node):
            if isinstance(node,dict):
                if node.get('type')=='object':
                    assert node['additionalProperties'] is False
                    assert set(node['required'])==set(node['properties'])
                for value in node.values(): inspect(value)
            elif isinstance(node,list):
                for value in node: inspect(value)
        inspect(fmt['schema'])
        assert isinstance(result,schema)
    call=provider.calls[0]
    assert call.http_status==200 and call.request_id=='req_wire'
    assert call.input_tokens==100 and call.output_tokens==20 and call.cached_input_tokens==5
    assert 'PRIVATE CUSTOMER CONTENT' not in json.dumps(measurements(provider.calls))
    assert 'offline-placeholder' not in json.dumps(measurements(provider.calls))


@pytest.mark.parametrize('status,code,param,exception_class',[
    (400,'unsupported_parameter','max_output_tokens','BadRequestError'),
    (400,'invalid_json_schema','text.format.schema','BadRequestError'),
    (401,'invalid_api_key',None,'AuthenticationError'),
    (404,'model_not_found','model','NotFoundError'),
    (429,'insufficient_quota',None,'RateLimitError'),
    (500,'server_error',None,'InternalServerError'),
])
def test_http_failure_keeps_safe_native_metadata(status,code,param,exception_class):
    def handle(request):
        return httpx.Response(status,json={'error':{'message':'sk-proj-PRIVATE AUTH AND CUSTOMER CONTENT',
            'code':code,'param':param,'type':'invalid_request_error'}},headers={'x-request-id':'req_http_failure','Authorization':'DO NOT RECORD'})
    with openai_transport(handle):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[{'role':'user','content':'PRIVATE CUSTOMER INPUT'}]))
    diagnostic=caught.value.diagnostic
    assert diagnostic.category=='provider_http'
    assert diagnostic.exception_class==exception_class and diagnostic.http_status==status
    assert diagnostic.provider_code==code and diagnostic.parameter==param and diagnostic.request_id=='req_http_failure'
    serialized=json.dumps(measurements(provider.calls))
    assert all(value not in serialized for value in ['PRIVATE AUTH','PRIVATE CUSTOMER','DO NOT RECORD','Authorization'])
    assert provider.calls[0].failed and provider.calls[0].input_tokens is None


@pytest.mark.parametrize('error,category',[(httpx.ConnectError,'transport'),(httpx.ReadTimeout,'timeout')])
def test_transport_timeout_are_distinct_from_model_output(error,category):
    def handle(request):
        raise error('PRIVATE URL credentials and payload',request=request)
    with openai_transport(handle):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.structured(provider.model,[],Proposal))
    failure=caught.value.diagnostic
    assert failure.category==category and failure.http_status is None
    assert failure.exception_class in {'APIConnectionError','APITimeoutError'}
    assert failure.cause_class in {'ConnectError','ReadTimeout'}
    assert 'PRIVATE' not in json.dumps(failure.data())


def test_client_setup_error_does_not_expose_missing_key_message():
    with patch('backend.experiments.providers.AsyncOpenAI',side_effect=OpenAIError('SECRET ENVIRONMENT CONTENT')):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[]))
    assert caught.value.diagnostic.category=='configuration'
    assert caught.value.diagnostic.exception_class=='OpenAIError'
    assert 'SECRET' not in json.dumps(measurements(provider.calls))


def test_client_side_structured_request_configuration_failure_never_reaches_transport():
    requests=[]
    def handle(request):
        requests.append(request)
        raise AssertionError('Unsupported schema must not be sent')
    with openai_transport(handle):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.structured(provider.model,[],dict))
    assert requests==[] and caught.value.diagnostic.category=='configuration'
    assert caught.value.diagnostic.http_status is None
    assert caught.value.diagnostic.code=='invalid_client_request'


@pytest.mark.parametrize('text,category',[
    ('not JSON','invalid_model_output'),
    ('{"tasks":[{"kind":"grant_refund"}]}','schema_validation'),
    ('{"tasks":[],"sk-proj-PRIVATE":"PRIVATE VALUE"}','schema_validation'),
])
def test_post_response_parsing_failure_preserves_usage_and_hides_validation_inputs(text,category):
    with openai_transport(lambda request:httpx.Response(200,json=envelope(text),headers={'x-request-id':'req_parse_failure'})):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.structured(provider.model,[],Proposal))
    diagnostic=caught.value.diagnostic
    assert diagnostic.category==category and diagnostic.exception_class=='ValidationError'
    assert diagnostic.http_status==200 and diagnostic.request_id=='req_parse_failure'
    assert provider.calls[0].input_tokens==100 and provider.calls[0].output_tokens==20
    assert diagnostic.validation_issues
    serialized=json.dumps(measurements(provider.calls))
    assert 'PRIVATE' not in serialized and 'grant_refund' not in serialized


@pytest.mark.parametrize('updates,category',[
    ({'status':'incomplete','incomplete_details':{'reason':'max_output_tokens'}},'incomplete_output'),
    ({'output':[{'type':'message','content':[{'type':'refusal','refusal':'PRIVATE REFUSAL TEXT'}]}]},'refusal'),
    ({'status':'failed','error':{'code':'server_error','message':'PRIVATE'}},'provider_response'),
])
def test_refusal_incomplete_and_failed_response_are_separate(updates,category):
    with openai_transport(lambda request:httpx.Response(200,json=envelope(**updates),headers={'x-request-id':'req_output'})):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.structured(provider.model,[],Proposal))
    assert caught.value.diagnostic.category==category
    assert provider.calls[0].input_tokens==100
    if category=='incomplete_output':
        assert caught.value.diagnostic.output_reason=='max_output_tokens'
        assert caught.value.diagnostic.parameter=='max_output_tokens'
    assert 'PRIVATE' not in json.dumps(measurements(provider.calls))


def test_non_json_http_envelope_is_provider_protocol_failure():
    with openai_transport(lambda request:httpx.Response(200,text='<html>PRIVATE proxy response</html>',headers={'x-request-id':'req_proxy'})):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.structured(provider.model,[],Proposal))
    assert caught.value.diagnostic.category=='provider_response'
    assert caught.value.diagnostic.exception_class=='JSONDecodeError'
    assert caught.value.diagnostic.http_status==200 and provider.calls[0].input_tokens is None


def test_metadata_fields_are_untrusted_and_redacted_independently():
    request=httpx.Request('POST','https://provider.test')
    from openai import BadRequestError
    exc=BadRequestError('PRIVATE',response=httpx.Response(400,request=request,headers={'x-request-id':'sk-proj-PRIVATE'}),
        body={'code':'sk-proj-PRIVATE','param':'input.customerPRIVATE'})
    failure=exception_failure(exc,'provider_request')
    assert failure.provider_code is None and failure.parameter is None and failure.request_id is None
    assert 'PRIVATE' not in json.dumps(failure.data())


@pytest.mark.parametrize('arm',['baseline','graph','plain'])
def test_failed_api_requests_remain_visible_without_polluting_quality_scores(arm):
    requests=[]
    def handle(request):
        requests.append(request)
        return httpx.Response(400,json={'error':{'code':'unsupported_parameter','param':'store','message':'PRIVATE'}},headers={'x-request-id':'req_no_quality'})
    case=next(c for c in load_cases('development') if c['id']=='shipping-attribute-swap')
    with openai_transport(handle):
        rows=run(evaluate([case],live=True,allow_paid=True,arms=[arm]))
    assert len(requests)==1 # no answer-repair attempt on an HTTP rejection
    row=rows[0]
    assert row['mode']=='provider_error' and row['correct'] is None
    assert not row['answer_quality_evaluable'] and not row['end_to_end_success']
    assert row['diagnostics'][0]['provider_code']=='unsupported_parameter'
    summary=summarize(rows)[0]
    assert summary['end_to_end_failed_turns']==1 and summary['operational_failure_turns']==1
    assert summary['correctness_rate'] is None and summary['interpretation_error_rate'] is None
    assert summary['answer_quality_turns']==0 and summary['interpretation_validation_turns']==0


def test_valid_schema_but_unexecutable_plan_is_a_genuine_interpretation_failure():
    case=next(c for c in load_cases('development') if c['id']=='shipping-attribute-swap')
    plan={'tasks':[{'kind':'price','entity_ids':['unknown-product']} ]}
    with openai_transport(lambda request:httpx.Response(200,json=envelope(json.dumps(plan)),headers={'x-request-id':'req_bad_plan'})):
        rows=run(evaluate([case],live=True,allow_paid=True,arms=['graph']))
    row=rows[0]
    assert row['mode']=='interpretation_error' and row['calls'][0]['failed'] is False
    assert row['diagnostics'][0]['category']=='interpretation'
    assert row['diagnostics'][0]['request_id']=='req_bad_plan' and row['diagnostics'][0]['http_status']==200
    summary=summarize(rows)[0]
    assert summary['operational_failure_turns']==0 and summary['interpretation_validation_turns']==1
    assert summary['interpretation_validation_failure_rate']==1 and summary['correctness_rate'] is None


def test_saved_v1_unknown_failures_do_not_become_model_quality_failures():
    rows=[{'arm':arm,'split':'development','mode':mode,'calls':[{'failed':True}],
           'correct':False,'clarification':True,'unsupported_claim_flags':[],'model_calls':1,'latency_ms':1,'estimated_api_cost_usd':None}
          for arm,mode in [('baseline','provider_error'),('graph','interpretation_error')]]
    for summary in summarize(rows):
        assert summary['correctness_rate'] is None and summary['interpretation_error_rate'] is None
        assert summary['end_to_end_failed_turns']==1 and summary['failure_categories']=={'unclassified_call_failure':1}
        assert summary['unclassified_failure_turns']==1 and summary['operational_failure_turns']==0


@pytest.mark.parametrize('stage',['compose','interpret'])
def test_diagnostic_probe_makes_one_request_and_serializes_no_content(stage):
    requests=[]
    def handle(request):
        requests.append(request)
        return httpx.Response(400,json={'error':{'code':'invalid_api_key','message':'Request rejected; input: PRIVATE QUESTION'}},headers={'x-request-id':'req_probe'})
    with openai_transport(handle):
        result=run(probe(live(),'gpt-4.1-mini',stage,'PRIVATE QUESTION',KnowledgeStore()))
    assert len(requests)==1 and result['model_calls']==1
    assert not result['request_completed'] and result['quality_evaluation'] is False
    assert 'PRIVATE' not in json.dumps(result)


def test_diagnostic_cli_requires_paid_opt_in_before_sdk_construction():
    with patch('backend.experiments.providers.AsyncOpenAI') as sdk:
        with pytest.raises(SystemExit) as exc:
            main(['--live','--stage','compose'])
    assert exc.value.code==2
    sdk.assert_not_called()


@pytest.mark.parametrize('kind,category',[
    ('http','provider_http'),('transport','transport'),('invalid_json','invalid_model_output'),
    ('schema','schema_validation'),('envelope','provider_response'),('length','incomplete_output'),
])
def test_ollama_wire_failures_are_classified_without_message_or_request_leaks(monkeypatch,kind,category):
    monkeypatch.setenv('OLLAMA_MODELS','offline-model')
    captured=[]
    def handle(request):
        if request.url.path=='/api/tags':
            return httpx.Response(200,json={'models':[{'name':'offline-model'}]})
        captured.append(json.loads(request.content))
        if kind=='http':
            return httpx.Response(404,json={'error':{'code':'model_not_found','param':'model','message':'Model unavailable; input: PRIVATE QUESTION'}},headers={'x-request-id':'req_ollama'})
        if kind=='transport':
            raise httpx.ConnectError('PRIVATE transport detail',request=request)
        if kind=='envelope':
            data={'private':'PRIVATE'}
        else:
            text='not json' if kind=='invalid_json' else '{"tasks":[{"kind":"approve_refund"}]}'
            data={'message':{'content':text},'prompt_eval_count':10,'eval_count':2,'done_reason':'length' if kind=='length' else 'stop'}
        return httpx.Response(200,json=data,headers={'x-request-id':'req_ollama'})
    original=httpx.AsyncClient
    with patch('backend.experiments.providers.httpx.AsyncClient',side_effect=lambda **kw:original(transport=httpx.MockTransport(handle),**kw)):
        provider=LiveProvider('ollama','offline-model',allow_live=True)
        with pytest.raises(ModelError) as caught:
            run(provider.structured('offline-model',[{'role':'user','content':'PRIVATE QUESTION'}],Proposal))
    failure=caught.value.diagnostic
    assert failure.category==category
    assert 'PRIVATE' not in json.dumps(measurements(provider.calls))
    assert len(captured)==1 and captured[0]['format']==Proposal.model_json_schema()
    assert captured[0]['options']=={'num_predict':1600,'temperature':0}
    assert captured[0]['stream'] is False and captured[0]['think'] is False
    if kind=='http':
        assert failure.http_status==404 and failure.provider_code=='model_not_found'
        assert failure.request_id=='req_ollama' and failure.parameter=='model'
    if kind in {'invalid_json','schema','length'}:
        assert provider.calls[0].input_tokens==10
    if kind=='length':
        assert failure.output_reason=='length' and failure.parameter=='options.num_predict'


def test_custom_endpoint_credentials_or_paths_never_enter_request_diagnostics():
    def factory(**kw):
        return AsyncOpenAI(api_key='offline-placeholder',organization='offline',project='offline',
            base_url='https://provider.test/PRIVATE-TENANT/',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda request:httpx.Response(400,json={'error':{'code':'invalid_request_error'}}))),**kw)
    with patch('backend.experiments.providers.AsyncOpenAI',side_effect=factory):
        provider=live()
        with pytest.raises(ModelError):
            run(provider.reply(provider.model,[]))
    assert provider.calls[0].request['target']=='custom_endpoint'
    assert provider.calls[0].request['endpoint']=='custom_endpoint_path'
    assert 'PRIVATE' not in json.dumps(measurements(provider.calls))


def test_failures_after_interpretation_do_not_erase_successful_plan_validation():
    requests=[]
    def handle(request):
        requests.append(request)
        if len(requests)==1:
            return httpx.Response(200,json=envelope('{"tasks":[{"kind":"shipping"}]}'))
        return httpx.Response(500,json={'error':{'code':'server_error','message':'PRIVATE'}})
    case=next(c for c in load_cases('development') if c['id']=='shipping-attribute-swap')
    with openai_transport(handle):
        rows=run(evaluate([case],live=True,allow_paid=True,arms=['graph']))
    assert len(requests)==2
    summary=summarize(rows)[0]
    assert summary['end_to_end_failed_turns']==1 and summary['correctness_rate'] is None
    assert summary['interpretation_validation_turns']==1 and summary['interpretation_validation_failure_rate']==0


@pytest.mark.parametrize('missing',[True,False])
def test_missing_or_invalid_merchant_data_is_not_a_provider_or_quality_failure(tmp_path,missing):
    target=tmp_path/'knowledge.json'
    if not missing:
        target.write_text('{INVALID PRIVATE MERCHANT CONTENT',encoding='utf-8')
    case=next(c for c in load_cases('development') if c['id']=='shipping-attribute-swap')
    with patch('backend.experiments.evaluate.DEFAULT_PATH',target):
        rows=run(evaluate([case],arms=['baseline','graph']))
    for row in rows:
        assert row['mode']=='data_error' and row['model_calls']==0 and row['correct'] is None
        assert row['diagnostics'][0]['category']=='data'
        assert 'PRIVATE' not in json.dumps(row['diagnostics'])
    assert all(r['correctness_rate'] is None for r in summarize(rows))
