"""Offline requests through the real widget adapter. No real credentials/network."""
import asyncio
import json
import logging
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from openai import OpenAIError

from backend.app import Settings, OpenAIProvider, create_app
from backend.provider_diagnostics import connection_metadata, exception_failure, response_metadata


def configuration():
    return Settings(_env_file=None, openai_api_key='offline-placeholder')


def records(caplog):
    return [json.loads(r.getMessage().split(' ', 1)[1]) for r in caplog.records
            if r.getMessage().startswith('provider_request_failed ')]


@pytest.mark.parametrize('body,media,kind', [
    (b'', None, 'empty'),
    (b'{"error":{"message":"Unsupported parameter: \'max_output_tokens\'",'
     b'"code":"unsupported_parameter","param":"max_output_tokens"}}', 'application/json', 'json'),
    (b'<html><title>Bad Request</title><p>Gateway rejected the request.</p></html>', 'text/html; charset=utf-8', 'html'),
    (b'Gateway rejected the request.', 'text/plain', 'plain_text'),
    # Body classification comes from bytes, independently of declared MIME.
    (b'<html><title>Bad Request</title></html>', 'application/json', 'html'),
])
def test_real_widget_http_400_diagnostics(caplog, body, media, kind):
    caplog.set_level(logging.WARNING, logger='backend.app')
    sent = []
    def handle(request):
        sent.append(request)
        headers = {'x-request-id': 'req_offline_widget', 'authorization': 'Bearer response-secret'}
        if media:
            headers['content-type'] = media
        return httpx.Response(400, content=body, headers=headers)
    def sdk(**kwargs):
        return AsyncOpenAI(base_url='https://offline.test/v1', organization='offline', project='offline',
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle), trust_env=False), **kwargs)
    config = configuration()
    api = TestClient(create_app(config, {'openai': OpenAIProvider(config)}))
    with patch('backend.app.AsyncOpenAI', side_effect=sdk):
        # Discovery succeeds without a provider request.
        assert api.get('/api/models?provider=openai').status_code == 200
        assert not sent
        response = api.post('/api/chat', json={'provider': 'openai', 'model': 'gpt-4.1-mini', 'message': 'Hello'})
    assert response.status_code == 502
    assert response.json()['code'] == 'provider_error'
    assert len(sent) == 1
    event, = records(caplog)
    assert (event['provider'], event['model']) == ('openai', 'gpt-4.1-mini')
    diagnostic = event['diagnostic']
    assert diagnostic['exception_class'] == 'BadRequestError'
    assert diagnostic['http_status'] == 400
    assert diagnostic['request_id'] == 'req_offline_widget'
    assert diagnostic['response_content_type'] == (media.split(';')[0] if media else None)
    assert diagnostic['response_body_bytes'] == len(body)
    assert diagnostic['response_body_kind'] == kind
    if not body:
        # The SDK's synthetic "Error code: 400" isn't a server explanation.
        assert diagnostic['provider_message'] is None
        assert diagnostic['provider_message_source'] is None
    if kind == 'json':
        assert diagnostic['provider_code'] == 'unsupported_parameter'
        assert diagnostic['parameter'] == 'max_output_tokens'
        assert 'Unsupported parameter' in diagnostic['provider_message']
    assert event['connection']['destination_source'] == 'exception_request'
    assert event['connection']['configured_destination'] == 'custom_endpoint'
    assert not event['connection']['proxy_route_verified']
    assert 'response-secret' not in caplog.text
    assert 'offline-placeholder' not in caplog.text
    assert 'offline.test' not in caplog.text
    assert 'diagnostic' not in response.text
    assert 'BadRequestError' not in response.text


@pytest.mark.parametrize('failure,public_code,status,category', [
    (httpx.ConnectError('PRIVATE connection details'), 'provider_unavailable', 503, 'transport'),
    (httpx.ReadTimeout('PRIVATE timeout details'), 'timeout', 504, 'timeout'),
    (ValueError('PRIVATE response'), 'provider_error', 502, 'internal'),
    (KeyError('PRIVATE response'), 'provider_error', 502, 'internal'),
])
def test_widget_other_failures_remain_distinct_and_private(caplog, failure, public_code, status, category):
    class Failing:
        async def reply(self, model, messages):
            raise failure
    api = TestClient(create_app(configuration(), {'openai': Failing()}))
    response = api.post('/api/chat', json={'provider': 'openai', 'model': 'gpt-4.1-mini', 'message': 'Hello'})
    event, = records(caplog)
    assert response.status_code == status
    assert response.json()['code'] == public_code
    assert event['diagnostic']['exception_class'] == type(failure).__name__
    assert event['diagnostic']['category'] == category
    assert event['diagnostic']['response_body_kind'] == 'unavailable'
    assert event['diagnostic']['response_body_bytes'] is None
    assert 'PRIVATE' not in caplog.text + response.text


def test_empty_reply_is_distinct_from_provider_rejection(caplog):
    class Empty:
        async def reply(self, model, messages):
            return ''
    api = TestClient(create_app(configuration(), {'openai': Empty()}))
    response = api.post('/api/chat', json={'provider': 'openai', 'model': 'gpt-4.1-mini', 'message': 'Hello'})
    event, = records(caplog)
    assert response.status_code == 502
    assert response.json()['code'] == event['public_code'] == 'empty_response'
    assert event['diagnostic']['stage'] == 'provider_response'
    assert event['diagnostic']['http_status'] is None


def test_app_redacts_request_echoes_and_credentials(caplog):
    body = {'error': {'message': 'Rejected payload: PRIVATE CUSTOMER MESSAGE Authorization: Bearer private-token sk-test-secret'}}
    def sdk(**kwargs):
        return AsyncOpenAI(base_url='https://offline.test/v1', organization='offline', project='offline',
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(
                               lambda r: httpx.Response(400, json=body)), trust_env=False), **kwargs)
    config = configuration()
    api = TestClient(create_app(config, {'openai': OpenAIProvider(config)}))
    with patch('backend.app.AsyncOpenAI', side_effect=sdk):
        response = api.post('/api/chat', json={'provider':'openai', 'model':'gpt-4.1-mini', 'message':'PRIVATE CUSTOMER MESSAGE'})
    assert response.status_code == 502
    event, = records(caplog)
    assert event['diagnostic']['provider_message_redacted']
    for value in ['PRIVATE CUSTOMER MESSAGE', 'private-token', 'sk-test-secret', 'offline-placeholder']:
        assert value not in caplog.text + response.text


def test_connection_metadata_omits_configuration_values(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'SECRET KEY VALUE')
    monkeypatch.setenv('OPENAI_CUSTOM_HEADERS', 'Authorization: SECRET HEADER')
    monkeypatch.setenv('OPENAI_BASE_URL', 'https://user:SECRET-PASSWORD@private.test/private-token?key=SECRET')
    monkeypatch.setenv('HTTPS_PROXY', 'http://user:SECRET-PROXY@proxy.test:8080')
    data = connection_metadata('openai', credential_source='sdk_environment')
    assert data['environment_present']['OPENAI_API_KEY']
    assert data['environment_present']['OPENAI_CUSTOM_HEADERS']
    assert data['configured_destination'] == 'custom_endpoint'
    assert data['endpoint_path'] == 'custom_path_omitted'
    assert data['trust_env']
    assert 'https' in data['system_proxy_schemes']
    assert 'SECRET' not in json.dumps(data)
    assert 'private.test' not in json.dumps(data)
    assert 'proxy.test' not in json.dumps(data)
    assert not connection_metadata('ollama', credential_source='none')['trust_env']


def test_unread_body_is_not_reported_as_empty():
    response = httpx.Response(400, stream=httpx.ByteStream(b'not yet read'))
    assert response_metadata(response)['response_body_kind'] == 'unavailable'
    assert response_metadata(response)['response_body_bytes'] is None


def test_shared_experiment_extractor_records_empty_sdk_error():
    async def run():
        async with AsyncOpenAI(api_key='offline-placeholder', base_url='https://offline.test/v1',
                organization='offline', project='offline', max_retries=0,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda r: httpx.Response(400, content=b'')), trust_env=False)) as sdk:
            try:
                await sdk.responses.create(model='gpt-4.1-mini', input='Hello', store=False)
            except Exception as exc:
                return exception_failure(exc, 'provider_request').data()
        raise AssertionError('expected rejection')
    data = asyncio.run(run())
    assert data['response_body_kind'] == 'empty'
    assert data['response_body_bytes'] == 0
    assert data['http_status'] == 400
    assert data['exception_class'] == 'BadRequestError'
    assert data['provider_message'] is None


@pytest.mark.parametrize('process_override', [False, True])
def test_settings_credential_precedence_without_real_dotenv(tmp_path, monkeypatch, process_override):
    # Deliberately use a temporary .txt fixture, never the project's .env.
    fixture = tmp_path / 'settings-fixture.txt'
    fixture.write_text('OPENAI_API_KEY=offline-file-placeholder\n', encoding='utf-8')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_ADMIN_KEY', raising=False)
    if process_override:
        monkeypatch.setenv('OPENAI_API_KEY', 'offline-process-placeholder')
    config = Settings(_env_file=fixture)
    assert config.openai_api_key == ('offline-process-placeholder' if process_override else 'offline-file-placeholder')
    if not process_override:
        # Pydantic reads the file into settings; it does not export keys to the SDK.
        import os
        assert 'OPENAI_API_KEY' not in os.environ
        with pytest.raises(OpenAIError):
            AsyncOpenAI()


def test_explicit_settings_override_process_value_in_programmatic_tests(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'offline-process-placeholder')
    config = Settings(_env_file=None, openai_api_key='offline-explicit-placeholder')
    assert config.openai_api_key == 'offline-explicit-placeholder'
