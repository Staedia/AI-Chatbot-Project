"""Paired offline controls or explicitly opted-in live evaluations. No dotenv loading."""
import argparse
import asyncio
import hashlib
import json
import math
import platform
import re
import statistics
import time
from decimal import Decimal
from contextlib import nullcontext
from unittest.mock import patch
from pathlib import Path
from backend.knowledge import KnowledgeStore, DEFAULT_PATH
from backend.reasoning import bounded_history
from backend.experiments.baseline import run_baseline
from backend.experiments.providers import LiveProvider, ScriptedProvider, ScriptedTools, ModelError, measurements
from backend.experiments.workflow import Conversation, Workflow
from backend.experiments.diagnostics import OPERATIONAL, UNCLASSIFIED, OUTPUT_FAILURES, exception_failure

ROOT = Path(__file__).parent


FAILED_MODES={'provider_error','output_error','interpretation_error','timeout','data_error','internal_error'}


def diagnostics_for(result,calls):
    values=[call.diagnostic.data() for call in calls if call.diagnostic is not None]
    values+=result.get('diagnostics',[])
    unique={json.dumps(value,sort_keys=True):value for value in values}
    return list(unique.values())


def failure_categories(row):
    categories={d['category'] for d in row.get('diagnostics',[])}
    categories|={call['diagnostic']['category'] for call in row.get('calls',[]) if call.get('diagnostic')}
    if any(call.get('failed') and not call.get('diagnostic') for call in row.get('calls',[])):
        categories.add('unclassified_call_failure')
    return categories


def answer_evaluable(row):
    # Also works on v1 saved results: failed untyped calls are unknown failures,
    # never retrospectively asserted to be poor model answers or interpretations.
    return row.get('mode') not in FAILED_MODES and not failure_categories(row) & (OPERATIONAL|UNCLASSIFIED)


def score(reply, expected):
    """Independent fixture assertions, not the engine validator or a model judge.

    These report only labelled surface/meaning probes, never complete truthfulness.
    Unspecified statements require manual review in live evaluations.
    """
    text = reply.lower().replace('’',"'")
    for contraction,expanded in [("don't",'do not'),("can't",'cannot'),("isn't",'is not')]:
        text = text.replace(contraction,expanded)
    failures = [f'missing:{value}' for value in expected.get('contains',[]) if value.lower() not in text]
    for group in expected.get('any',[]):
        if not any(value.lower() in text for value in group):
            failures.append('missing_any:'+str(group))
    unsupported = [value for value in expected.get('forbidden',[]) if value.lower() in text]
    failures.extend('forbidden:'+value for value in unsupported)
    if expected.get('prefix') and not text.startswith(expected['prefix'].lower()):
        failures.append('wrong_yes_no_direction')
    # Independent, deliberately conservative price association probes. These do
    # not use the candidate's checker or its interpretation/evidence as an oracle.
    for fact in expected.get('prices',[]):
        title=fact['title'];value=Decimal(fact['value']);code=fact['currency']
        spans=[]
        for match in re.finditer(re.escape(title),reply,re.I):
            following=reply[match.end():]
            following=re.split(r'(?<!\d)[.;!\n]|[.;!\n](?!\d)',following,1)[0]
            following=re.split(r'\band\b',following,1,flags=re.I)[0]
            for amount in re.finditer(r'(?<![\w.])(?:(?P<prefix>[A-Z]{3}|[$€£])\s*)?(?P<value>\d+(?:\.\d+)?)\s*(?P<suffix>[A-Z]{3})?\b',following):
                prefix,suffix=amount['prefix'],amount['suffix']
                if not prefix and not suffix:continue
                currency=suffix or {'€':'EUR','£':'GBP','$':code}.get(prefix,prefix)
                spans.append((Decimal(amount['value']),currency))
        if not spans or spans[0]!=(value,code):failures.append('price_association:'+fact['title'])
    return {'correct':not failures,'failures':failures,'unsupported_claim_flags':unsupported}


async def evaluate(scenarios, *, live=False, provider='openai',model='gpt-4.1-mini',allow_paid=False,
                   arms=('baseline','graph','plain'),timeout=90,base_url='http://127.0.0.1:11434',prices=(None,None,None)):
    rows = []
    for scenario in scenarios:
        path = DEFAULT_PATH if scenario['merchant']=='forma' else ROOT/'fixtures'/f"{scenario['merchant']}.json"
        store = KnowledgeStore(path)
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            digest=None # The normal data path below records this as a data failure per arm.
        for arm in arms:
            history, conversation = [],None
            from backend.tool_candidate import ToolMemory
            tool_memory=ToolMemory()
            for turn_index,turn in enumerate(scenario['turns']):
                if turn.get('reset'):
                    history = []
                    if conversation:
                        conversation.reset()
                    tool_memory=ToolMemory()
                calls = LiveProvider(provider,model,allow_live=True,allow_paid=allow_paid,base_url=base_url,timeout=timeout) if live else ScriptedTools(turn.get('tool_steps',[]),turn.get('tool_answer','\n\n'.join(turn['parts']))) if arm=='tools' else ScriptedProvider(turn.get('proposal',{}),turn['parts'])
                setup_started = time.perf_counter()
                if arm not in {'baseline', 'document-baseline','tools'}:
                    if conversation is None:
                        workflow = Workflow(calls,model,graph=arm=='graph',timeout=timeout)
                        conversation = Conversation(workflow,store)
                    else:
                        conversation.workflow.provider = calls
                setup_ms = (time.perf_counter()-setup_started)*1000
                started = time.perf_counter()
                try:
                    # Evaluation-only arm: same public pipeline/adapter/prompts with
                    # the frozen pre-intervention document selector. Runs serially;
                    # never install this patch in a server or concurrent harness.
                    context = nullcontext()
                    if arm == 'document-baseline':
                        from backend.evaluations.document_retrieval.baseline_documents import select_documents
                        context = patch('backend.pipeline.select_documents', select_documents)
                    with context:
                        if arm=='tools':
                            from backend.tool_candidate import run as run_tools
                            async with asyncio.timeout(timeout):
                                support=await calls.tool_support(model)
                                result=await run_tools(calls,model,store.list(),turn['question'],history,tool_memory,timeout=timeout)
                                tool_memory=result['memory']
                                result['tool_support']=support
                        else:
                            result = await run_baseline(store,turn['question'],history,calls,model,timeout) if arm in {'baseline', 'document-baseline'} else await conversation.ask(turn['question'])
                    reply,mode = result['reply'],result['mode']
                    error = result.get('error')
                except Exception as exc:
                    diagnostic=exception_failure(exc,'workflow')
                    reply,error='The request could not be completed. Please try again.',diagnostic.code
                    mode='data_error' if diagnostic.category=='data' else 'provider_error' if diagnostic.category in OPERATIONAL-{'internal'} else 'output_error' if diagnostic.category in OUTPUT_FAILURES else 'internal_error'
                    result={'diagnostics':[diagnostic.data()]}
                elapsed = (time.perf_counter()-started)*1000
                diagnostics=diagnostics_for(result,calls.calls)
                eligible=answer_evaluable({'mode':mode,'diagnostics':diagnostics,'calls':measurements(calls.calls)['calls']})
                checked = score(reply,turn['expected']) if eligible else {'correct':None,'failures':[],'unsupported_claim_flags':[]}
                baseline_retrieval=result.get('retrieval')
                rows.append({'scenario':scenario['id'],'turn':turn_index,'split':scenario['split'],'merchant':scenario['merchant'],
                    'merchant_sha256':digest,'arm':arm,'provider':provider if live else 'oracle-plan-and-scripted-draft',
                    'model':model if live else None,'live':live,'question':turn['question'],'reply':reply,'mode':mode,'error':error,
                    'diagnostics':diagnostics,'end_to_end_success':mode not in FAILED_MODES,
                    'strict_completion_probe':checked['correct'] is True and mode not in FAILED_MODES|{'recovery','verified_recovery'},
                    'answer_error':result.get('answer_error'),
                    'invalid_tool_count':sum(t.get('category') in {'tool_selection','argument_validation','reference_validation'} and t.get('result',{}).get('error') in
                        {'invalid_tool_arguments','unsupported_tool','invalid_evidence_reference'} for t in result.get('trace',[]) if isinstance(t,dict)),
                    'answer_quality_evaluable':eligible,
                    'interpretation_evaluable':result.get('interpretation_evaluable',False),
                    'interpretation_validated':result.get('interpretation_validated'),
                    'trace':result.get('trace',[]),'latency_ms':elapsed,'setup_ms':setup_ms,
                    'tool_calls':result.get('tool_calls',0),'prior_tool_calls':result.get('prior_tool_calls',0),
                    'tool_support':result.get('tool_support'),'supplied_tool_plan':not live and arm=='tools',
                    'baseline_request':baseline_retrieval.request.model_dump(mode='json') if baseline_retrieval and baseline_retrieval.request else None,
                    'baseline_retrieval_reason':baseline_retrieval.reason if baseline_retrieval else None,
                    'baseline_source_ids':[e.id for e in baseline_retrieval.entries] if baseline_retrieval else None,
                    'baseline_answer_check_failures':result.get('answer_check_failures',[]),
                    'turn_failure_layer':None if checked['correct'] else
                        ('internal' if mode=='internal_error' else 'data' if mode=='data_error' else 'provider' if not eligible else 'tool_selection' if any(t.get('category') in {'tool_selection','argument_validation','reference_validation'} for t in result.get('trace',[]) if isinstance(t,dict)) else
                         'answer_validation' if any(t.get('category')=='answer_validation' for t in result.get('trace',[]) if isinstance(t,dict)) else 'answer_or_interpretation'),
                    'clarification':eligible and (mode=='clarification' or bool(re.search(r'which product|could you clarify|please (?:clarify|restate|specify)|(?:do|did) you mean',reply,re.I))),
                    **checked,**measurements(calls.calls,*prices)})
                history = bounded_history(history+[{'role':'user','content':turn['question']},{'role':'assistant','content':reply[:2000]}])
    return rows


def summarize(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row['arm'],row['split']),[]).append(row)
    result=[]
    for (arm,split),group in groups.items():
        quality=[r for r in group if answer_evaluable(r)]
        interpretations=[r for r in group if r.get('interpretation_evaluable') and r.get('interpretation_validated') is not None]
        counts={category:sum(category in failure_categories(row) for row in group) for category in sorted(set().union(*(failure_categories(row) for row in group)))}
        result.append({
        'arm':arm,'split':split,'turns':len(group),
        'end_to_end_success_rate':sum(r['mode'] not in FAILED_MODES for r in group)/len(group),
        'end_to_end_failed_turns':sum(r['mode'] in FAILED_MODES for r in group),
        'failure_categories':counts,
        'operational_failure_turns':sum(bool(failure_categories(r)&OPERATIONAL) for r in group),
        'unclassified_failure_turns':sum(bool(failure_categories(r)&UNCLASSIFIED) for r in group),
        'output_contract_failure_turns':sum(bool(failure_categories(r)&OUTPUT_FAILURES) for r in group),
        'answer_quality_turns':len(quality),'answer_quality_excluded_turns':len(group)-len(quality),
        'correct':sum(r['correct'] is True for r in quality) if quality else None,
        'correctness_rate':sum(r['correct'] is True for r in quality)/len(quality) if quality else None,
        'clarification_rate':sum(r['clarification'] for r in quality)/len(quality) if quality else None,
        'unsupported_claim_flag_rate':sum(bool(r['unsupported_claim_flags']) for r in quality)/len(quality) if quality else None,
        'recovery_rate':sum(r['mode'] in {'recovery','verified_recovery'} for r in group)/len(group),
        'strict_completion_probe_rate':sum(r.get('strict_completion_probe',False) for r in group)/len(group),
        'invalid_tool_count':sum(r.get('invalid_tool_count',0) for r in group),
        'invalid_tool_rate':sum(r.get('invalid_tool_count',0) for r in group)/max(1,sum(r.get('tool_calls',0) for r in group)),
        'interpretation_validation_turns':len(interpretations),
        'interpretation_validation_failure_rate':sum(r['interpretation_validated'] is False for r in interpretations)/len(interpretations) if interpretations else None,
        # Compatibility name now uses only post-schema plan-validation attempts.
        'interpretation_error_rate':sum(r['interpretation_validated'] is False for r in interpretations)/len(interpretations) if interpretations else None,
        'mean_model_calls':statistics.mean(r['model_calls'] for r in group),
        'p50_latency_ms':statistics.median(r['latency_ms'] for r in group),
        'p95_latency_ms':sorted(r['latency_ms'] for r in group)[max(0,math.ceil(.95*len(group))-1)],
        'estimated_api_cost_usd':sum(r['estimated_api_cost_usd'] for r in group) if all(r['estimated_api_cost_usd'] is not None for r in group) else None,
        })
    return result


def load_cases(split):
    names = ['development','heldout','adversarial'] if split=='all' else [split]
    cases = []
    for name in names:
        cases.extend(json.loads((ROOT/'cases'/f'{name}.json').read_text(encoding='utf-8')))
    return cases


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--allow-paid',action='store_true')
    parser.add_argument('--provider',choices=['openai','ollama'],default='openai')
    parser.add_argument('--model',default='gpt-4.1-mini')
    parser.add_argument('--split',choices=['development','heldout','adversarial','all'],default='development')
    parser.add_argument('--arms',nargs='+',choices=['baseline','document-baseline','graph','plain','tools'],default=None,
                        help='baseline is the current app; document-baseline freezes only the old document selector')
    parser.add_argument('--scenario',help='Run one named scenario')
    parser.add_argument('--suite',choices=['workflow','tools','tool-repair'],default='workflow')
    parser.add_argument('--max-turns',type=int,help='Evaluate only a bounded conversation prefix (not full completion)')
    parser.add_argument('--timeout',type=float,default=90)
    parser.add_argument('--ollama-url',default='http://127.0.0.1:11434')
    parser.add_argument('--input-usd-per-million',type=float)
    parser.add_argument('--output-usd-per-million',type=float)
    parser.add_argument('--cached-input-usd-per-million',type=float)
    parser.add_argument('--output',type=Path)
    args = parser.parse_args(argv)
    tools_suite=args.suite in {'tools','tool-repair'}
    args.arms=args.arms or (['baseline','tools'] if tools_suite else ['baseline','graph','plain'])
    if args.max_turns is not None and args.max_turns<1:parser.error('--max-turns must be positive')
    if args.output is None:
        args.output = Path('.qa/workflow-experiment')/('live-results.json' if args.live else 'offline-results.json')
    if 'graph' in args.arms:
        import importlib.util
        if importlib.util.find_spec('langgraph') is None:
            parser.error('Install the optional experiment lockfile, or choose --arms baseline plain.')
    if args.live and args.provider=='openai' and not args.allow_paid:
        parser.error('OpenAI live evaluation requires --allow-paid. No provider call was made.')
    if not 0<args.timeout<=180:
        parser.error('Timeout must be between 0 and 180 seconds')
    if any(value is not None and value<0 for value in [args.input_usd_per_million,args.output_usd_per_million,args.cached_input_usd_per_million]):
        parser.error('Token prices must be nonnegative')
    if tools_suite:
        names=['development','heldout'] if args.split=='all' else [args.split]
        if 'adversarial' in names:parser.error('Tools suite uses development and heldout splits.')
        cases=[c for name in names for c in json.loads((ROOT/'cases'/f'{args.suite}-{name}.json').read_text())]
    else:
        cases = load_cases(args.split)
    if args.scenario:
        cases = [case for case in cases if case['id']==args.scenario]
    if not cases:
        parser.error('No cases selected')
    if args.max_turns is not None:
        cases=[{**c,'turns':c['turns'][:args.max_turns]} for c in cases]
    try:
        rows = asyncio.run(evaluate(cases,live=args.live,provider=args.provider,model=args.model,allow_paid=args.allow_paid,
            arms=args.arms,timeout=args.timeout,base_url=args.ollama_url,
            prices=(args.input_usd_per_million,args.output_usd_per_million,args.cached_input_usd_per_million)))
    except ModelError as exc:
        parser.error(str(exc))
    artifact = {'schema_version':2,'evaluation':'live' if args.live else 'controlled_provider_doubles',
        'python':platform.python_version(),'model':args.model if args.live else None,
        'limitations':['Surface assertions are incomplete; manually review live replies.','Operational failures are excluded from answer quality; inspect end-to-end failures separately.','Interpretation validation measures plan admission, not semantic intent correctness.','Offline plans are oracle fixtures, not evidence of interpretation quality.','Graph/plain isolate orchestration; baseline/experiment bundle several interventions.','Local inference latency does not measure electricity/hardware cost.'],
        'case_hashes':{name:hashlib.sha256((ROOT/'cases'/(f'{args.suite}-{name}.json' if tools_suite else f'{name}.json')).read_bytes()).hexdigest() for name in (['development','heldout'] if tools_suite else ['development','heldout','adversarial'])},
        'suite':args.suite,'offline_tool_plans_supplied':not args.live and 'tools' in args.arms,
        'max_turns_per_scenario':args.max_turns,
        'summary':summarize(rows),
        'conversation_completion':[{'arm':arm,'scenario':scenario,
            'all_turns_passed':all(r['correct'] is True for r in rows if r['arm']==arm and r['scenario']==scenario),
            'all_strict_completion_probes_passed':all(r.get('strict_completion_probe',False) for r in rows if r['arm']==arm and r['scenario']==scenario),
            'turns':sum(r['arm']==arm and r['scenario']==scenario for r in rows)}
            for arm,scenario in dict.fromkeys((r['arm'],r['scenario']) for r in rows)],'rows':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(artifact,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(artifact['summary'],indent=2))
    print('Detailed synthetic-case results:',args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
