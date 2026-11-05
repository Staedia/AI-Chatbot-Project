"""Local-development API. Bind to loopback; no production authentication yet."""
import asyncio
import time
from collections import defaultdict, deque
from pathlib import Path
from tempfile import gettempdir
from typing import Literal, Protocol
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openai import AsyncOpenAI, APIConnectionError, APITimeoutError, AuthenticationError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from backend.knowledge import (DEFAULT_PATH, KnowledgeStore, LexicalRetriever, Retriever,
                               CONFLICT, evidence_message)
from backend.responses import GROUNDING, violation, fallback, customer_text
from backend.profile import load_profile
from backend.reasoning import bounded_history
import logging
import re
import json
from backend.provider_diagnostics import exception_failure, connection_metadata, sanitize_provider_message
from uuid import UUID
from backend.conversation import StateCodec, InvalidConversation, prepare, commit, MAX_TOKEN_CHARACTERS

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).with_name('.env'), extra='ignore')
    openai_api_key: str = ''
    openai_models: str = 'gpt-4.1-mini'
    ollama_base_url: str = 'http://127.0.0.1:11434'
    ollama_models: str = 'llama3.2:latest'
    frontend_origins: str = 'http://127.0.0.1:5173,http://localhost:5173'
    request_timeout_seconds: float = Field(default=90, gt=0, le=180)
    rate_limit_per_minute: int = Field(default=20, gt=0, le=1000)
    knowledge_path: Path = DEFAULT_PATH
    merchant_profile_path: Path | None = None
    tool_debug_enabled: bool = False

    @field_validator('ollama_base_url')
    @classmethod
    def local_ollama(cls, value: str) -> str:
        url = urlparse(value)
        if url.scheme != 'http' or url.hostname not in {'localhost', '127.0.0.1', '::1'} or url.username or url.password or url.query or url.fragment or url.path not in {'', '/'}:
            raise ValueError('Ollama must use a loopback HTTP URL')
        return value.rstrip('/')

    def models(self, provider: str) -> list[str]:
        return [v.strip() for v in getattr(self, f'{provider}_models').split(',') if v.strip()]


class Message(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    provider: Literal['ollama', 'openai']
    model: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=2000)
    history: list[Message] = Field(default_factory=list, max_length=12)


class ChatResponse(BaseModel):
    reply: str = Field(min_length=1, max_length=16000)


class CandidateRequest(ChatRequest):
    conversation_id: UUID
    state_token: str | None = Field(default=None, min_length=1, max_length=MAX_TOKEN_CHARACTERS)


class CandidateResponse(ChatResponse):
    conversation_id: UUID
    state_token: str
    state_expires_at: int
    state_status: str


class ProviderFailure(Exception):
    def __init__(self, code: str, message: str, status: int = 503):
        self.code, self.message, self.status = code, message, status


class Provider(Protocol):
    async def installed(self) -> list[str]: ...
    async def reply(self, model: str, messages: list[dict]) -> str: ...


class OllamaProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    def tool_adapter(self):
        from backend.tool_protocol import ToolAdapter
        if not hasattr(self,'_tools'):
            self._tools=ToolAdapter('ollama',base_url=self.settings.ollama_base_url,timeout=self.settings.request_timeout_seconds)
        return self._tools

    async def tool_support(self,model):return await self.tool_adapter().support(model)

    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        return await self.tool_adapter().tool_turn(model,messages,tools,allow_tools=allow_tools)

    async def installed(self) -> list[str]:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.get(f'{self.settings.ollama_base_url}/api/tags')
            response.raise_for_status()
            return [item['name'] for item in response.json()['models']]

    async def reply(self, model: str, messages: list[dict]) -> str:
        if model not in await self.installed():
            raise ProviderFailure('model_unavailable', 'That Ollama model is not installed. Refresh the model list or install it first.')
        async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds, trust_env=False) as client:
            response = await client.post(f'{self.settings.ollama_base_url}/api/chat', json={
                'model': model, 'messages': messages, 'stream': False, 'think': False,
                'options': {'num_predict': 512},
            })
            if response.status_code == 404:
                raise ProviderFailure('model_unavailable', 'That Ollama model is unavailable. Refresh the model list.')
            response.raise_for_status()
            return response.json()['message']['content']


class OpenAIProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    def tool_adapter(self):
        from backend.tool_protocol import ToolAdapter
        if not self.settings.openai_api_key.strip():
            raise ProviderFailure('missing_credentials','OpenAI is not configured. Check backend credentials.')
        if not hasattr(self,'_tools'):
            self._tools=ToolAdapter('openai',api_key=self.settings.openai_api_key,timeout=self.settings.request_timeout_seconds)
        return self._tools

    async def tool_support(self,model):return await self.tool_adapter().support(model)

    async def tool_turn(self,model,messages,tools,*,allow_tools=True):
        return await self.tool_adapter().tool_turn(model,messages,tools,allow_tools=allow_tools)

    async def installed(self) -> list[str]:
        return self.settings.models('openai')

    async def reply(self, model: str, messages: list[dict]) -> str:
        if not self.settings.openai_api_key.strip():
            raise ProviderFailure('missing_credentials', 'OpenAI is not configured. Add the API key to the backend .env file and restart the backend.')
        async with AsyncOpenAI(api_key=self.settings.openai_api_key, timeout=self.settings.request_timeout_seconds, max_retries=0) as client:
            result = await client.responses.create(model=model, input=messages, max_output_tokens=512, store=False)
            return result.output_text


SYSTEM_PROMPT = GROUNDING


def create_app(settings: Settings | None = None, providers: dict[str, Provider] | None = None,
               retriever: Retriever | None = None) -> FastAPI:
    settings = settings or Settings()
    providers = providers or {'ollama': OllamaProvider(settings), 'openai': OpenAIProvider(settings)}
    retriever = retriever or LexicalRetriever(KnowledgeStore(settings.knowledge_path))
    app = FastAPI(title='Customer Support Development API', docs_url='/docs', debug=False)
    state_codec = StateCodec(settings.knowledge_path.resolve())
    from backend.tool_candidate import ToolMemory, pack_memory, unpack_memory
    tool_codec = StateCodec(str(settings.knowledge_path.resolve())+':tools',pack=pack_memory,unpack=unpack_memory)
    app.state.candidate_codec = state_codec  # local test clock; never exposed by HTTP
    origins = [o.strip() for o in settings.frontend_origins.split(',') if o.strip()]
    if any(urlparse(o).hostname not in {'localhost', '127.0.0.1', '::1'} or urlparse(o).scheme != 'http' for o in origins):
        raise ValueError('Development frontend origins must be local HTTP origins')
    requests_by_ip: dict[str, deque] = defaultdict(deque)

    @app.middleware('http')
    async def limits(request: Request, call_next):
        if request.url.path.startswith('/api/') and request.method != 'OPTIONS':
            origin = request.headers.get('origin')
            if origin and origin not in origins:
                return JSONResponse({'code': 'origin_denied', 'message': 'This frontend origin is not allowed.'}, 403)
            now = time.monotonic()
            # Drop idle buckets so the local limiter cannot grow indefinitely.
            for key in list(requests_by_ip):
                if not requests_by_ip[key] or requests_by_ip[key][-1] <= now - 60:
                    del requests_by_ip[key]
            bucket = requests_by_ip[request.client.host if request.client else 'local']
            while bucket and bucket[0] <= now - 60:
                bucket.popleft()
            if len(bucket) >= settings.rate_limit_per_minute:
                return JSONResponse({'code': 'rate_limited', 'message': 'Please wait a minute before trying again.'}, 429, headers={'Retry-After': '60'})
            bucket.append(now)
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 65536:
                    return JSONResponse({'code': 'request_too_large', 'message': 'This conversation is too large. Start a new chat.'}, 413)
                chunks.append(chunk)
            request._body = b''.join(chunks)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({'code': 'invalid_request', 'message': 'Please check the provider, model, and message, then try again.'}, 422)

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        return JSONResponse({'code': 'internal_error', 'message': 'The support service encountered a problem. Please try again.'}, 500)

    def log_failure(exc, provider, *, model=None, messages=(), phase='provider_request', code=None):
        diagnostic = exception_failure(exc, phase, request_messages=messages).data()
        record = {'provider': provider, 'model': sanitize_provider_message(model)[0],
                  'public_code': code, 'diagnostic': diagnostic,
                  'connection': connection_metadata(provider, exc=exc,
                      credential_source='backend_settings_environment_over_dotenv' if provider == 'openai' else 'none',
                      endpoint=settings.ollama_base_url if provider == 'ollama' else None)}
        # Warning is visible with ordinary Uvicorn settings. Never attach exc_info,
        # exception repr, prompts, credential values or unrestricted headers.
        logger.warning('provider_request_failed %s', json.dumps(record, ensure_ascii=True))

    async def safe(operation, provider: str, *, model=None, messages=(), phase='provider_call'):
        try:
            return await asyncio.wait_for(operation, timeout=settings.request_timeout_seconds)
        except ProviderFailure as exc:
            log_failure(exc, provider, model=model, messages=messages, phase=phase, code=exc.code)
            raise
        except (TimeoutError, httpx.TimeoutException, APITimeoutError) as exc:
            log_failure(exc, provider, model=model, messages=messages, phase=phase, code='timeout')
            raise ProviderFailure('timeout', 'The AI took too long to respond. Please try again.', 504)
        except (httpx.ConnectError, APIConnectionError) as exc:
            log_failure(exc, provider, model=model, messages=messages, phase=phase, code='provider_unavailable')
            raise ProviderFailure('provider_unavailable', 'Ollama is not reachable. Start Ollama and try again.' if provider == 'ollama' else 'OpenAI could not be reached. Please try again.')
        except AuthenticationError as exc:
            log_failure(exc, provider, model=model, messages=messages, phase=phase, code='invalid_credentials')
            raise ProviderFailure('invalid_credentials', 'OpenAI credentials were rejected. Check the backend configuration.')
        except (httpx.HTTPError, APIStatusError, ValueError, KeyError, TypeError) as exc:
            log_failure(exc, provider, model=model, messages=messages, phase=phase, code='provider_error')
            raise ProviderFailure('provider_error', 'The AI provider could not complete this request. Check model availability and try again.', 502)

    @app.exception_handler(ProviderFailure)
    async def provider_error(request, exc):
        return JSONResponse({'code': exc.code, 'message': exc.message}, exc.status)

    @app.get('/api/health')
    async def health():
        return {'status': 'ok'}

    @app.get('/api/models')
    async def models(provider: Literal['ollama', 'openai']):
        installed = await safe(providers[provider].installed(), provider, phase='model_discovery')
        return {'models': [m for m in installed if m in settings.models(provider)],
                'configured': provider != 'openai' or bool(settings.openai_api_key.strip())}

    @app.post('/api/chat', response_model=ChatResponse)
    async def chat(body: ChatRequest):
        return await respond(body)

    async def check_tools(provider,model):
        if model not in settings.models(provider):
            raise ProviderFailure('model_not_allowed','Select a model enabled in the backend configuration.',400)
        method=getattr(providers[provider],'tool_support',None)
        if not method:raise ProviderFailure('unsupported_tools','This provider has no tool-capable adapter.',409)
        from backend.provider_diagnostics import ModelError
        try:return await method(model)
        except ModelError as exc:
            if exc.diagnostic.code=='model_does_not_advertise_tools':
                raise ProviderFailure('unsupported_tools','This model does not advertise tool calling. Select a tool-capable model.',409)
            raise

    @app.get('/api/tool-support')
    async def tool_support(provider: Literal['ollama','openai'],model: str):
        return await safe(check_tools(provider,model),provider,model=model)

    @app.post('/api/chat/tools',response_model=CandidateResponse)
    async def tools_chat(body: CandidateRequest):
        from backend.tool_candidate import run
        started=time.monotonic()
        await safe(check_tools(body.provider,body.model),body.provider,model=body.model)
        if not isinstance(retriever,LexicalRetriever):
            raise ProviderFailure('candidate_unavailable','This candidate requires the standard knowledge store.')
        try:
            entries=retriever.store.list()
        except (OSError,ValueError):
            raise ProviderFailure('knowledge_unavailable','Business information could not be loaded. Please try again.')
        try:
            memory,revision,status=tool_codec.decode(body.state_token,body.conversation_id,body.provider,body.model,entries)
        except InvalidConversation:
            raise ProviderFailure('invalid_conversation','Conversation context is invalid. Reset the chat and try again.',409)
        history=[m.model_dump() for m in body.history] if status=='continued' else []
        remaining=settings.request_timeout_seconds-(time.monotonic()-started)
        if remaining<=0:raise ProviderFailure('timeout','The AI took too long to respond. Please try again.',504)
        result=await safe(run(providers[body.provider],body.model,entries,body.message,history,memory,
                              timeout=remaining,
                              diagnostic_dir=Path(gettempdir())/'chatbot-tool-debug' if settings.tool_debug_enabled else None),body.provider,model=body.model)
        token,expires=tool_codec.encode(result['memory'],body.conversation_id,body.provider,body.model,revision+1)
        logger.info('tool_response correlation=%s mode=%s reason=%s model_calls=%s tool_calls=%s',
                    result['correlation_id'],result['mode'],result['answer_error'],result['model_calls'],result['tool_calls'])
        return CandidateResponse(reply=result['reply'],conversation_id=body.conversation_id,state_token=token,
                                 state_expires_at=expires,state_status=status)

    @app.post('/api/chat/candidate', response_model=CandidateResponse)
    async def candidate_chat(body: CandidateRequest):
        return await respond(body, candidate=True)

    async def respond(body, candidate=False):
        if body.model not in settings.models(body.provider):
            raise ProviderFailure('model_not_allowed', 'Select a model enabled in the backend configuration.', 400)
        # Bound context independently of client limits. Preserve the most recent contiguous history.
        context = bounded_history([message.model_dump() for message in body.history])
        entries, revision, state_status = [], 0, 'new'
        effective = body.message
        try:
            if candidate:
                if not isinstance(retriever, LexicalRetriever):
                    raise ProviderFailure('candidate_unavailable', 'This development candidate requires the standard retriever.')
                entries = retriever.store.list()
                try:
                    state, revision, state_status = state_codec.decode(body.state_token, body.conversation_id,
                                                                      body.provider, body.model, entries)
                except InvalidConversation:
                    raise ProviderFailure('invalid_conversation', 'This conversation context is no longer valid. Reset the chat and try again.', 409)
                retrieved, effective = prepare(entries, body.message, state)
                if state_status in {'new', 'expired'}:
                    context = []
            else:
                retrieved = retriever.search(body.message, context)
            profile = load_profile(settings.merchant_profile_path or settings.knowledge_path.with_name('merchant.json'))
        except (OSError, ValueError):
            logger.warning('knowledge_response mode=unavailable')
            if candidate:
                raise ProviderFailure('knowledge_unavailable', 'The business information is temporarily unavailable. Please try again later.')
            return ChatResponse(reply='The business information is temporarily unavailable. Please try again later or ask the business team to confirm the details.')

        def finish(reply):
            if not candidate:
                return ChatResponse(reply=reply)
            state = commit(entries, retrieved, body.message, reply)
            status = state_status
            try:
                token, expires = state_codec.encode(state, body.conversation_id, body.provider, body.model, revision + 1)
            except InvalidConversation:
                # A useful answer may exceed the context budget. Return it safely,
                # with explicitly reset context rather than an oversized snapshot.
                from backend.models import ConversationState
                token, expires = state_codec.encode(ConversationState(), body.conversation_id, body.provider, body.model, 1)
                status = 'reset_size'
            return CandidateResponse(reply=reply, conversation_id=body.conversation_id, state_token=token,
                                     state_expires_at=expires, state_status=status)
        if retrieved.conflicts:
            logger.info('knowledge_response mode=conflict topics=%s', retrieved.conflicts)
            return finish(CONFLICT)
        greeting = bool(re.fullmatch(r'\s*(hi|hello|hey|thanks|thank you)[!.\s]*', body.message, re.I))
        messages = [{'role': 'system', 'content': SYSTEM_PROMPT}, *context,
                    evidence_message(retrieved, profile), {'role': 'user', 'content': body.message}]
        deadline = asyncio.get_running_loop().time() + settings.request_timeout_seconds
        for attempt in range(2):
            remaining_time = deadline - asyncio.get_running_loop().time()
            if remaining_time <= 0:
                raise ProviderFailure('timeout', 'The AI took too long to respond. Please try again.', 504)
            reply = await safe(asyncio.wait_for(providers[body.provider].reply(body.model, messages), remaining_time), body.provider,
                               model=body.model, messages=messages)
            if not isinstance(reply, str) or not reply.strip() or len(reply) > 16000:
                log_failure(ValueError('unusable_response'), body.provider, model=body.model,
                            phase='provider_response', code='empty_response')
                raise ProviderFailure('empty_response', 'The AI returned no usable reply. Please try again.', 502)
            reason = violation(reply, retrieved, effective, greeting)
            logger.info('knowledge_response provider=%s operation=%s sources=%s attempt=%s result=%s',
                        body.provider, retrieved.request.operation if retrieved.request else 'legacy', retrieved.answer.source_ids if retrieved.answer else [e.id for e in retrieved.entries], attempt + 1, reason or 'accepted')
            if not reason:
                clean = customer_text(reply, retrieved)
                if clean:
                    logger.info('knowledge_response mode=%s', 'generated' if attempt == 0 else 'repaired_generated')
                    return finish(clean)
            messages = [*messages, {'role': 'assistant', 'content': reply}, {
                'role': 'system', 'content': 'Revise your answer: the backend factual check failed (' + (reason or 'empty_display') + '). Use only retrieved evidence. Preserve documented conditions, apply customer purchase age, omit disputed prices, and acknowledge missing facts. Keep internal citations. Never invent actions or availability.'}]
        logger.info('knowledge_response mode=guardrail_fallback')
        return finish(fallback(retrieved, effective))

    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['GET', 'POST'], allow_headers=['Content-Type'], allow_credentials=False)
    return app


app = create_app()
