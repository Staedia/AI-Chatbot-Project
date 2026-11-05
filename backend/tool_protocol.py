"""Provider-native tool turns. Baseline text adapters are not changed."""
import json
import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Protocol
from uuid import uuid4
from urllib.parse import urlparse
import httpx
from openai import AsyncOpenAI
from backend.provider_diagnostics import ModelError, exception_failure, request_id


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict | str


@dataclass
class ToolTurn:
    text: str = ''
    calls: list[ToolCall] = field(default_factory=list)
    native: list[dict] | None = None

    def message(self):
        return {'role':'assistant','content':self.text,
                'tool_calls':[{'id':c.id,'name':c.name,'arguments':c.arguments} for c in self.calls],
                '_openai_items':self.native}


class ToolProvider(Protocol):
    async def tool_turn(self,model,messages,tools,*,allow_tools=True) -> ToolTurn: ...


def openai_input(messages):
    items=[]
    for message in messages:
        if message.get('_openai_items') is not None:
            items.extend(message['_openai_items'])  # includes native reasoning items
        elif message['role']=='tool':
            items.append({'type':'function_call_output','call_id':message['tool_call_id'],'output':message['content']})
        else:
            items.append({'role':message['role'],'content':message['content']})
    return items


def ollama_messages(messages):
    result=[]
    for m in messages:
        item={'role':m['role'],'content':m['content']}
        if m['role']=='tool':item['tool_name']=m['name']
        elif m.get('tool_calls'):
            item['tool_calls']=[{'type':'function','function':{'name':c['name'],
                'arguments':json.loads(c['arguments']) if isinstance(c['arguments'],str) else c['arguments']}} for c in m['tool_calls']]
        result.append(item)
    return result


class ToolAdapter:
    """Explicit credential sources; never reads dotenv. Settings supplied by the app.

    CLI supplies api_key=None so the SDK consumes its process environment normally.
    Telemetry is safe metadata only, never raw requests/errors or credentials.
    """
    def __init__(self,provider,*,api_key=None,base_url='http://127.0.0.1:11434',timeout=90):
        if provider not in {'openai','ollama'}:raise ModelError('invalid_provider')
        if provider=='ollama':
            url=urlparse(base_url)
            if url.scheme!='http' or url.hostname not in {'localhost','127.0.0.1','::1'} or url.username or url.password or url.query or url.fragment or url.path not in {'','/'}:
                raise ModelError('ollama_must_be_loopback')
        self.provider,self.api_key,self.base_url,self.timeout=provider,api_key,base_url,timeout
        self.calls=[]

    async def support(self,model):
        if self.provider=='openai':
            return {'provider':'openai','model':model,'support':'documented_runtime_unverified' if model=='gpt-4.1-mini' else 'runtime_unverified',
                    'generation_tested':False}
        async with httpx.AsyncClient(timeout=min(5,self.timeout),trust_env=False) as client:
            response=await client.post(self.base_url+'/api/show',json={'model':model,'verbose':False})
            response.raise_for_status()
            caps=response.json().get('capabilities',[])
            if not isinstance(caps,list):raise ModelError('invalid_capability_metadata',category='provider_response')
            if 'tools' not in caps:raise ModelError('model_does_not_advertise_tools',category='configuration')
            return {'provider':'ollama','model':model,'support':'advertised_by_local_model','generation_tested':False}

    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        started=time.perf_counter()
        record={'kind':'tool_turn','failed':False,'http_status':None,'input_tokens':None,'output_tokens':None,'cached_input_tokens':None,'latency_ms':None}
        self.calls.append(record)
        if len(self.calls)>32:del self.calls[:-32]
        stage='client_setup'
        try:
            if self.provider=='openai':
                kwargs={'timeout':self.timeout,'max_retries':0}
                if self.api_key is not None:kwargs['api_key']=self.api_key
                async with AsyncOpenAI(**kwargs) as client:
                    stage='provider_request'
                    response=await client.responses.create(model=model,input=openai_input(messages),tools=tools,
                        tool_choice='auto' if allow_tools else 'none',parallel_tool_calls=True,
                        max_output_tokens=1000,store=False)
                    stage='provider_response'
                    # Response objects include absent optional fields as None;
                    # omit those when reusing output items as typed API input.
                    data=response.model_dump(mode='json',exclude_none=True)
                    usage=data.get('usage') or {}
                    record.update(input_tokens=usage.get('input_tokens'),output_tokens=usage.get('output_tokens'),
                                  cached_input_tokens=(usage.get('input_tokens_details') or {}).get('cached_tokens'),
                                  request_id=request_id(getattr(response,'_request_id',None)))
                    if data.get('status')!='completed':raise ModelError('incomplete_tool_response',category='provider_response')
                    native=data.get('output')
                    if not isinstance(native,list):raise ModelError('invalid_tool_response',category='provider_response')
                    calls=[ToolCall(x['call_id'],x['name'],x['arguments']) for x in native if x.get('type')=='function_call']
                    if any(x.get('type')=='message' and any(p.get('type')=='refusal' for p in x.get('content',[])) for x in native):
                        raise ModelError('model_refusal',category='refusal',stage='model_output')
                    turn=ToolTurn(response.output_text or '',calls,native)
            else:
                native_tools=[{'type':'function','function':{k:v for k,v in t.items() if k not in {'type','strict'}}} for t in tools]
                async with httpx.AsyncClient(timeout=self.timeout,trust_env=False) as client:
                    stage='provider_request'
                    response=await client.post(self.base_url+'/api/chat',json={'model':model,'messages':ollama_messages(messages),
                        'tools':native_tools if allow_tools else [],'stream':False,'think':False,
                        'options':{'num_predict':1000}})
                    record['http_status']=response.status_code
                    record['request_id']=request_id(response.headers.get('x-request-id'))
                    response.raise_for_status();stage='provider_response'
                    data=response.json();message=data['message']
                    record.update(input_tokens=data.get('prompt_eval_count'),output_tokens=data.get('eval_count'))
                    if data.get('done_reason')=='length':raise ModelError('incomplete_tool_response',category='provider_response')
                    calls=[ToolCall(x.get('id') or 'ollama_'+uuid4().hex+'_'+str(i),x['function']['name'],x['function']['arguments'])
                           for i,x in enumerate(message.get('tool_calls') or [])]
                    if any(not isinstance(c.arguments,dict) for c in calls):
                        raise ModelError('invalid_ollama_tool_arguments',category='provider_response')
                    turn=ToolTurn(message.get('content') or '',calls)
            if not isinstance(turn.text,str):
                raise ModelError('invalid_final_text',category='provider_response')
            if len(turn.text)>12000 or len(turn.calls)>8:
                raise ModelError('oversized_model_output',category='provider_response')
            for call in turn.calls:
                if not isinstance(call.id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',call.id):
                    raise ModelError('invalid_tool_call_id',category='provider_response')
                if not isinstance(call.name,str) or not re.fullmatch(r'[a-z_]{1,40}',call.name):
                    raise ModelError('invalid_tool_name',category='provider_response')
            if len({c.id for c in turn.calls})!=len(turn.calls):raise ModelError('duplicate_tool_call_id',category='provider_response')
            return turn
        except asyncio.CancelledError as exc:
            record['failed']=True
            record['diagnostic']=exception_failure(exc,stage).data()
            raise
        except Exception as exc:
            record['failed']=True
            failure=exception_failure(exc,stage,request_messages=messages)
            record['http_status']=failure.http_status or record['http_status']
            record['request_id']=failure.request_id
            record['diagnostic']=failure.data()
            raise ModelError(failure.code,diagnostic=failure) from None
        finally:
            record['latency_ms']=round((time.perf_counter()-started)*1000,3)
