"""Real API boundary with tool-capable provider doubles; no model inference."""
import json
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app import create_app,Settings
from backend.knowledge import KnowledgeStore,LexicalRetriever
from backend.experiments.providers import ScriptedTools
from backend.tool_protocol import ToolTurn
from backend.provider_diagnostics import ModelError


def api(tmp_path,provider):
    store=KnowledgeStore(tmp_path/'knowledge.json');store.save(KnowledgeStore().list())
    config=Settings(_env_file=None,openai_api_key='',knowledge_path=store.path)
    return TestClient(create_app(config,{'ollama':provider},LexicalRetriever(store)))


def body(question,id,token=None):
    return {'provider':'ollama','model':'llama3.2:latest','message':question,'history':[],
            'conversation_id':str(id),'state_token':token}


def test_tools_endpoint_context_reset_cross_conversation_and_plain_empathy(tmp_path):
    class Double(ScriptedTools):
        async def tool_turn(self,model,messages,tools,*,allow_tools=True):
            # Supplied responses by call sequence, not a language simulation.
            if len(self.calls)==0:
                self.calls.append(1)
                from backend.tool_protocol import ToolCall
                return ToolTurn(calls=[ToolCall('one','compare_prices',{'subject_id':'product-lamp',
                    'target_id':'product-chair'})])
            if len(self.calls)==1:self.calls.append(1);return ToolTurn('The chair is $160 AUD more expensive than the lamp.')
            self.calls.append(1);return ToolTurn('I understand this is frustrating.')
    provider=Double([], '');client=api(tmp_path,provider);id=uuid4()
    first=client.post('/api/chat/tools',json=body('Compare lamp and chair',id))
    assert first.status_code==200 and '160' in first.json()['reply']
    token=first.json()['state_token']
    assert client.post('/api/chat/tools',json=body('Check',uuid4(),token)).status_code==409
    second=client.post('/api/chat/tools',json=body('This is frustrating.',id,token))
    assert second.status_code==200 and 'understand' in second.json()['reply']
    fresh=client.post('/api/chat/tools',json=body('Hello',uuid4()))
    assert fresh.status_code==200 and fresh.json()['state_status']=='new'
    assert 'tool_calls' not in fresh.json()  # customer payload is reply/context only


def test_unsupported_and_operational_errors_are_not_generic_clarification(tmp_path):
    class Unsupported:
        async def tool_support(self,model):raise ModelError('model_does_not_advertise_tools',category='configuration')
    response=api(tmp_path,Unsupported()).post('/api/chat/tools',json=body('Hello',uuid4()))
    assert response.status_code==409 and response.json()['code']=='unsupported_tools'
    class Broken:
        async def tool_support(self,model):return {'support':'double'}
        async def tool_turn(self,*args,**kwargs):raise TimeoutError('PRIVATE provider details')
    response=api(tmp_path,Broken()).post('/api/chat/tools',json=body('Hello',uuid4()))
    assert response.status_code==504 and 'PRIVATE' not in response.text and 'clarify' not in response.text
