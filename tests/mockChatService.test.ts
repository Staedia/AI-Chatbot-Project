import assert from 'node:assert/strict'
import test from 'node:test'
import {
  createMockChatService,
  getMockResponse,
} from '../src/features/chat/services/mockChatService.ts'

test('recognizes the suggested order, delivery, and return questions', () => {
  assert.match(getMockResponse('Where is my order?'), /tracking link/i)
  assert.match(getMockResponse('Shipping & delivery'), /3–7 business days/)
  assert.match(getMockResponse('Returns & exchanges'), /30 days/)
})

test('does not imply that human handoff or real order lookup exists', () => {
  assert.match(getMockResponse('Can a human track my order?'), /live handoff isn’t available/)
  assert.match(getMockResponse('Track my order #1234'), /can’t access real orders/)
})

test('matches full words and handles case without misclassifying partial words', () => {
  assert.match(getMockResponse('SHIPPING please'), /free standard shipping/)
  assert.match(getMockResponse('This is extraordinary'), /demo assistant/)
})

test('returns an explicit simulated fallback for arbitrary or unsafe-looking input', () => {
  assert.match(getMockResponse('<script>alert("hello")</script>'), /no AI service is connected/)
  assert.match(getMockResponse(''), /replies are simulated/)
})

test('service honors the asynchronous reply contract', async () => {
  const service = createMockChatService({ delayMs: 0 })
  const result = await service.reply({ message: 'Shipping', history: [] })
  assert.match(result, /Australian orders/)
})

test('cancels a pending reply when the conversation is reset or unmounted', async () => {
  const controller = new AbortController()
  const service = createMockChatService({ delayMs: 2000 })
  const pendingReply = service.reply({ message: 'Hello', history: [], signal: controller.signal })
  controller.abort()
  await assert.rejects(pendingReply, { name: 'AbortError' })
})

test('rejects a reply if its signal was already cancelled', async () => {
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(
    createMockChatService({ delayMs: 0 }).reply({
      message: 'Hello',
      history: [],
      signal: controller.signal,
    }),
    { name: 'AbortError' },
  )
})
