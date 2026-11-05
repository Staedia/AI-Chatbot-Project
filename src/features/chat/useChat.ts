import { useCallback, useEffect, useRef, useState } from 'react'
import type { ChatConfig, ChatMessage, ChatService } from './types'
import { ChatApiError } from './services/apiChatService'
import { ReplyLifecycle, restoreHistory, sessionStorageKey, storedHistory } from './chatSession'

function makeMessage(role: ChatMessage['role'], content: string): ChatMessage {
  return { id: crypto.randomUUID(), role, content, createdAt: new Date().toISOString() }
}

export function useChat(config: ChatConfig, service: ChatService) {
  const storageKey = sessionStorageKey(service.sessionKey)
  const [messages, setMessages] = useState<ChatMessage[]>(() => {
    try {
      const saved = restoreHistory(sessionStorage.getItem(storageKey))
      if (saved) return saved
    } catch {
      /* Storage may be unavailable in private browsing. */
    }
    return [makeMessage('assistant', config.welcomeMessage)]
  })
  useEffect(() => {
    try {
      sessionStorage.setItem(
        storageKey,
        storedHistory(messages),
      )
    } catch {
      /* Keep in-memory chat usable. */
    }
  }, [messages, storageKey])
  const [isTyping, setIsTyping] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const lifecycle = useRef(new ReplyLifecycle()).current
  const failedRequest = useRef<{ message: string; history: ChatMessage[] } | null>(null)

  useEffect(() => () => lifecycle.cancel(), [lifecycle])

  const requestReply = useCallback(
    async (message: string, history: ChatMessage[]) => {
      const requestController = lifecycle.begin()
      if (!requestController) return
      setIsTyping(true)
      setError(null)
      try {
        const reply = await service.reply({ message, history, signal: requestController.signal })
        if (lifecycle.accepts(requestController)) {
          setMessages((current) => [...current, makeMessage('assistant', reply)])
          failedRequest.current = null
        }
      } catch (error) {
        if (lifecycle.accepts(requestController)) {
          failedRequest.current = { message, history }
          setError(
            error instanceof ChatApiError
              ? error.message
              : 'That reply didn’t come through. Please try again.',
          )
        }
      } finally {
        // An older cancelled request must not change a newer request’s status.
        if (lifecycle.finish(requestController)) {
          setIsTyping(false)
        }
      }
    },
    [service, lifecycle],
  )

  const sendMessage = useCallback(
    (content: string) => {
      const text = content.trim()
      if (
        !text ||
        text.length > config.maxMessageLength ||
        lifecycle.pending ||
        failedRequest.current
      )
        return false
      const history = [...messages, makeMessage('user', text)]
      setMessages(history)
      void requestReply(text, history)
      return true
    },
    [messages, config.maxMessageLength, requestReply, lifecycle],
  )

  const retry = useCallback(() => {
    if (lifecycle.pending || !failedRequest.current) return
    const { message, history } = failedRequest.current
    void requestReply(message, history)
  }, [requestReply, lifecycle])

  const reset = useCallback(() => {
    lifecycle.cancel()
    service.reset?.()
    failedRequest.current = null
    setIsTyping(false)
    setError(null)
    setMessages([makeMessage('assistant', config.welcomeMessage)])
  }, [config.welcomeMessage, lifecycle, service])

  return { messages, isTyping, error, sendMessage, retry, reset }
}
