"""Actual SDK/HTTP request serialization with mocked transport, not live support proof."""
import asyncio
import json
from unittest.mock import patch
import httpx
from openai import AsyncOpenAI
import pytest
from backend.tool_protocol import ToolAdapter
from backend.business_tools import tool_schemas
from backend.provider_diagnostics import ModelError


def envelope(output):
    return {'id':'resp_unit','object':'response','created_at':1,'model':'gpt-4.1-mini','status':'completed',
            'output':output,'usage':{'input_tokens':10,'output_tokens':5,'total_tokens':15,'input_tokens_details':{'cached_tokens':2}}}


def test_openai_native_ids_results_strict_schema_and_final_text():
    captured=[]
    def handle(request):
        body=json.loads(request.content);captured.append(body)
        if len(captured)==1:
            output=[{'type':'function_call','id':'fc_unit','call_id':'call_unit','name':'documents','arguments':'{"query":"help","document_ids":[]}'}]
        else:
            output=[{'type':'message','id':'msg_unit','role':'assistant','status':'completed','content':[{'type':'output_text','text':'A supported answer.','annotations':[]}]}]
        return httpx.Response(200,json=envelope(output),headers={'x-request-id':'req_unit'})
    def factory(**kwargs):
        return AsyncOpenAI(base_url='https://unit.test/v1',organization='unit',project='unit',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle),trust_env=False),**kwargs)
    async def scenario():
        adapter=ToolAdapter('openai',api_key='offline-placeholder')
        with patch('backend.tool_protocol.AsyncOpenAI',side_effect=factory):
            first=await adapter.tool_turn('gpt-4.1-mini',[{'role':'user','content':'Help'}],tool_schemas())
            assert first.calls[0].id=='call_unit'
            second=await adapter.tool_turn('gpt-4.1-mini',[{'role':'user','content':'Help'},first.message(),
                {'role':'tool','tool_call_id':'call_unit','name':'documents','content':'{"ok":true}'}],tool_schemas(),allow_tools=False)
        assert second.text=='A supported answer.'
        assert adapter.calls[0]['input_tokens']==10 and adapter.calls[0]['request_id']=='req_unit'
        assert adapter.calls[0]['cached_input_tokens']==2
    asyncio.run(scenario())
    assert captured[0]['store'] is False and captured[0]['parallel_tool_calls'] is True
    assert captured[0]['tool_choice']=='auto' and captured[1]['tool_choice']=='none'
    assert captured[1]['input'][-2]['type']=='function_call' and captured[1]['input'][-2]['call_id']=='call_unit'
    assert 'status' not in captured[1]['input'][-2]  # absent optional input field, not JSON null
    assert captured[1]['input'][-1]=={'type':'function_call_output','call_id':'call_unit','output':'{"ok":true}'}


def test_ollama_native_arguments_tool_names_batch_order_and_capability_check():
    captured=[]
    def handle(request):
        body=json.loads(request.content)
        if request.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['completion','tools']})
        captured.append(body)
        if len(captured)==1:return httpx.Response(200,json={'message':{'role':'assistant','content':'','tool_calls':[
            {'function':{'name':'documents','arguments':{'query':'one'}}},{'function':{'name':'documents','arguments':{'query':'two'}}}]},'prompt_eval_count':10,'eval_count':5})
        if len(captured)==3:return httpx.Response(200,json={'message':{'content':{'invalid':'text'}}})
        return httpx.Response(200,json={'message':{'role':'assistant','content':'A supported answer.'},'prompt_eval_count':20,'eval_count':4})
    original=httpx.AsyncClient
    async def scenario():
        with patch('backend.tool_protocol.httpx.AsyncClient',side_effect=lambda **k:original(transport=httpx.MockTransport(handle),**k)):
            adapter=ToolAdapter('ollama')
            assert (await adapter.support('local'))['support']=='advertised_by_local_model'
            first=await adapter.tool_turn('local',[{'role':'user','content':'Help'}],tool_schemas())
            assert len({c.id for c in first.calls})==2
            messages=[first.message()]+[{'role':'tool','name':c.name,'tool_call_id':c.id,'content':str(i)} for i,c in enumerate(first.calls)]
            second=await adapter.tool_turn('local',messages,tool_schemas(),allow_tools=False)
            assert second.text=='A supported answer.'
            with pytest.raises(ModelError) as error:await adapter.tool_turn('local',messages,tool_schemas())
            assert error.value.diagnostic.category=='provider_response'
    asyncio.run(scenario())
    assert captured[0]['tools'][0]['function']['name']=='catalogue'
    assert captured[0]['think'] is False and captured[0]['stream'] is False
    assert captured[1]['tools']==[]
    assert [m['content'] for m in captured[1]['messages'][1:]]==['0','1']
    assert all(m['tool_name']=='documents' for m in captured[1]['messages'][1:])


def test_unsupported_ollama_model_is_explicit_configuration_error():
    original=httpx.AsyncClient
    async def scenario():
        with patch('backend.tool_protocol.httpx.AsyncClient',side_effect=lambda **k:original(transport=httpx.MockTransport(
            lambda r:httpx.Response(200,json={'capabilities':['completion']})),**k)):
            with pytest.raises(ModelError) as error:await ToolAdapter('ollama').support('local')
        assert error.value.diagnostic.code=='model_does_not_advertise_tools'
    asyncio.run(scenario())


@pytest.mark.parametrize('body,media',[(b'', 'text/plain'),(b'<html><title>Bad Request</title></html>','text/html')])
def test_openai_rejections_keep_safe_body_diagnostics(body,media):
    def factory(**kwargs):
        return AsyncOpenAI(base_url='https://unit.test/v1',organization='unit',project='unit',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(400,content=body,
                headers={'content-type':media})),trust_env=False),**kwargs)
    async def scenario():
        with patch('backend.tool_protocol.AsyncOpenAI',side_effect=factory):
            with pytest.raises(ModelError) as error:
                await ToolAdapter('openai',api_key='offline-placeholder').tool_turn('gpt-4.1-mini',[{'role':'user','content':'Synthetic'}],tool_schemas())
        diagnostic=error.value.diagnostic
        assert diagnostic.http_status==400 and diagnostic.response_body_bytes==len(body)
        assert diagnostic.response_body_kind==('empty' if not body else 'html')
        assert 'offline-placeholder' not in json.dumps(diagnostic.data())
    asyncio.run(scenario())


def test_cancelled_native_request_is_recorded_failed_not_successful():
    async def handle(request):
        await asyncio.sleep(1)
        return httpx.Response(200,json=envelope([]))
    def factory(**kwargs):
        return AsyncOpenAI(base_url='https://unit.test/v1',organization='unit',project='unit',
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle),trust_env=False),**kwargs)
    async def scenario():
        adapter=ToolAdapter('openai',api_key='offline-placeholder')
        with patch('backend.tool_protocol.AsyncOpenAI',side_effect=factory):
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(.01):
                    await adapter.tool_turn('gpt-4.1-mini',[{'role':'user','content':'Synthetic'}],tool_schemas())
        assert adapter.calls[0]['failed']
        assert adapter.calls[0]['diagnostic']['category']=='cancelled'
    asyncio.run(scenario())
