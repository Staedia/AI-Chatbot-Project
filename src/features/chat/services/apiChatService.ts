import type { ChatService } from '../types'
import { requestHistory } from '../chatSession.ts'

export type ProviderName = 'ollama' | 'openai'
export interface ModelSelection {
  provider: ProviderName
  model: string
}
export class ChatApiError extends Error {}

const errors: Record<string, string> = {
  missing_credentials: 'OpenAI is not configured. Add a backend API key and restart the backend.',
  invalid_credentials: 'OpenAI credentials were rejected. Check the backend configuration.',
  model_not_allowed: 'Select a model enabled in the backend configuration.',
  model_unavailable: 'That model is unavailable. Refresh the model list or install it in Ollama.',
  provider_unavailable:
    'The AI provider is unavailable. Check that Ollama is running, or check your connection.',
  timeout: 'The AI took too long to respond. Please try again.',
  rate_limited: 'Please wait a minute before trying again.',
  request_too_large: 'This conversation is too large. Start a new chat.',
  invalid_request: 'Please check the selected model and message, then try again.',
  invalid_conversation: 'This conversation context is no longer valid. Reset the chat and try again.',
  unsupported_tools: 'This model does not support the tool candidate. Select a tool-capable model.',
}

export async function apiJson(path: string, init: RequestInit = {}) {
  try {
    const response = await fetch(path, {
      ...init,
      signal: init.signal
        ? AbortSignal.any([init.signal, AbortSignal.timeout(100000)])
        : AbortSignal.timeout(100000),
    })
    const data = (await response.json()) as {
      code?: string
      reply?: unknown
      models?: unknown
      configured?: unknown
      state_token?: unknown
      conversation_id?: unknown
      state_expires_at?: unknown
    }
    if (!response.ok)
      throw new ChatApiError(
        errors[data.code ?? ''] ??
          'The AI service could not complete this request. Please try again.',
      )
    return {
      reply: data.reply,
      models: Array.isArray(data.models)
        ? data.models.filter((model): model is string => typeof model === 'string')
        : [],
      configured: data.configured === true,
      stateToken: data.state_token,
      conversationId: data.conversation_id,
      stateExpiresAt: data.state_expires_at,
    }
  } catch (error) {
    if (init.signal?.aborted) throw error
    if (error instanceof ChatApiError) throw error
    if (error instanceof DOMException && error.name === 'TimeoutError')
      throw new ChatApiError(errors.timeout)
    throw new ChatApiError('The backend is unavailable. Start the FastAPI server and try again.')
  }
}

export function createApiChatService(selection: ModelSelection, candidate: boolean | 'tools' = false): ChatService {
  const key = `chat-context-v1:${candidate === 'tools' ? 'tools:' : ''}${selection.provider}:${selection.model}`
  let conversationId = candidate ? crypto.randomUUID() as string : ''
  let stateToken: string | null = null
  let epoch = 0
  if (candidate) {
    try {
      const raw = sessionStorage.getItem(key)
      const saved = raw && raw.length <= 20000 ? JSON.parse(raw) : null
      if (saved && /^[0-9a-f-]{36}$/i.test(saved.id) && typeof saved.token === 'string' &&
          saved.token.length <= 17000 && Number.isFinite(saved.expires) && saved.expires > Date.now() / 1000) {
        conversationId = saved.id
        stateToken = saved.token
      }
    } catch { /* Context is optional; invalid or unavailable storage starts fresh. */ }
  }
  return {
    sessionKey: `${candidate === 'tools' ? 'tools:' : candidate ? 'candidate:' : ''}${selection.provider}:${selection.model}`,
    ...(candidate ? { reset() {
      epoch++
      conversationId = crypto.randomUUID()
      stateToken = null
      try { sessionStorage.removeItem(key) } catch { /* Keep memory-only chat usable. */ }
    } } : {}),
    async reply({ message, history, signal }) {
      if (!selection.model)
        throw new ChatApiError('Select an available model in the development controls first.')
      // The hook includes the current user turn; the API receives it separately exactly once.
      const context = requestHistory(history)
      const currentEpoch = epoch
      const result = await apiJson(candidate === 'tools' ? '/api/chat/tools' : candidate ? '/api/chat/candidate' : '/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal,
        body: JSON.stringify({ ...selection, message, history: context,
          ...(candidate ? { conversation_id: conversationId, state_token: stateToken } : {}) }),
      })
      if (typeof result.reply !== 'string' || !result.reply.trim())
        throw new ChatApiError('The AI returned an empty reply. Please try again.')
      if (candidate && !signal?.aborted && currentEpoch === epoch) {
        if (result.conversationId !== conversationId || typeof result.stateToken !== 'string' ||
            result.stateToken.length > 17000 || typeof result.stateExpiresAt !== 'number')
          throw new ChatApiError('The conversation context was invalid. Reset the chat and try again.')
        stateToken = result.stateToken
        try { sessionStorage.setItem(key, JSON.stringify({ id: conversationId, token: stateToken, expires: result.stateExpiresAt })) }
        catch { /* Keep memory-only context usable. */ }
      }
      return result.reply
    },
  }
}
