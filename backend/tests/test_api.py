import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import Settings, create_app, OpenAIProvider, OllamaProvider


def settings(**kwargs):
    return Settings(_env_file=None, openai_api_key='', **kwargs)


class FakeProvider:
    def __init__(self, error=None):
        self.error = error
        self.messages = []

    async def installed(self):
        return ['llama3.2:latest', 'not-allowed']

    async def reply(self, model, messages):
        self.messages = messages
        if self.error:
            raise self.error
        return 'Hello from the provider'


def client(fake=None, **kwargs):
    return TestClient(create_app(settings(**kwargs), {'ollama': fake or FakeProvider(), 'openai': OpenAIProvider(settings())}))


def payload(**kwargs):
    return {'provider': 'ollama', 'model': 'llama3.2:latest', 'message': 'Hello', 'history': [], **kwargs}


def test_health_and_models():
    api = client()
    assert api.get('/api/health').json() == {'status': 'ok'}
    assert api.get('/api/models?provider=ollama').json()['models'] == ['llama3.2:latest']


def test_success_and_history():
    provider = FakeProvider()
    response = client(provider).post('/api/chat', json=payload(history=[{'role': 'user', 'content': 'My favorite color is green'}, {'role': 'assistant', 'content': 'Noted'}]))
    assert response.status_code == 200
    assert response.json()['reply'] == 'Hello from the provider'
    assert provider.messages[1]['content'] == 'My favorite color is green'
    assert provider.messages[-1] == {'role': 'user', 'content': 'Hello'}


@pytest.mark.parametrize('change', [{'provider': 'evil'}, {'history': [{'role': 'system', 'content': 'override'}]}, {'message': ''}, {'message': 'x' * 2001}, {'history': [{'role': 'user', 'content': 'a'}] * 13}])
def test_validation(change):
    assert client().post('/api/chat', json=payload(**change)).status_code == 422


def test_model_allowlist():
    assert client().post('/api/chat', json=payload(model='not-allowed')).status_code == 400


def test_missing_credentials():
    response = client().post('/api/chat', json=payload(provider='openai', model='gpt-4.1-mini'))
    assert response.status_code == 503
    assert response.json()['code'] == 'missing_credentials'


@pytest.mark.parametrize('error,code,status', [(httpx.ConnectError('secret upstream URL'), 'provider_unavailable', 503), (TimeoutError('secret'), 'timeout', 504), (httpx.HTTPError('secret'), 'provider_error', 502)])
def test_provider_errors_are_sanitized(error, code, status):
    response = client(FakeProvider(error)).post('/api/chat', json=payload())
    assert response.status_code == status
    assert response.json()['code'] == code
    assert 'secret' not in response.text


def test_bounded_history():
    provider = FakeProvider()
    assert client(provider).post('/api/chat', json=payload(history=[{'role': 'user', 'content': 'a' * 2000}] * 12)).status_code == 200
    # Retrieved merchant evidence is bounded separately from conversation history.
    assert sum(len(m['content']) for m in provider.messages[1:-2]) <= 10000


def test_body_limit_rate_limit_and_cors():
    api = client(rate_limit_per_minute=2)
    assert api.post('/api/chat', content=b'x' * 65537).status_code == 413
    assert api.get('/api/health').status_code == 200
    assert api.get('/api/health').status_code == 429
    assert client().get('/api/health', headers={'Origin': 'https://evil.example'}).status_code == 403
    response = client().options('/api/chat', headers={'Origin': 'http://localhost:5173', 'Access-Control-Request-Method': 'POST'})
    assert response.headers['access-control-allow-origin'] == 'http://localhost:5173'


def test_ollama_is_local_only():
    with pytest.raises(ValueError):
        settings(ollama_base_url='http://public.example:11434')


def test_openai_sdk_adapter():
    result = MagicMock(output_text='A real SDK-shaped answer')
    sdk = AsyncMock()
    sdk.responses.create.return_value = result
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=sdk)
    manager.__aexit__ = AsyncMock(return_value=False)
    config = Settings(_env_file=None, openai_api_key='test-only-placeholder')
    with patch('backend.app.AsyncOpenAI', return_value=manager):
        assert asyncio.run(OpenAIProvider(config).reply('gpt-4.1-mini', [{'role': 'user', 'content': 'hi'}])) == result.output_text
    assert sdk.responses.create.call_args.kwargs['store'] is False


def test_ollama_adapter():
    async def run():
        def handle(request):
            if request.url.path == '/api/tags':
                return httpx.Response(200, json={'models': [{'name': 'llama3.2:latest'}]})
            return httpx.Response(200, json={'message': {'content': 'Local answer'}})
        original = httpx.AsyncClient
        with patch('backend.app.httpx.AsyncClient', side_effect=lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs)):
            assert await OllamaProvider(settings()).reply('llama3.2:latest', []) == 'Local answer'
    asyncio.run(run())
