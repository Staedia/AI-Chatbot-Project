"""Scoped HTTP-400 extraction and widget/experiment request-parity regressions."""
import ast
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from openai import AsyncOpenAI, BadRequestError
import pytest
from backend.experiments.diagnostics import exception_failure
from backend.experiments.providers import LiveProvider, ModelError, measurements
from backend.experiments.tests.test_diagnostics import openai_transport, live, envelope


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize('body,message',[
    ({'error':{'message':'Request rejected: expected a JSON object.','type':'invalid_request_error','code':None,'param':None}},'Request rejected: expected a JSON object.'),
    ({'error':'Bad Request: request could not be parsed.'},'Bad Request: request could not be parsed.'),
    ({'error':'Bad Request','message':'Request body JSON is invalid.'},'Request body JSON is invalid.'),
    ({'message':'Unsupported input structure.','code':None},'Unsupported input structure.'),
    ({'error':{'message':'Invalid input: expected an array of messages.'}},'Invalid input: expected an array of messages.'),
    ({'error':{'message':"Unsupported header: 'x-stainless-raw-response'."}},"Unsupported header: 'x-stainless-raw-response'."),
])
def test_message_only_400_is_useful_even_without_code_parameter_or_request_id(body,message):
    with openai_transport(lambda request:httpx.Response(400,json=body)):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[{'role':'user','content':'A synthetic customer question.'}]))
    failure=caught.value.diagnostic
    assert failure.http_status==400 and failure.exception_class=='BadRequestError'
    assert failure.provider_code is None and failure.parameter is None and failure.request_id is None
    assert failure.provider_message==message


def test_nested_body_fields_are_fallbacks_when_sdk_attributes_are_empty():
    request=httpx.Request('POST','https://provider.test/v1/responses')
    body={'error':{'message':'Unsupported parameter: "max_output_tokens".','code':'unsupported_parameter',
                   'type':'invalid_request_error','param':'max_output_tokens','request_id':'req_body'}}
    exc=BadRequestError('SDK wrapper must not be dumped',response=httpx.Response(400,request=request,json=body),body=body)
    failure=exception_failure(exc,'provider_request')
    assert failure.provider_code=='unsupported_parameter' and failure.parameter=='max_output_tokens'
    assert failure.request_id=='req_body' and failure.provider_type=='invalid_request_error'
    assert 'max_output_tokens' in failure.provider_message


def test_sanitizer_redacts_echoed_prompt_credentials_and_sensitive_strings():
    question='My private order is confidential; please look up customer information.'
    message=('Unsupported parameter: "max_output_tokens". API key provided: sk-proj-DO-NOT-LOG. '
             'Email person@example.test; Authorization: Bearer abcdefghijklmnopqrstuvwxyz. '
             'input: '+question+' request body: {"messages": ["DO NOT DUMP"]}')
    with openai_transport(lambda request:httpx.Response(400,json={'error':{'message':message}})):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[{'role':'user','content':question}]))
    failure=caught.value.diagnostic
    assert 'Unsupported parameter' in failure.provider_message and 'max_output_tokens' in failure.provider_message
    serialized=json.dumps(measurements(provider.calls))
    for private in ['DO-NOT-LOG','person@example.test','abcdefghijklmnopqrstuvwxyz','My private order','DO NOT DUMP']:
        assert private not in serialized
    assert failure.provider_message_redacted


def test_message_is_bounded_and_truncation_is_visible():
    with openai_transport(lambda request:httpx.Response(400,json={'error':{'message':'Input exceeds limit. '+'x'*20000}})):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[]))
    failure=caught.value.diagnostic
    assert len(failure.provider_message)<=512 and failure.provider_message_truncated


def test_header_values_and_embedded_request_objects_are_not_retained():
    from backend.experiments.diagnostics import sanitize_provider_message
    value='Request rejected. Basic ZmFrZS1zZWNyZXQ=\nCookie: session=DO-NOT-RECORD\n{"messages": [{"content":"DO-NOT-DUMP"}]}'
    message,redacted,_=sanitize_provider_message(value)
    assert 'Request rejected' in message and redacted
    assert all(private not in message for private in ['ZmFrZS1zZWNyZXQ','DO-NOT-RECORD','DO-NOT-DUMP'])


def test_opaque_metadata_redaction_is_reported_instead_of_silently_becoming_null():
    request=httpx.Request('POST','https://provider.test/v1/responses')
    body={'message':'Bad Request.','code':'sk-proj-DO-NOT-LOG','param':'input.private_value'}
    exc=BadRequestError('ignored',response=httpx.Response(400,request=request,headers={'x-request-id':'unrecognized-id'}),body=body)
    failure=exception_failure(exc,'provider_request')
    assert set(failure.metadata_redacted_fields)=={'provider_code','parameter','request_id'}
    assert failure.provider_message=='Bad Request.' and 'DO-NOT-LOG' not in json.dumps(failure.data())


def test_plain_text_400_without_json_has_a_sanitized_message():
    with openai_transport(lambda request:httpx.Response(400,text='Bad Request: content type must be application/json.')):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[]))
    assert 'content type' in caught.value.diagnostic.provider_message


def test_html_gateway_rejection_keeps_explanation_without_debug_blocks():
    text='<html><title>400 Bad Request</title><p>The request body must be JSON.</p><pre>Authorization: Bearer DO-NOT-LOG</pre></html>'
    with openai_transport(lambda request:httpx.Response(400,text=text)):
        provider=live()
        with pytest.raises(ModelError) as caught:
            run(provider.reply(provider.model,[]))
    message=caught.value.diagnostic.provider_message
    assert 'must be JSON' in message and 'DO-NOT-LOG' not in message


def test_widget_and_experimental_composition_serialize_the_same_body():
    # Load only the trusted adapter class, avoiding app.py's global Settings/.env load.
    tree=ast.parse(Path('backend/app.py').read_text(encoding='utf-8'))
    node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='OpenAIProvider')
    captured=[]
    configurations=[]
    def handle(request):
        captured.append({'method':request.method,'path':request.url.path,'body':json.loads(request.content),
                         'raw_response_marker':request.headers.get('x-stainless-raw-response')})
        return httpx.Response(200,json=envelope('A supported reply.'))
    def factory(**kwargs):
        configurations.append({'explicit_api_key':'api_key' in kwargs,'timeout':kwargs['timeout'],'max_retries':kwargs['max_retries']})
        kwargs.setdefault('api_key','offline-placeholder')
        return AsyncOpenAI(base_url='https://provider.test/v1',organization='offline',project='offline',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle),trust_env=False),**kwargs)
    namespace={'AsyncOpenAI':factory,'Settings':object,'ProviderFailure':RuntimeError}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'widget-adapter-test','exec'),namespace)
    settings=SimpleNamespace(openai_api_key='offline-placeholder',request_timeout_seconds=90)
    messages=[{'role':'system','content':'Read-only application rules.'},{'role':'user','content':'Synthetic question.'}]
    assert run(namespace['OpenAIProvider'](settings).reply('gpt-4.1-mini',messages))=='A supported reply.'
    with patch('backend.experiments.providers.AsyncOpenAI',side_effect=factory):
        assert run(live().reply('gpt-4.1-mini',messages))=='A supported reply.'
    assert captured[0]['body']==captured[1]['body']
    assert captured[0]['method']==captured[1]['method']=='POST'
    assert captured[0]['path']==captured[1]['path']=='/v1/responses'
    # This is SDK raw-response control, not a body/model/endpoint difference.
    assert captured[0]['raw_response_marker'] is None
    assert captured[1]['raw_response_marker']=='true'
    assert configurations==[{'explicit_api_key':True,'timeout':90,'max_retries':0},
                            {'explicit_api_key':False,'timeout':90,'max_retries':0}]
