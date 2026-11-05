"""Candidate transport boundary around the existing state/reducer and pipeline.

Signed, browser-carried context, not authentication, facts, or server persistence.
No dotenv, framework, model client, database, or global session cache.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from backend.models import ConversationState, InterpretedRequest
from backend.reasoning import interpret_one, remember_task
from backend.pipeline import retrieve

TTL_SECONDS = 1800
MAX_STATE_BYTES = 12000
MAX_TOKEN_CHARACTERS = 17000


class InvalidConversation(ValueError):
    pass


def prepare(entries, question, state):
    products = [e for e in entries if e.category == 'product']
    request = interpret_one(question, state, products, explicit=True)
    effective = request.effective_question or question
    return retrieve(entries, effective, [], resolved=request), effective


def commit(entries, result, question, reply):
    return remember_task(result.request, result, question, reply,
                         [e for e in entries if e.category == 'product'])


def pack_state(state):
    if len(state.candidate_ids) > 20 or len(state.active_categories) > 20:
        raise InvalidConversation('state_too_large')
    data = state.model_dump(mode='json')
    for key in ('last_task', 'pending_task'):
        task = getattr(state, key)
        data[key] = None if task is None else {
            **task.model_dump(mode='json', exclude={'state'}),
            'unresolved_operation': task.unresolved_operation}
    data.update(task_question=state.task_question, pending_question=state.pending_question,
                displayed_ids=state.displayed_ids)
    return data


def unpack_state(data, entries):
    if not isinstance(data, dict):
        raise InvalidConversation('invalid_state')
    data = data.copy()
    for key in ('last_task', 'pending_task'):
        raw = data.get(key)
        if raw is not None:
            if not isinstance(raw, dict) or 'state' in raw:
                raise InvalidConversation('nested_state')
            data[key] = InterpretedRequest.model_validate(raw)
    state = ConversationState.model_validate(data)
    products = {e.id for e in entries if e.category == 'product'}
    ids = set(state.displayed_ids + state.candidate_ids)
    ids.update(id for id in (state.subject_id, state.comparison_target_id) if id)
    if state.active_filters.get('reference_id'):
        ids.add(state.active_filters['reference_id'])
    for task in (state.last_task, state.pending_task):
        if task:
            ids.update(task.scope.product_ids + task.candidate_ids)
            ids.update(id for id in (task.subject_id, task.target_id) if id)
            if task.constraints.get('reference_id'):
                ids.add(task.constraints['reference_id'])
            if len(task.candidate_ids) > 20 or len(task.scope.product_ids) > 40:
                raise InvalidConversation('state_too_large')
    if not ids <= products or len(ids) > 40:
        raise InvalidConversation('stale_references')
    if len(state.candidate_ids) > 20 or len(state.active_categories) > 20:
        raise InvalidConversation('state_too_large')
    return state


class StateCodec:
    def __init__(self, business_context, *, clock=time.time, pack=pack_state, unpack=unpack_state):
        self.key = secrets.token_bytes(32)  # restart invalidates outstanding context
        self.business = hashlib.sha256(str(business_context).encode()).hexdigest()
        self.clock = clock
        self.pack, self.unpack = pack, unpack

    def binding(self, conversation_id, provider, model):
        return [str(UUID(str(conversation_id))), provider, model, self.business]

    def encode(self, state, conversation_id, provider, model, revision):
        payload = {'version': 1, 'binding': self.binding(conversation_id, provider, model),
                   'expires': int(self.clock()) + TTL_SECONDS, 'revision': revision,
                   'state': self.pack(state)}
        raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=True).encode()
        if len(raw) > MAX_STATE_BYTES:
            raise InvalidConversation('state_too_large')
        body = base64.urlsafe_b64encode(raw).decode().rstrip('=')
        signature = hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()
        return body + '.' + signature, payload['expires']

    def decode(self, token, conversation_id, provider, model, entries):
        if token is None:
            return self.unpack({}, entries), 0, 'new'
        try:
            if not isinstance(token, str) or len(token) > MAX_TOKEN_CHARACTERS:
                raise InvalidConversation('invalid_state')
            body, signature = token.split('.')
            expected = hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise InvalidConversation('invalid_signature')
            raw = base64.b64decode(body + '=' * (-len(body) % 4), altchars=b'-_', validate=True)
            if len(raw) > MAX_STATE_BYTES:
                raise InvalidConversation('state_too_large')
            data = json.loads(raw)
            if set(data) != {'version','binding','expires','revision','state'} or data['version'] != 1:
                raise InvalidConversation('invalid_state')
            if data['binding'] != self.binding(conversation_id, provider, model):
                raise InvalidConversation('wrong_conversation')
            if type(data['expires']) is not int or type(data['revision']) is not int or not 0 <= data['revision'] < 10000:
                raise InvalidConversation('invalid_state')
            if data['expires'] <= self.clock():
                # Expiry starts fresh without replaying the old transcript.
                return self.unpack({}, entries), 0, 'expired'
            if data['expires'] > self.clock() + TTL_SECONDS + 1:
                raise InvalidConversation('invalid_expiry')
            return self.unpack(data['state'], entries), data['revision'], 'continued'
        except (ValueError, TypeError, KeyError, RecursionError, AttributeError) as exc:
            raise InvalidConversation('invalid_state') from None
