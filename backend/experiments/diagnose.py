"""One opt-in provider request, no answer repair or workflow execution; metadata-only output."""
import argparse
import asyncio
import json
from pathlib import Path
from backend.knowledge import KnowledgeStore, DEFAULT_PATH
from backend.experiments.baseline import baseline_messages
from backend.experiments.evaluate import load_cases, diagnostics_for
from backend.experiments.providers import LiveProvider, ModelError, measurements
from backend.experiments.diagnostics import exception_failure
from backend.experiments.workflow import Workflow
from backend.experiments.schema import Memory


async def probe(provider,model,stage,question,store):
    result={}
    try:
        if stage=='compose':
            _,messages=baseline_messages(store,question,[])
            await provider.reply(model,messages)
        else:
            result=await Workflow(provider,model,graph=False).interpret({
                'entries':store.list(),'memory':Memory(),'history':[],'question':question,'diagnostics':[]})
    except Exception as exc:
        result={'error':exception_failure(exc,'workflow').code,'diagnostics':[exception_failure(exc,'workflow').data()]}
    diagnostics=diagnostics_for(result,provider.calls)
    return {'schema_version':2,'diagnostic_stage':stage,'quality_evaluation':False,
        'request_completed':not diagnostics and not result.get('error'),
        'diagnostics':diagnostics,**measurements(provider.calls)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--allow-paid',action='store_true')
    parser.add_argument('--provider',choices=['openai','ollama'],default='openai')
    parser.add_argument('--model',default='gpt-4.1-mini')
    parser.add_argument('--stage',choices=['compose','interpret'],default='compose')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    args.output=args.output or Path('.qa/workflow-experiment')/f'{args.provider}-{args.stage}-diagnostic.json'
    try:
        provider=LiveProvider(args.provider,args.model,allow_live=args.live,allow_paid=args.allow_paid)
    except ModelError as exc:
        parser.error(str(exc))
    case=next(c for c in load_cases('development') if c['id']=='shipping-attribute-swap')
    result=asyncio.run(probe(provider,args.model,args.stage,case['turns'][0]['question'],KnowledgeStore(DEFAULT_PATH)))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
    print('Diagnostic file:',args.output)
    return 0 if result['request_completed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
