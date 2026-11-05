import type { ChatMessage } from './types'

export function sessionStorageKey(modelKey = 'default') {
  return `forma-chat-session-v2:${modelKey}`
}

export function restoreHistory(serialized: string | null): ChatMessage[] | undefined {
  try {
    const saved: unknown = JSON.parse(serialized ?? 'null')
    if (
      !Array.isArray(saved) || !saved.length || saved.length > 25 ||
      saved[0]?.role !== 'assistant' ||
      !saved.every((m) => m && typeof m.id === 'string' &&
        ['user', 'assistant'].includes(m.role) && typeof m.content === 'string' &&
        m.content.length <= 16000 && Number.isFinite(Date.parse(m.createdAt)))
    ) return undefined
    const completed = saved.at(-1).role === 'user' ? saved.slice(0, -1) : saved
    return completed.length ? completed : undefined
  } catch {
    return undefined
  }
}

export function storedHistory(messages: ChatMessage[]) {
  return JSON.stringify([messages[0], ...messages.slice(1).slice(-24)])
}

export function requestHistory(messages: readonly ChatMessage[]) {
  // The welcome and current user message have separate roles in the API contract.
  return messages.slice(1, -1).slice(-12)
    .map(({ role, content }) => ({ role, content: content.slice(0, 2000) }))
}

/** Owns only in-flight work. Each mounted provider/model chat gets its own instance. */
export class ReplyLifecycle {
  private controller: AbortController | null = null

  get pending() { return this.controller !== null }

  begin() {
    if (this.pending) return null
    this.controller = new AbortController()
    return this.controller
  }

  accepts(controller: AbortController) {
    return this.controller === controller && !controller.signal.aborted
  }

  finish(controller: AbortController) {
    if (this.controller !== controller) return false
    this.controller = null
    return true
  }

  cancel() {
    this.controller?.abort()
    this.controller = null
  }
}
