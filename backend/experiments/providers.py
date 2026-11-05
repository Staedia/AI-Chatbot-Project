"""Additive structured-output/measurement adapters. Nothing imports or loads .env."""
import asyncio
import os
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlparse
import httpx
from openai import AsyncOpenAI
from backend.experiments.diagnostics import ModelError, Failure, exception_failure, request_id, identifier, parameter
from backend.provider_diagnostics import connection_metadata


@dataclass
class Call:
    kind: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    failed: bool = False
    http_status: int | None = None
    request_id: str | None = None
    request: dict | None = None
    diagnostic: Failure | None = None


def record_usage(call, data):
    if not isinstance(data,dict):
        return
    usage=data.get('usage')
    if isinstance(usage,dict):
        for key in ['input_tokens','output_tokens']:
            value=usage.get(key)
            if type(value) is int and value>=0:
                setattr(call,key,value)
        details=usage.get('input_tokens_details')
        if isinstance(details,dict) and type(details.get('cached_tokens')) is int:
            call.cached_input_tokens=details['cached_tokens']
    else:
        for source,target in [('prompt_eval_count','input_tokens'),('eval_count','output_tokens')]:
            if type(data.get(source)) is int and data[source]>=0:
                setattr(call,target,data[source])


def check_response_envelope(data,call):
    """Record metering before parsing output. No response content is retained here."""
    record_usage(call,data)
    if not isinstance(data,dict) or not isinstance(data.get('output'),list):
        raise ModelError('invalid_response_envelope',category='provider_response',stage='provider_response')
    if data.get('status')=='incomplete':
        details=data.get('incomplete_details')
        reason=details.get('reason') if isinstance(details,dict) else None
        reason=reason if isinstance(reason,str) and reason in {'max_output_tokens','content_filter'} else None
        raise ModelError('incomplete_output',diagnostic=Failure('incomplete_output','incomplete_output','model_output',
            output_reason=reason,parameter='max_output_tokens' if reason=='max_output_tokens' else None))
    if data.get('status')!='completed':
        error=data.get('error') if isinstance(data.get('error'),dict) else {}
        raise ModelError('provider_execution_failed',diagnostic=Failure('provider_response','provider_execution_failed','provider_response',
            http_status=call.http_status,request_id=call.request_id,provider_code=identifier(error.get('code')),parameter=parameter(error.get('param'))))
    if any(item.get('type')=='refusal' for output in data['output'] if isinstance(output,dict)
           for item in output.get('content',[]) if isinstance(item,dict)):
        raise ModelError('model_refusal',category='refusal',stage='model_output')


class LiveProvider:
    def __init__(self,provider,model,*,allow_live=False,allow_paid=False,base_url='http://127.0.0.1:11434',timeout=90):
        if not allow_live or provider == 'openai' and not allow_paid:
            raise ModelError('live_evaluation_requires_opt_in')
        if provider not in {'openai','ollama'}:
            raise ModelError('invalid_provider')
        url = urlparse(base_url)
        if url.scheme != 'http' or url.hostname not in {'localhost','127.0.0.1','::1'} or url.username or url.password or url.path not in {'','/'} or url.query or url.fragment:
            raise ModelError('ollama_must_be_loopback')
        allowlist = os.environ.get(f'{provider.upper()}_MODELS','gpt-4.1-mini' if provider == 'openai' else '')
        if model not in [v.strip() for v in allowlist.split(',')]:
            raise ModelError('model_not_allowlisted_in_process_environment')
        self.provider,self.model,self.base_url,self.timeout = provider,model,base_url.rstrip('/'),timeout
        self.calls = []

    async def _call(self,model,messages,schema=None):
        if model != self.model:
            raise ModelError('model_not_allowlisted')
        started = time.perf_counter()
        call = Call('interpret' if schema and schema.__name__ == 'Proposal' else 'compose',0)
        self.calls.append(call)
        stage='client_setup'
        try:
            if self.provider == 'openai':
                # The SDK alone consumes this environment credential after explicit live opt-in.
                # No dotenv loading, logging, serialization or key inspection.
                async with AsyncOpenAI(timeout=self.timeout,max_retries=0) as client:
                    kwargs = dict(model=model,input=messages,store=False,max_output_tokens=1600 if schema and schema.__name__=='Proposal' else 512)
                    call.request={'method':'POST','endpoint':'/v1/responses','operation':'responses.parse' if schema else 'responses.create',
                        'model':identifier(model),'timeout_seconds':self.timeout,'max_retries':0,'credential_source':'sdk_environment',
                        'store':False,'max_output_tokens':kwargs['max_output_tokens'],
                        'text_format':{'type':'json_schema','strict':True,'name':schema.__name__} if schema else None}
                    call.request['connection'] = connection_metadata('openai', credential_source='sdk_environment', endpoint=client.base_url)
                    call.request['target']='official_openai' if client.base_url.host=='api.openai.com' else 'custom_endpoint'
                    call.request['scheme']=client.base_url.scheme if client.base_url.scheme in {'http','https'} else 'other'
                    if client.base_url.path not in {'/v1/','/v1','/'}:
                        call.request['endpoint']='custom_endpoint_path'
                    stage='provider_request'
                    # Raw-response access keeps HTTP metadata and usage even when the SDK's
                    # Pydantic post-parser rejects the output. Native request settings are unchanged.
                    raw = await client.responses.with_raw_response.parse(**kwargs,text_format=schema) if schema else await client.responses.with_raw_response.create(**kwargs)
                    call.http_status=raw.status_code
                    call.request_id=request_id(raw.headers.get('x-request-id'))
                    stage='provider_response'
                    data=raw.http_response.json()
                    check_response_envelope(data,call)
                    stage='model_output' if schema else 'provider_response'
                    response=raw.parse()
                    output = response.output_parsed if schema else response.output_text
                    if output is None or not schema and (not isinstance(output,str) or not output.strip() or len(output)>24000):
                        raise ModelError('invalid_model_output',category='invalid_model_output',stage='model_output')
                    return output
            async with httpx.AsyncClient(timeout=self.timeout,trust_env=False) as client:
                stage='provider_request'
                call.request={'method':'GET','endpoint':'/api/tags','operation':'model_discovery'}
                installed = await client.get(self.base_url+'/api/tags')
                call.http_status=installed.status_code
                call.request_id=request_id(installed.headers.get('x-request-id'))
                installed.raise_for_status()
                stage='provider_response'
                installed_data=installed.json()
                if not isinstance(installed_data,dict) or not isinstance(installed_data.get('models'),list) or not all(isinstance(v,dict) and isinstance(v.get('name'),str) for v in installed_data['models']):
                    raise ModelError('invalid_response_envelope',category='provider_response',stage=stage)
                if model not in [v['name'] for v in installed_data['models']]:
                    raise ModelError('model_not_installed',stage='model_discovery')
                body = dict(model=model,messages=messages,stream=False,think=False,options={'num_predict':1600 if schema and schema.__name__=='Proposal' else 512,'temperature':0})
                if schema:
                    body['format'] = schema.model_json_schema()
                call.request={'method':'POST','endpoint':'/api/chat','operation':'chat','stream':False,'think':False,
                    'num_predict':body['options']['num_predict'],'temperature':0,'structured':schema is not None}
                call.http_status,call.request_id=None,None
                stage='provider_request'
                response = await client.post(self.base_url+'/api/chat',json=body)
                call.http_status=response.status_code
                call.request_id=request_id(response.headers.get('x-request-id'))
                response.raise_for_status()
                stage='provider_response'
                data = response.json()
                record_usage(call,data)
                if not isinstance(data,dict) or not isinstance(data.get('message'),dict) or 'content' not in data['message']:
                    raise ModelError('invalid_response_envelope',category='provider_response',stage=stage)
                if data.get('done_reason')=='length':
                    raise ModelError('incomplete_output',diagnostic=Failure('incomplete_output','incomplete_output','model_output',
                        output_reason='length',parameter='options.num_predict'))
                output = data['message']['content']
                if not isinstance(output,str) or not output.strip() or len(output)>24000:
                    raise ModelError('invalid_model_output',category='invalid_model_output',stage='model_output')
                stage='model_output'
                return schema.model_validate_json(output) if schema else output
        except asyncio.CancelledError as exc:
            call.failed = True
            call.diagnostic=exception_failure(exc,stage,http_status=call.http_status,req_id=call.request_id)
            raise
        except Exception as exc:
            call.failed = True
            diagnostic=exception_failure(exc,stage,http_status=call.http_status,
                req_id=call.request_id,request_messages=messages)
            diagnostic.http_status=diagnostic.http_status or call.http_status
            diagnostic.request_id=diagnostic.request_id or call.request_id
            diagnostic.exception_class=diagnostic.exception_class or identifier(type(exc).__name__)
            call.http_status,call.request_id=diagnostic.http_status,diagnostic.request_id
            call.diagnostic=diagnostic
            raise ModelError(diagnostic.code,diagnostic=diagnostic) from None
        finally:
            call.latency_ms = (time.perf_counter()-started)*1000

    async def reply(self,model,messages):
        return await self._call(model,messages)

    def tool_adapter(self):
        from backend.tool_protocol import ToolAdapter
        if not hasattr(self,'_tools'):
            self._tools=ToolAdapter(self.provider,base_url=self.base_url,timeout=self.timeout)
        return self._tools

    async def tool_support(self,model):return await self.tool_adapter().support(model)

    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        if model!=self.model:raise ModelError('model_not_allowlisted')
        adapter=self.tool_adapter();before=len(adapter.calls)
        try:return await adapter.tool_turn(model,messages,tools,allow_tools=allow_tools)
        finally:
            for raw in adapter.calls[before:]:
                failure=Failure(**raw['diagnostic']) if raw.get('diagnostic') else None
                self.calls.append(Call('tool_turn',raw['latency_ms'],raw['input_tokens'],raw['output_tokens'],
                                       cached_input_tokens=raw.get('cached_input_tokens'),
                                       failed=raw['failed'],http_status=raw['http_status'],
                                       request_id=raw.get('request_id'),diagnostic=failure))

    async def structured(self,model,messages,schema):
        return await self._call(model,messages,schema)


class ScriptedProvider:
    """Oracle plans and fixed composition candidates; not a language model simulation."""
    def __init__(self,plan,parts):
        self.plan,self.parts = plan,parts
        self.calls = []

    async def reply(self,model,messages):
        self.calls.append(Call('compose',0))
        return '\n\n'.join(self.parts)

    async def structured(self,model,messages,schema):
        self.calls.append(Call('interpret' if schema.__name__=='Proposal' else 'compose',0))
        raw = self.plan if schema.__name__=='Proposal' else {'parts':[{'task_index':i,'text':text} for i,text in enumerate(self.parts)]}
        return schema.model_validate(raw)


def tool_fixture_call(name,arguments):
    """Migrate frozen oracle fixtures, NOT real model output or runtime admission."""
    if name=='catalogue' and isinstance(arguments,dict) and ('scope' in arguments or arguments.get('operation') in {'lookup','details','compare','availability','search','extrema'}):
        from backend.business_tools import public_query
        try:return public_query(name,arguments)
        except (ValueError,IndexError):pass # Intentionally invalid probes stay invalid.
    return name,arguments


class ScriptedTools:
    """Supplied tool-selection plans and final prose; mechanics only, never an LLM."""
    def __init__(self,steps,text):
        self.steps=iter(steps);self.text=text;self.calls=[]

    async def tool_support(self,model):return {'support':'provider_double','generation_tested':False}

    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        from backend.tool_protocol import ToolTurn,ToolCall
        self.calls.append(Call('tool_turn',0))
        batch=next(self.steps,None)
        if batch is None:return ToolTurn(self.text)
        current_interface=any(t.get('name')=='products' for t in tools)
        return ToolTurn(calls=[ToolCall('script_'+str(len(self.calls))+'_'+str(i),
            *(tool_fixture_call(x['name'],x['arguments']) if current_interface else (x['name'],x['arguments']))) for i,x in enumerate(batch)])


def measurements(calls,input_price=None,output_price=None,cached_price=None):
    data = [asdict(call) for call in calls]
    complete = all(c.input_tokens is not None and c.output_tokens is not None for c in calls)
    cost = None
    if complete and calls and input_price is not None and output_price is not None:
        cost = sum(((c.input_tokens-(c.cached_input_tokens or 0))*input_price+(c.cached_input_tokens or 0)*(cached_price if cached_price is not None else input_price)+c.output_tokens*output_price)/1_000_000 for c in calls)
    return {'model_calls':len(calls),'calls':data,'input_tokens':sum(c.input_tokens for c in calls) if complete else None,
            'output_tokens':sum(c.output_tokens for c in calls) if complete else None,'estimated_api_cost_usd':cost}
