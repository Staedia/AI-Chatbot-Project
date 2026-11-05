export interface ChatMessage {
  id: string
  role: 'assistant' | 'user'
  content: string
  createdAt: string
}

export interface ChatRequest {
  message: string
  history: readonly ChatMessage[]
  signal?: AbortSignal
}

/** Transport boundary: replace the mock with an HTTP implementation later. */
export interface ChatService {
  sessionKey?: string
  reply(request: ChatRequest): Promise<string>
  reset?(): void
}

export interface ChatConfig {
  botName: string
  storeName: string
  accentColor: string
  welcomeMessage: string
  suggestions: readonly string[]
  maxMessageLength: number
}
