import assert from 'node:assert/strict'
import test from 'node:test'
import { ReplyLifecycle, restoreHistory, requestHistory, sessionStorageKey, storedHistory } from '../src/features/chat/chatSession.ts'
import { createApiChatService } from '../src/features/chat/services/apiChatService.ts'
import type { ChatMessage } from '../src/features/chat/types.ts'

function message(content: string, role: ChatMessage['role'] = 'assistant'): ChatMessage {
  return { id: content, role, content, createdAt: '2026-11-03T00:00:00.000Z' }
}

test('restores completed session and drops a request interrupted by refresh', () => {
  const completed = [message('Welcome'), message('Hello', 'user'), message('Answer')]
  assert.deepEqual(restoreHistory(JSON.stringify(completed)), completed)
  assert.deepEqual(restoreHistory(JSON.stringify([...completed, message('Unanswered', 'user')])), completed)
  for (const malformed of ['null', '{', '[null]', '[]', JSON.stringify([message('No welcome', 'user')])])
    assert.equal(restoreHistory(malformed), undefined)
})

test('stored window preserves welcome and most recent turns, then constructs bounded API history', () => {
  const messages = [message('Welcome'), ...Array.from({ length: 40 }, (_, i) => message(`${i}`, i % 2 ? 'assistant' : 'user'))]
  const restored = restoreHistory(storedHistory(messages))!
  assert.equal(restored.length, 25)
  assert.equal(restored[0].content, 'Welcome')
  assert.equal(restored.at(-1)?.content, '39')
  const context = requestHistory([...restored, message('Current', 'user')])
  assert.equal(context.length, 12)
  assert.equal(context[0].content, '28')
  assert.equal(context.at(-1)?.content, '39')
  assert.equal(requestHistory([message('Welcome'), message('x'.repeat(3000)), message('Current', 'user')])[0].content.length, 2000)
})

test('reset discards late completions without changing a new request status', async () => {
  const lifecycle = new ReplyLifecycle()
  const old = lifecycle.begin()!
  assert.equal(lifecycle.begin(), null)
  let resolve!: (value: string) => void
  const late = new Promise<string>((done) => { resolve = done })
  const delivered: string[] = []
  const completion = late.then((reply) => {
    if (lifecycle.accepts(old)) delivered.push(reply)
    return lifecycle.finish(old)
  })
  lifecycle.cancel()
  assert.equal(old.signal.aborted, true)
  assert.equal(lifecycle.pending, false)
  const current = lifecycle.begin()!
  resolve('Stale answer')
  assert.equal(await completion, false)
  assert.deepEqual(delivered, [])
  assert.equal(lifecycle.pending, true)
  assert.equal(lifecycle.accepts(current), true)
  assert.equal(lifecycle.finish(current), true)
  assert.equal(lifecycle.pending, false)
})

test('model switches isolate storage and cancel the previous mounted conversation', () => {
  const local = createApiChatService({ provider: 'ollama', model: 'qwen' })
  const cloud = createApiChatService({ provider: 'openai', model: 'mini' })
  const other = createApiChatService({ provider: 'ollama', model: 'other' })
  const storage = new Map([[sessionStorageKey(local.sessionKey), storedHistory([message('Welcome'), message('Local answer')])]])
  assert.equal(new Set([local, cloud, other].map((s) => sessionStorageKey(s.sessionKey))).size, 3)
  assert.equal(restoreHistory(storage.get(sessionStorageKey(cloud.sessionKey)) ?? null), undefined)
  assert.equal(restoreHistory(storage.get(sessionStorageKey(local.sessionKey))!)?.at(-1)?.content, 'Local answer')
  const oldSession = new ReplyLifecycle()
  const old = oldSession.begin()!
  oldSession.cancel() // useChat cleanup on App's provider/model key change
  const newSession = new ReplyLifecycle()
  const current = newSession.begin()!
  assert.equal(oldSession.accepts(old), false)
  assert.equal(newSession.accepts(current), true)
})

test('API transport propagates cancellation without displaying provider errors', async () => {
  const original = globalThis.fetch
  let observed: AbortSignal | null | undefined
  globalThis.fetch = async (_url, init) => {
    observed = init?.signal
    return new Promise((_resolve, reject) => init?.signal?.addEventListener('abort', () => reject(init.signal?.reason)))
  }
  try {
    const lifecycle = new ReplyLifecycle()
    const controller = lifecycle.begin()!
    const reply = createApiChatService({ provider: 'ollama', model: 'qwen' }).reply({
      message: 'Hello', history: [message('Welcome'), message('Hello', 'user')], signal: controller.signal,
    })
    lifecycle.cancel()
    await assert.rejects(reply, (error) => error instanceof DOMException && error.name === 'AbortError')
    assert.equal(observed?.aborted, true)
  } finally {
    globalThis.fetch = original
  }
})
