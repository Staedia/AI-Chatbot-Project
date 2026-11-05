"""Same baseline pipeline functions and two-attempt deadline; no FastAPI/global settings import."""
import asyncio
import re
from backend.knowledge import LexicalRetriever, evidence_message, CONFLICT
from backend.reasoning import bounded_history
from backend.responses import GROUNDING, violation, fallback, customer_text
from backend.profile import load_profile
from backend.experiments.diagnostics import ModelError, exception_failure


def baseline_messages(store,question,history,*,retrieval=None):
    try:
        result = retrieval if retrieval is not None else LexicalRetriever(store).search(question,bounded_history(history))
        profile=load_profile(store.path.with_name('merchant.json'))
    except (OSError,ValueError) as exc:
        raise ModelError('merchant_data_error',diagnostic=exception_failure(exc,'data')) from None
    messages = [{'role':'system','content':GROUNDING},*bounded_history(history),evidence_message(result,profile),{'role':'user','content':question}]
    return result,messages


async def run_baseline(store,question,history,provider,model,timeout=90,*,retrieval=None,effective_question=None):
    result,messages=baseline_messages(store,question,history,retrieval=retrieval)
    effective = effective_question or question
    if result.conflicts:
        return {'reply':CONFLICT,'mode':'conflict','retrieval':result}
    greeting = bool(re.fullmatch(r'\s*(hi|hello|hey|thanks|thank you)[!.\s]*',question,re.I))
    deadline = asyncio.get_running_loop().time()+timeout
    failed_checks=[]
    for attempt in range(2):
        reply = await asyncio.wait_for(provider.reply(model,messages),max(.001,deadline-asyncio.get_running_loop().time()))
        reason = violation(reply,result,effective,greeting)
        if reason:failed_checks.append(reason)
        if not reason and customer_text(reply,result):
            return {'reply':customer_text(reply,result),'mode':'generated' if not attempt else 'repaired','retrieval':result,'answer_check_failures':failed_checks}
        messages += [{'role':'assistant','content':reply},{'role':'system','content':'Revise your answer: the backend factual check failed ('+(reason or 'empty_display')+'). Use only retrieved evidence. Preserve documented conditions, apply customer purchase age, omit disputed prices, and acknowledge missing facts. Keep internal citations. Never invent actions or availability.'}]
    return {'reply':fallback(result,effective),'mode':'recovery','retrieval':result,'answer_check_failures':failed_checks}
