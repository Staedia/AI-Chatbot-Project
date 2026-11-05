"""Paired interpretation/evidence contracts or explicit opt-in live conversations."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from backend.conversation import prepare, commit, StateCodec
from backend.evaluations.document_retrieval.__main__ import FIXTURES
from backend.knowledge import KnowledgeStore
from backend.pipeline import retrieve
from backend.responses import fallback
from backend.reasoning import bounded_history
from backend.experiments.baseline import run_baseline
from backend.experiments.providers import LiveProvider, measurements
from backend.provider_diagnostics import exception_failure

ROOT = Path(__file__).parent


def observed(result):
    return {'operations':result.request.operations, 'subject':result.request.subject_id,
        'target':result.request.target_id, 'selected':[e.id for e in result.entries],
        'constraints':result.constraints, 'clarification':result.reason in {'ambiguous_reference','ambiguous','ambiguous_currency'},
        'candidates':result.request.candidate_ids, 'scope':result.request.scope.mode}


def check(actual, expected):
    return [k for k,v in expected.items() if
            (set(actual[k]) != set(v) if k in {'operations','selected','candidates'} else actual[k] != v)]


async def evaluate(cases, *, live=False, provider='openai', model='gpt-4.1-mini', allow_paid=False):
    rows = []
    for case in cases:
        store = KnowledgeStore(FIXTURES[case['fixture']])
        for arm in ('baseline','candidate'):
            codec, conversation_id, token, history = StateCodec(store.path.resolve()), uuid4(), None, []
            trace, error, calls = [], None, []
            for question, scripted in case['turns']:
                current = LiveProvider(provider,model,allow_live=True,allow_paid=allow_paid) if live else None
                try:
                    entries = store.list()
                    effective = question
                    if arm == 'candidate':
                        state, revision, _ = codec.decode(token,conversation_id,provider,model,entries)
                        result,effective = prepare(entries,question,state)
                    else:
                        result = retrieve(entries,question,history)
                    if current:
                        answer = await run_baseline(store,question,history,current,model,
                                                    retrieval=result,effective_question=effective)
                        reply,mode = answer['reply'],answer['mode']
                    else:
                        reply,mode = scripted or fallback(result,effective), 'scripted_history_or_deterministic_recovery'
                    if arm == 'candidate':
                        token,_ = codec.encode(commit(entries,result,question,reply),conversation_id,provider,model,revision+1)
                    trace.append({'question':question, 'effective_question':effective,'reply':reply,'mode':mode,
                        'answer_guardrail_failed': mode in {'repaired','recovery'} if live else None,
                        **observed(result), 'facts':[f.model_dump(mode='json') for f in result.answer.facts],
                        'extrema':result.answer.extrema})
                    history = bounded_history(history+[{'role':'user','content':question},{'role':'assistant','content':reply[:2000]}])
                except Exception as exc:
                    error = exception_failure(exc,'workflow').data()
                    break
                finally:
                    if current:
                        calls.extend(current.calls)
            actual = {k:trace[-1][k] for k in case['expect']} if trace else {}
            failures = check(actual,case['expect']) if not error else []
            interpretation = any(k in failures for k in ('operations','subject','target','constraints','candidates','scope','clarification'))
            rows.append({'id':case['id'],'fixture':case['fixture'],'arm':arm,'live':live,
                'expected':case['expect'],'actual':actual,'failed_expectations':failures,
                'failure_category':error['category'] if error else 'interpretation' if interpretation else 'retrieval' if failures else None,
                'operational_error':error, 'contract_passed':not error and not failures,
                'answer_quality':'manual_review_required' if live else 'not_evaluated',
                'answer_guardrail_failed_turns':sum(t['answer_guardrail_failed'] is True for t in trace) if live else None,
                'trace':trace,**measurements(calls)})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--allow-paid',action='store_true')
    parser.add_argument('--provider',choices=['openai','ollama'],default='openai')
    parser.add_argument('--model',default='gpt-4.1-mini')
    parser.add_argument('--case')
    parser.add_argument('--split',choices=['development','reserved'],default='development')
    parser.add_argument('--output',type=Path,default=Path('.qa/conversation-state/development.json'))
    args = parser.parse_args(argv)
    if args.live and args.provider == 'openai' and not args.allow_paid:
        parser.error('OpenAI live evaluation requires --allow-paid; no provider was called.')
    path = ROOT / (args.split + '.json')
    cases = json.loads(path.read_text())
    if args.case:
        cases = [c for c in cases if c['id'] == args.case]
    if not cases:
        parser.error('No matching cases')
    rows = asyncio.run(evaluate(cases,live=args.live,provider=args.provider,model=args.model,allow_paid=args.allow_paid))
    summary = {arm:{'passed':sum(r['contract_passed'] for r in rows if r['arm']==arm),
                   'cases':sum(r['arm']==arm for r in rows)} for arm in ('baseline','candidate')}
    artifact = {'evaluation':'live_conversations' if args.live else 'scripted_history_and_language_interpreter',
        'case_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'merchant_sha256':{name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in FIXTURES.items()},
        'limitations':['No supplied interpretation plans: both parsers read customer language.',
            'Offline assistant messages are supplied history doubles, not model output.',
            'No answer-quality improvement follows from interpretation/evidence contracts.',
            'Exact selected-ID assertions include retrieval noise failures.',
            'Live answers and recovery require independent manual factual review.'],
        'summary':summary,'rows':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(artifact,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2));print('Results:',args.output)


if __name__ == '__main__':
    main()
