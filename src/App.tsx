import { useEffect, useMemo, useState } from 'react'
import { Storefront } from './components/Storefront'
import { ChatWidget } from './features/chat/components/ChatWidget'
import { chatConfig } from './features/chat/config'
import { apiJson, createApiChatService } from './features/chat/services/apiChatService'
import type { ModelSelection } from './features/chat/services/apiChatService'
import { DevModelSelector } from './features/chat/components/DevModelSelector'

export default function App() {
  const [openSignal, setOpenSignal] = useState(0)
  const [selection, setSelection] = useState<ModelSelection>({ provider: 'ollama', model: '' })
  const requested = new URLSearchParams(window.location.search).get('conversation')
  const candidate = import.meta.env.DEV ? requested === 'tools' ? 'tools' : requested === 'candidate' : false
  const chatService = useMemo(() => createApiChatService(selection, candidate), [selection, candidate])
  useEffect(() => {
    if (import.meta.env.DEV) return
    const controller = new AbortController()
    apiJson('/api/models?provider=ollama', { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted)
          setSelection({ provider: 'ollama', model: data.models[0] ?? '' })
      })
      .catch(() => {
        /* The chat service shows a safe configuration error on send. */
      })
    return () => controller.abort()
  }, [])
  return (
    <>
      {import.meta.env.DEV && <DevModelSelector selection={selection} onChange={setSelection} />}
      <Storefront onOpenChat={() => setOpenSignal((value) => value + 1)} />
      <ChatWidget
        key={chatService.sessionKey}
        config={chatConfig}
        service={chatService}
        openSignal={openSignal}
      />
    </>
  )
}
