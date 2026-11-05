"""Explicit opt-in, bounded local debug artifacts. No prompts, history or tokens.

This is development instrumentation, not a production audit log or PII detector.
Only fictional test data should be used with draft recording enabled.
"""
import json
import logging
import re
import math
from pathlib import Path

logger=logging.getLogger(__name__)


def rejected_arguments(name,raw,entries):
    """Bounded structural projection, even for rejected calls. Never raw prose.

    Preserve enum/scope combinations and known merchant references. Unknown ID
    strings, discovery queries, unknown fields and malformed JSON are not echoed.
    """
    if isinstance(raw,str):
        if len(raw)>4000:return {'encoding':'over_limit','characters':len(raw)}
        try:raw=json.loads(raw)
        except (ValueError,RecursionError):return {'encoding':'invalid_json','characters':len(raw)}
    if not isinstance(raw,dict):return {'encoding':'not_an_object','type':type(raw).__name__}
    ids={e.id for e in entries}
    enum_keys={'scope','operation','view','requested_relation','currency'}
    list_keys={'product_ids','document_ids','supersedes','extremes'}
    numbers={'minimum','maximum','order_total'}
    def project(data,depth=0):
        if depth>1:return {'encoding':'over_nested'}
        result={}
        for key,value in list(data.items())[:20]:
            if key=='query':result[key]='[omitted]'
            elif key=='filters':result[key]=project(value,depth+1) if isinstance(value,dict) else None if value is None else '[invalid_type]'
            elif key in enum_keys:
                result[key]=value if value is None or isinstance(value,str) and re.fullmatch(r'[A-Za-z_]{1,40}',value) else '[invalid_value]'
            elif key in {'subject_id','target_id'}:
                result[key]=value if isinstance(value,str) and value in ids else '[unverified_reference]'
            elif key in list_keys:
                if value is None:result[key]=None
                elif isinstance(value,list):
                    result[key]=[v if isinstance(v,str) and (v in ids or key=='supersedes' and re.fullmatch(r'(?:current|prior)-\d{1,2}',v) or key=='extremes' and v in {'cheapest','most_expensive'}) else '[unverified_reference]' for v in value[:20]]
                else:result[key]='[invalid_type]'
            elif key in numbers:
                result[key]=value if value is None or type(value) in {int,float} and abs(value)<1e11 and math.isfinite(value) or isinstance(value,str) and re.fullmatch(r'\d{1,10}(?:\.\d{1,2})?',value) else '[invalid_value]'
            elif key in {'minimum_inclusive','maximum_inclusive'}:result[key]=value if type(value) is bool else '[invalid_type]'
            else:result.setdefault('unrecognized_fields',[]).append('[omitted]')
        return result
    return project(raw)


def redact(value):
    text=str(value)[:3000]
    patterns=[r'''(?i)["']?\b(?:authorization|api[_ -]?key|password|secret|access[_ -]?token|state[_ -]?token)["']?\s*[:=]\s*[^\r\n]+''',
              r'(?i)\bbearer\s+\S+',r'\bsk-[\w-]+',r'\b[A-Za-z0-9_-]{40,}\.[A-Za-z0-9_-]{30,}\b',
              r'\b[^\s@]+@[^\s@]+\.[^\s@]+\b',r'https?://\S+',
              r'(?<!\w)(?:\+?\d[ ()-]*){8,}(?!\w)',
              r'(?i)\b(?:my name is|customer name:|hello|dear|hi)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?',
              r'(?i)\b\d+\s+[\w ]{1,45}\s+(?:street|road|avenue|drive|lane)\b']
    for pattern in patterns:text=re.sub(pattern,'[redacted]',text)
    return text


def clean(value,depth=0):
    if depth>8:return '[bounded]'
    if isinstance(value,dict):
        return {redact(k)[:60]:('[omitted]' if re.search(r'(?i)token|secret|password|authorization|api.?key|^query$',str(k)) else clean(v,depth+1))
                for k,v in list(value.items())[:35]}
    if isinstance(value,list):return [clean(v,depth+1) for v in value[:20]]
    return redact(value) if isinstance(value,str) else value


def save_debug(directory,correlation,trace,drafts,result,elapsed_ms,*,metadata=None):
    if directory is None:return
    artifact={'correlation_id':correlation,'elapsed_ms':round(elapsed_ms,2),
              'mode':result.get('mode') if result else 'failed',
              'reason':result.get('answer_error') if result else 'exception',
              'model_calls':result.get('model_calls') if result else None,
              'tool_calls':result.get('tool_calls') if result else None,
              'trace':clean(trace),'drafts':[redact(d) for d in drafts[:3]]}
    if metadata:artifact['model_context']=clean(metadata)
    try:
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        # Bound total bytes by dropping large result bodies, keeping decisions.
        payload=json.dumps(artifact,ensure_ascii=False,indent=2)
        if len(payload.encode())>48000:
            artifact['results_omitted_for_size']=True
            artifact['trace']=[{k:v for k,v in t.items() if k!='result'} for t in artifact['trace']]
            payload=json.dumps(artifact,ensure_ascii=False,indent=2)
        if len(payload.encode())>48000:
            artifact.update(trace=[],trace_omitted_for_size=True,drafts=[d[:1000] for d in artifact['drafts']])
            payload=json.dumps(artifact,ensure_ascii=False,indent=2)
        (directory/(correlation+'.json')).write_text(payload,encoding='utf-8')
        logger.info('tool_debug correlation=%s mode=%s reason=%s',correlation,artifact['mode'],artifact['reason'])
    except (OSError,TypeError,ValueError):
        logger.warning('tool_debug_write_failed correlation=%s',correlation)
