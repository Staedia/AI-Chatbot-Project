import assert from 'node:assert/strict'
import test from 'node:test'
import { createApiChatService } from '../src/features/chat/services/apiChatService.ts'

function setup() {
  const values = new Map<string, string>()
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage')
  const originalFetch = globalThis.fetch
  Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value: {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  } })
  return { values, restore() {
    globalThis.fetch = originalFetch
    if (descriptor) Object.defineProperty(globalThis, 'sessionStorage', descriptor)
    else Reflect.deleteProperty(globalThis, 'sessionStorage')
  } }
}

function response(body: any, token = 'opaque-token') {
  return new Response(JSON.stringify({ reply: 'Supported answer', conversation_id: body.conversation_id,
    state_token: token, state_expires_at: Date.now() / 1000 + 1800 }))
}

test('candidate persists opaque state, restores on reload and isolates model context', async () => {
  const env = setup()
  const sent: any[] = []
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/chat/candidate')
    const body = JSON.parse(init?.body as string); sent.push(body)
    return response(body, `token-${sent.length}`)
  }
  try {
    const service = createApiChatService({ provider: 'ollama', model: 'one' }, true)
    assert.equal(service.sessionKey, 'candidate:ollama:one')
    await service.reply({ message: 'First', history: [] })
    await service.reply({ message: 'Follow-up', history: [] })
    assert.equal(sent[0].state_token, null)
    assert.equal(sent[1].state_token, 'token-1')
    assert.equal(sent[1].conversation_id, sent[0].conversation_id)
    await createApiChatService({ provider: 'ollama', model: 'one' }, true).reply({ message: 'Reload', history: [] })
    assert.equal(sent[2].state_token, 'token-2')
    await createApiChatService({ provider: 'ollama', model: 'two' }, true).reply({ message: 'Other', history: [] })
    assert.equal(sent[3].state_token, null)
    assert.notEqual(sent[3].conversation_id, sent[0].conversation_id)
  } finally { env.restore() }
})

test('reset discards context and prevents a late response from restoring it', async () => {
  const env = setup()
  let resolve!: (value: Response) => void
  let originalBody: any
  globalThis.fetch = async (_url, init) => {
    originalBody = JSON.parse(init?.body as string)
    return new Promise<Response>((done) => { resolve = done })
  }
  try {
    const service = createApiChatService({ provider: 'ollama', model: 'one' }, true)
    const pending = service.reply({ message: 'Old request', history: [] })
    service.reset!()
    resolve(response(originalBody, 'late-token'))
    await pending
    assert.equal(env.values.size, 0)
    globalThis.fetch = async (_url, init) => {
      const body = JSON.parse(init?.body as string)
      assert.notEqual(body.conversation_id, originalBody.conversation_id)
      assert.equal(body.state_token, null)
      return response(body)
    }
    await service.reply({ message: 'New conversation', history: [] })
  } finally { env.restore() }
})

test('failed requests preserve the previous snapshot for retry', async () => {
  const env = setup()
  try {
    const service = createApiChatService({ provider: 'openai', model: 'test' }, true)
    globalThis.fetch = async (_url, init) => response(JSON.parse(init?.body as string), 'good-token')
    await service.reply({ message: 'First', history: [] })
    const saved = [...env.values.values()][0]
    globalThis.fetch = async () => new Response(JSON.stringify({ code: 'provider_error', message: 'PRIVATE' }), { status: 502 })
    await assert.rejects(service.reply({ message: 'Retryable', history: [] }), (e: any) => !e.message.includes('PRIVATE'))
    assert.equal([...env.values.values()][0], saved)
    globalThis.fetch = async (_url, init) => {
      const body = JSON.parse(init?.body as string)
      assert.equal(body.state_token, 'good-token')
      return response(body)
    }
    await service.reply({ message: 'Retryable', history: [] })
  } finally { env.restore() }
})

test('expired stored context starts fresh and wrong response identity is rejected', async () => {
  const env = setup()
  env.values.set('chat-context-v1:ollama:one', JSON.stringify({ id: crypto.randomUUID(), token: 'old', expires: 1 }))
  try {
    const service = createApiChatService({ provider: 'ollama', model: 'one' }, true)
    globalThis.fetch = async (_url, init) => {
      const body = JSON.parse(init?.body as string)
      assert.equal(body.state_token, null)
      return response({ ...body, conversation_id: crypto.randomUUID() })
    }
    await assert.rejects(service.reply({ message: 'Hello', history: [] }), /context was invalid/)
    assert.equal(JSON.parse([...env.values.values()][0]).token, 'old')
  } finally { env.restore() }
})

test('an aborted response cannot commit candidate context', async () => {
  const env = setup()
  const controller = new AbortController()
  globalThis.fetch = async (_url, init) => {
    const body = JSON.parse(init?.body as string)
    controller.abort()
    return response(body)
  }
  try {
    const service = createApiChatService({ provider: 'ollama', model: 'one' }, true)
    await service.reply({ message: 'Cancelled', history: [], signal: controller.signal })
    assert.equal(env.values.size, 0)
  } finally { env.restore() }
})

test('tool candidate uses its own endpoint and context namespace', async () => {
  const env = setup()
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/chat/tools')
    return response(JSON.parse(init?.body as string))
  }
  try {
    const service = createApiChatService({ provider: 'ollama', model: 'one' }, 'tools')
    assert.equal(service.sessionKey, 'tools:ollama:one')
    await service.reply({ message: 'Hello', history: [] })
    assert.ok(env.values.has('chat-context-v1:tools:ollama:one'))
    assert.equal(env.values.has('chat-context-v1:ollama:one'), false)
  } finally { env.restore() }
})
