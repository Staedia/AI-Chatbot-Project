"""Safe development metadata and bounded, conservatively redacted HTTP error excerpts."""
from dataclasses import asdict, dataclass, field
import asyncio
import json
import html
import re
import os
from urllib.parse import urlsplit
from urllib.request import getproxies
import httpx
from openai import APIConnectionError, APITimeoutError, APIStatusError, APIResponseValidationError
from pydantic import ValidationError


OPERATIONAL = {'provider_http', 'transport', 'timeout', 'cancelled', 'configuration',
               'provider_response', 'data', 'internal'}
UNCLASSIFIED = {'unclassified_call_failure'}
OUTPUT_FAILURES = {'invalid_model_output', 'schema_validation', 'refusal', 'incomplete_output'}

# Error fields are untrusted too. Accept identifiers, not arbitrary text, paths or URLs.
FIELD_NAMES = set('model input messages role content text format schema json_schema name strict properties required items anyOf allOf additionalProperties default defs type minimum maximum minimum_inclusive maximum_inclusive currency intent tasks kind entity_ids query relation order_total budget action value categories_action categories scope scope_ids subject_id target_id candidate_ids needs_clarification parts task_index max_output_tokens max_tokens temperature top_p store stream options num_predict think response_format api_key authorization tools tool_choice service_tier'.split())
MAX_MESSAGE_SCAN=8192
MAX_PROVIDER_MESSAGE=512


def response_metadata(response):
    """Describe bytes actually received, never headers/body dumps or inferred origin."""
    result = {'response_content_type': None, 'response_body_bytes': None,
              'response_body_kind': 'unavailable'}
    if response is None:
        return result
    media = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if media:
        result['response_content_type'] = media if media in {
            'application/json', 'application/problem+json', 'text/html', 'text/plain',
            'application/octet-stream'} else 'other'
    try:
        content = response.content
    except (AttributeError, RuntimeError, httpx.HTTPError):
        return result
    result['response_body_bytes'] = len(content)
    if not content:
        result['response_body_kind'] = 'empty'
        return result
    try:
        text = content[:MAX_MESSAGE_SCAN].decode('utf-8-sig').strip()
    except UnicodeDecodeError:
        result['response_body_kind'] = 'binary'
        return result
    if re.search(r'<(?:!doctype|html|head|title|body)\b', text, re.I):
        kind = 'html'
    else:
        try:
            json.loads(text)
            kind = 'json'
        except ValueError:
            kind = 'json_like' if len(content) > MAX_MESSAGE_SCAN and text.startswith(('{', '[')) else 'plain_text'
    result['response_body_kind'] = kind
    return result


def connection_metadata(provider, *, credential_source, endpoint=None, exc=None):
    """Configuration observed in the calling process; this does not prove upstream identity.

    No environment values, custom hostnames/paths, proxy addresses or header values
    are recorded. HTTPX can also inherit Windows system proxies through getproxies.
    """
    request = None
    if exc is not None:
        try:
            request = getattr(exc, 'request', None)
        except RuntimeError:
            pass
    source = 'exception_request' if request is not None else 'configuration'
    endpoint = str(request.url) if request is not None else endpoint
    if endpoint is None:
        endpoint = os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1') if provider == 'openai' else ''
    try:
        url = urlsplit(str(endpoint))
        host = url.hostname
        destination = 'official_openai' if host == 'api.openai.com' else 'loopback' if host in {'localhost', '127.0.0.1', '::1'} else 'custom_endpoint'
        path = url.path if url.path in {'', '/', '/v1', '/v1/', '/v1/responses', '/api/chat', '/api/tags'} else 'custom_path_omitted'
        scheme = url.scheme if url.scheme in {'http', 'https'} else 'other'
    except ValueError:
        destination, path, scheme = 'invalid_endpoint', None, 'other'
    names = ['OPENAI_API_KEY', 'OPENAI_ADMIN_KEY', 'OPENAI_BASE_URL', 'OPENAI_ORG_ID',
             'OPENAI_PROJECT_ID', 'OPENAI_CUSTOM_HEADERS', 'HTTP_PROXY', 'HTTPS_PROXY',
             'ALL_PROXY', 'NO_PROXY', 'SSL_CERT_FILE', 'SSL_CERT_DIR']
    try:
        proxies = getproxies() if provider == 'openai' else {}
        proxy_schemes = [name for name in ('http', 'https', 'all') if proxies.get(name)]
        bypass_present = bool(proxies.get('no'))
    except OSError:
        proxy_schemes, bypass_present = None, None
    return {'credential_source': credential_source, 'trust_env': provider == 'openai',
            'configured_destination': destination, 'destination_source': source,
            'scheme': scheme, 'endpoint_path': path,
            'environment_present': {name: name in os.environ or name.lower() in os.environ for name in names},
            'system_proxy_schemes': proxy_schemes, 'proxy_bypass_configured': bypass_present,
            'proxy_route_verified': False}


def error_body_info(exc):
    """Read only known error fields; never turn a dictionary/request into a message."""
    nodes=[]
    messages=[]
    structured=False
    def add(body,source):
        nonlocal structured
        if isinstance(body,dict):
            structured=True
            error=body.get('error')
            candidates=[(error,source+'.error'),(body,source)] if isinstance(error,dict) else [(body,source)]
            for node,path in candidates:
                nodes.append(node)
                for key in ['message','detail','error_description']:
                    if isinstance(node.get(key),str):
                        messages.append((node[key],path+'.'+key))
            if isinstance(error,str):
                messages.append((error,source+'.error'))
        elif isinstance(body,str) and body.strip():
            if body.lstrip().startswith(('{','[')):
                structured=True
                if len(body)<=MAX_MESSAGE_SCAN:
                    try:
                        add(json.loads(body),source)
                    except ValueError:
                        pass
            else:
                messages.append((body,source+'.text'))
        elif isinstance(body,list):
            structured=True
    add(getattr(exc,'body',None),'exception.body')
    response=getattr(exc,'response',None)
    if response is not None:
        try:
            content=response.content
            if len(content)<=MAX_MESSAGE_SCAN:
                try:
                    add(response.json(),'response.body')
                except ValueError:
                    add(content.decode('utf-8',errors='replace'),'response.body')
            elif not messages:
                # Never decode/log a complete oversized response. HTML is reduced below.
                add(content[:MAX_MESSAGE_SCAN].decode('utf-8',errors='replace'),'response.body')
        except (AttributeError,RuntimeError,httpx.HTTPError):
            pass
    if not messages and not structured and response_metadata(response)['response_body_kind'] == 'unavailable':
        message=getattr(exc,'message',None)
        if isinstance(message,str) and not re.fullmatch(r'Error code: \d{3}', message):
            add(message,'exception')
    def value(*keys):
        return next((node[key] for node in nodes for key in keys if node.get(key) is not None),None)
    # The SDK can unwrap `error: "Bad Request"` and leave a more useful outer
    # message behind. Prefer explicit message fields over that generic text.
    messages.sort(key=lambda item:0 if item[1].endswith(('.message','.detail','.error_description')) else 1)
    return {'code':value('code','error_code'),'param':value('param','parameter'),
            'type':value('type'),'request_id':value('request_id','requestId'),
            'message':messages[0] if messages else (None,None)}


def sanitize_provider_message(value,request_messages=()):
    """Bound work/output, remove echoes and likely secrets before truncating for display."""
    if not isinstance(value,str) or not value.strip():
        return None,False,False
    truncated=len(value)>MAX_MESSAGE_SCAN
    text=value[:MAX_MESSAGE_SCAN]
    if re.search(r'<(?:!doctype|html)\b',text,re.I):
        headings=re.findall(r'<(?:title|h1)[^>]*>(.*?)</(?:title|h1)>',text,re.I|re.S)[:2]
        paragraphs=re.findall(r'<p\b[^>]*>(.*?)</p>',text,re.I|re.S)[:2]
        text=' '.join(headings+paragraphs) or '[redacted HTML error body]'
    text=html.unescape(re.sub(r'<[^>]*>',' ',text))
    text=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',text)
    text=''.join(c if c.isprintable() or c.isspace() else ' ' for c in text)
    before=text
    # A message can echo the input. Cut the echo rather than retaining a truncated
    # prompt prefix. Request data is used transiently for redaction, never recorded.
    positions=[]
    for message in request_messages:
        content=message.get('content') if isinstance(message,dict) else None
        if not isinstance(content,str):
            continue
        fragments=[content[:128],*[line[:128] for line in content.splitlines()[:30] if len(line)>=16]]
        for fragment in fragments:
            if len(fragment)>=4:
                position=text.find(fragment)
                if position>=0:
                    positions.append(position)
    if positions:
        text=text[:min(positions)]+'[redacted request content]'
    text=re.sub(r'''[\[{]\s*["'](?:model|input|messages|headers|prompt|content)["']\s*:.*''',
                '[redacted request object]',text,flags=re.I|re.S)
    text=re.sub(r'(?i)\b(?:sk|pk)[-_][A-Za-z0-9_.-]+','[redacted credential]',text)
    text=re.sub(r'(?i)\b(Bearer|Basic)\s+[^\s,;"\']+',r'\1 [redacted]',text)
    text=re.sub(r'(?im)\b((?:cookie|set-cookie|proxy-authorization|x-api-key)\s*:)\s*[^\r\n]+',r'\1 [redacted]',text)
    text=re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+','[redacted token]',text)
    text=re.sub(r'(?i)\b((?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|secret|authorization)(?:\s+(?:provided|value))?\s*(?::|=|\bis\b)\s*)([^\s,;]+)',
                lambda m:m[1]+(m[2] if m[2].lower() in {'invalid','missing','required','unsupported'} else '[redacted]'),text)
    text=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','[redacted email]',text)
    text=re.sub(r'https?://[^\s<>"\']+','[redacted URL]',text,flags=re.I)
    text=re.sub(r'(?i)\b[A-Z]:[\\/][^\s"\']+|/(?:home|Users|var|etc|tmp)/[^\s"\']+','[redacted path]',text)
    text=re.sub(r'(?<!\w)\+?\d(?:[\d ()-]*\d){7,}(?!\w)','[redacted number]',text)
    def redact_dump(match):
        # "Invalid input: expected an array" is an explanation, not an input dump.
        technical=match[1].lower().startswith('input') and re.match(r'(?:expected|must|should|requires?|unsupported|invalid|missing|cannot|exceeds?)\b',match[2],re.I)
        return match[0] if technical else match[1]+' [redacted request content]'
    text=re.sub(r'(?i)\b((?:request body|payload|headers|prompts?|messages?|input|customer content)\s*[:=])\s*(.*)',redact_dump,text,flags=re.S)
    text=re.sub(r'(?i)\b(request\s*[:=])\s*[{\[].*',r'\1 [redacted request content]',text,flags=re.S)
    # Preserve quoted parameter/type names; redact quoted data rather than guessing PII.
    safe_words={'system','user','assistant','developer','tool','string','object','array','integer','number','boolean','null','true','false',
                'x-stainless-raw-response','content-type','application/json','/v1/responses','/api/chat','/api/tags'}
    text=re.sub(r'(["\'`])([^"\'`\n]*)\1',
        lambda m:m[0] if parameter(m[2]) or m[2] in safe_words else '[redacted quoted value]',text)
    text=re.sub(r'\s+',' ',text).strip()
    redacted=text!=re.sub(r'\s+',' ',before).strip()
    truncated=truncated or len(text)>MAX_PROVIDER_MESSAGE
    if len(text)>MAX_PROVIDER_MESSAGE:
        text=text[:MAX_PROVIDER_MESSAGE-3]+'...'
    return text or None,redacted,truncated


def identifier(value):
    if not isinstance(value, str) or re.search(r'sk[-_]|bearer|secret|password|token=', value, re.I):
        return None
    return value if re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,79}', value) else None


def request_id(value):
    if not isinstance(value, str) or re.search(r'sk[-_]|bearer|secret|password', value, re.I):
        return None
    return value if re.fullmatch(r'(?:req[_-][A-Za-z0-9_-]{1,128}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})', value) else None


def parameter(value):
    if not isinstance(value, str) or len(value)>240:
        return None
    words = re.findall(r'[A-Za-z_$][A-Za-z0-9_$]*|\d+',value)
    if not words or not re.fullmatch(r'[A-Za-z0-9_.$\[\]-]+',value):
        return None
    if not all(word.isdecimal() or word.lstrip('$') in FIELD_NAMES for word in words):
        return None
    return value


@dataclass
class Failure:
    category: str
    code: str
    stage: str
    exception_class: str | None = None
    http_status: int | None = None
    provider_code: str | None = None
    parameter: str | None = None
    request_id: str | None = None
    cause_class: str | None = None
    validation_issues: list[dict] = field(default_factory=list)
    output_reason: str | None = None
    provider_message: str | None = None
    provider_message_source: str | None = None
    provider_message_redacted: bool = False
    provider_message_truncated: bool = False
    provider_type: str | None = None
    metadata_redacted_fields: list[str] = field(default_factory=list)
    response_content_type: str | None = None
    response_body_bytes: int | None = None
    response_body_kind: str = 'unavailable'

    def data(self):
        return asdict(self)


class ModelError(ValueError):
    """Only our safe code and metadata cross the provider/workflow boundary."""
    def __init__(self,code,*,category='configuration',stage='client_setup',diagnostic=None):
        safe_code=identifier(code) or 'redacted_error'
        self.diagnostic=diagnostic or Failure(category,safe_code,stage)
        super().__init__(self.diagnostic.code)


def exception_failure(exc,stage,*,http_status=None,provider_code=None,param=None,req_id=None,request_messages=()):
    if isinstance(exc,ModelError):
        return exc.diagnostic
    category,code = 'internal','internal_error'
    if stage=='data':
        category,code='data','merchant_data_error'
    elif isinstance(exc,(TimeoutError,APITimeoutError,httpx.TimeoutException)):
        category,code='timeout','provider_timeout'
    elif isinstance(exc,asyncio.CancelledError):
        category,code='cancelled','request_cancelled'
    elif isinstance(exc,(APIConnectionError,httpx.TransportError)):
        category,code='transport','provider_transport_error'
    elif isinstance(exc,(APIStatusError,httpx.HTTPStatusError)):
        category,code='provider_http','provider_http_error'
    elif isinstance(exc,APIResponseValidationError):
        category,code='provider_response','invalid_response_envelope'
    elif stage=='client_setup':
        category,code='configuration','client_setup_error'
    elif isinstance(exc,json.JSONDecodeError):
        category,code=('invalid_model_output','invalid_model_output') if stage=='model_output' else ('provider_response','invalid_response_json')
    elif stage in {'provider_request','client_request'} and isinstance(exc,(TypeError,ValueError)):
        category,code='configuration','invalid_client_request'
    elif stage=='provider_response' and isinstance(exc,(TypeError,ValueError,KeyError)):
        category,code='provider_response','invalid_response_envelope'
    elif isinstance(exc,ValidationError):
        json_invalid=any(e['type']=='json_invalid' for e in exc.errors(include_input=False,include_context=False,include_url=False))
        category,code=('invalid_model_output','invalid_model_output') if json_invalid else ('schema_validation','output_schema_validation_failed')
    response=getattr(exc,'response',None)
    status=getattr(exc,'status_code',None) or getattr(response,'status_code',None) or http_status
    body=error_body_info(exc) if category=='provider_http' else {}
    raw_code=getattr(exc,'code',None) or provider_code or body.get('code')
    raw_param=getattr(exc,'param',None) or param or body.get('param')
    raw_id=getattr(exc,'request_id',None) or req_id or body.get('request_id')
    if raw_id is None and response is not None:
        raw_id=response.headers.get('x-request-id')
    failure=Failure(category,code,stage,exception_class=identifier(type(exc).__name__),
        http_status=status if isinstance(status,int) and 100<=status<=599 else None,
        provider_code=identifier(raw_code),parameter=parameter(raw_param),request_id=request_id(raw_id),
        cause_class=identifier(type(exc.__cause__).__name__) if exc.__cause__ else None)
    for name, value in response_metadata(response).items():
        setattr(failure, name, value)
    for name,raw in [('provider_code',raw_code),('parameter',raw_param),('request_id',raw_id)]:
        if raw is not None and getattr(failure,name) is None:
            failure.metadata_redacted_fields.append(name)
    if category=='provider_http':
        failure.provider_type=identifier(getattr(exc,'type',None) or body.get('type'))
        message,source=body['message']
        failure.provider_message,failure.provider_message_redacted,failure.provider_message_truncated=sanitize_provider_message(message,request_messages)
        failure.provider_message_source=source if failure.provider_message else None
    if isinstance(exc,ValidationError):
        failure.validation_issues=[{
            'location':[part if isinstance(part,int) or part in FIELD_NAMES else '<redacted>' for part in e['loc']],
            'type':identifier(e['type']),
        } for e in exc.errors(include_input=False,include_context=False,include_url=False)[:5]]
    return failure
