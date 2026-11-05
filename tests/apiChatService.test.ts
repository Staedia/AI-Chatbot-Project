import assert from 'node:assert/strict'
import test from 'node:test'
import { createApiChatService, ChatApiError } from '../src/features/chat/services/apiChatService.ts'

test('sends bounded context without duplicating the current turn or welcome', async () => {
  const original = globalThis.fetch
  let body: any
  globalThis.fetch = async (_url, init) => {
    body = JSON.parse(init?.body as string)
    return new Response(JSON.stringify({ reply: 'Answer' }))
  }
  try {
    const history = Array.from({ length: 20 }, (_, i) => ({
      id: String(i),
      role: 'user' as const,
      content: String(i),
      createdAt: new Date().toISOString(),
    }))
    assert.equal(
      await createApiChatService({ provider: 'ollama', model: 'local' }).reply({
        message: '19',
        history,
      }),
      'Answer',
    )
    assert.equal(body.history.length, 12)
    assert.equal(body.history.at(-1).content, '18')
    assert.equal(body.message, '19')
  } finally {
    globalThis.fetch = original
  }
})

test('does not display arbitrary backend error details', async () => {
  const original = globalThis.fetch
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ code: 'provider_error', message: 'SECRET' }), { status: 502 })
  try {
    await assert.rejects(
      createApiChatService({ provider: 'openai', model: 'test' }).reply({
        message: 'Hi',
        history: [],
      }),
      (error) => error instanceof ChatApiError && !error.message.includes('SECRET'),
    )
  } finally {
    globalThis.fetch = original
  }
})

test('reports an unavailable backend', async () => {
  const original = globalThis.fetch
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }
  try {
    await assert.rejects(
      createApiChatService({ provider: 'ollama', model: 'test' }).reply({
        message: 'Hi',
        history: [],
      }),
      /backend is unavailable/,
    )
  } finally {
    globalThis.fetch = original
  }
})
