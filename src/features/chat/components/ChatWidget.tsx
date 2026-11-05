import { useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { BotAvatar } from '../../../components/Brand'
import { Icon } from '../../../components/Icon'
import type { ChatConfig, ChatService } from '../types'
import { useChat } from '../useChat'
import { ChatComposer } from './ChatComposer'
import { MessageBubble, TypingIndicator } from './MessageBubble'

export function ChatWidget({
  config,
  service,
  openSignal = 0,
}: {
  config: ChatConfig
  service: ChatService
  openSignal?: number
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [showTeaser, setShowTeaser] = useState(true)
  const [unread, setUnread] = useState(0)
  const { messages, isTyping, error, sendMessage, retry, reset } = useChat(config, service)
  const launcherRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLElement>(null)
  const transcriptRef = useRef<HTMLDivElement>(null)
  const nearBottom = useRef(true)
  const previousCount = useRef(messages.length)
  const previousSignal = useRef(openSignal)

  const open = useCallback(() => {
    setIsOpen(true)
    setShowTeaser(false)
    setUnread(0)
  }, [])
  const close = useCallback(() => {
    setIsOpen(false)
    launcherRef.current?.focus()
  }, [])

  useEffect(() => {
    if (openSignal !== previousSignal.current) {
      previousSignal.current = openSignal
      open()
    }
  }, [openSignal, open])

  useEffect(() => {
    if (!isOpen) return
    const frame = requestAnimationFrame(() => {
      // Avoid bringing up the mobile keyboard just by opening the widget.
      const target = window.matchMedia('(pointer: fine)').matches
        ? panelRef.current?.querySelector<HTMLTextAreaElement>('textarea')
        : panelRef.current
      target?.focus({ preventScroll: true })
      const transcript = transcriptRef.current
      if (transcript)
        transcript.scrollTop = previousCount.current === 1 ? 0 : transcript.scrollHeight
      nearBottom.current = true
    })
    return () => cancelAnimationFrame(frame)
  }, [isOpen])

  useEffect(() => {
    const newest = messages.at(-1)
    const hasNewMessage = messages.length > previousCount.current
    if (hasNewMessage && newest?.role === 'assistant' && !isOpen) setUnread((count) => count + 1)
    previousCount.current = messages.length
    const transcript = transcriptRef.current
    if (!transcript || !isOpen) return
    if (messages.length === 1) {
      transcript.scrollTop = 0
    } else if (nearBottom.current || newest?.role === 'user') {
      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      transcript.scrollTo({
        top: transcript.scrollHeight,
        behavior: reducedMotion ? 'instant' : 'smooth',
      })
    }
  }, [messages, isTyping, error, isOpen])

  return (
    <div className="chat-widget" style={{ '--chat-accent': config.accentColor } as CSSProperties}>
      <section
        ref={panelRef}
        id="support-chat"
        className={`chat-panel ${isOpen ? 'chat-panel-open' : ''}`}
        role="dialog"
        aria-label={`Chat with ${config.botName} at ${config.storeName}`}
        aria-hidden={!isOpen}
        inert={!isOpen}
        tabIndex={-1}
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.stopPropagation()
            close()
          }
        }}
      >
        <header className="chat-header">
          <div className="chat-header-avatar">
            <BotAvatar />
            <span className="online-dot" />
          </div>
          <div className="chat-header-identity">
            <h2>
              {config.botName}
              <span>AI ASSISTANT</span>
            </h2>
            <p>
              <span />
              Online & here for you
            </p>
          </div>
          <button
            className="chat-header-button"
            aria-label="Start a new conversation"
            title="Start a new conversation"
            onClick={reset}
          >
            <Icon name="refresh" size={17} />
          </button>
          <button
            className="chat-header-button"
            aria-label="Close chat"
            title="Close chat (Escape)"
            onClick={close}
          >
            <Icon name="minus" size={21} />
          </button>
        </header>
        <div className="chat-demo-note">
          <Icon name="sparkle" size={12} /> AI support · Please verify important details{' '}
          <span>DEMO</span>
        </div>
        <div
          ref={transcriptRef}
          className="chat-transcript"
          onScroll={(event) => {
            const element = event.currentTarget
            nearBottom.current =
              element.scrollHeight - element.scrollTop - element.clientHeight < 70
          }}
        >
          {messages.length === 1 && (
            <div className="chat-intro">
              <span className="intro-eyebrow">MAKE YOURSELF AT HOME</span>
              <h3>
                A little help, right here<span>.</span>
              </h3>
            </div>
          )}
          <div className="conversation-date">
            <span />
            Today
            <span />
          </div>
          <div
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="Conversation messages"
            className="chat-messages"
          >
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} botName={config.botName} />
            ))}
          </div>
          {messages.length === 1 && (
            <div className="quick-replies" aria-label="Suggested questions">
              {config.suggestions.map((suggestion, index) => (
                <button
                  key={suggestion}
                  onClick={() => {
                    if (sendMessage(suggestion) && window.matchMedia('(pointer: fine)').matches) {
                      panelRef.current?.querySelector('textarea')?.focus({ preventScroll: true })
                    }
                  }}
                  disabled={isTyping}
                >
                  <Icon name={index === 0 ? 'bag' : index === 1 ? 'truck' : 'return'} size={15} />
                  {suggestion}
                </button>
              ))}
            </div>
          )}
          {isTyping && <TypingIndicator botName={config.botName} />}
          {error && (
            <div className="chat-error" role="alert">
              <p>{error}</p>
              <button onClick={retry}>
                Try again <Icon name="refresh" size={13} />
              </button>
            </div>
          )}
        </div>
        <ChatComposer
          onSend={sendMessage}
          disabled={isTyping || Boolean(error)}
          maxLength={config.maxMessageLength}
        />
        <footer className="chat-footer">
          <Icon name="sparkle" size={12} />
          <span>
            A little closer, with <strong>{config.botName}</strong>
          </span>
          <span className="footer-dot">·</span>
          <span>AI-generated replies</span>
        </footer>
      </section>
      {!isOpen && showTeaser && (
        <div className="chat-teaser">
          <button
            className="teaser-dismiss"
            onClick={() => setShowTeaser(false)}
            aria-label="Dismiss chat greeting"
          >
            <Icon name="close" size={12} />
          </button>
          <button className="teaser-content" onClick={open}>
            <span>
              Good things start with a hello <span aria-hidden="true">👋</span>
            </span>
            <p>Need a hand? I’m right here.</p>
          </button>
        </div>
      )}
      <div className="chat-launcher-row">
        {!isOpen && !showTeaser && <span className="launcher-label">A little help?</span>}
        <button
          ref={launcherRef}
          className={`chat-launcher ${isOpen ? 'chat-launcher-open' : ''}`}
          onClick={isOpen ? close : open}
          aria-label={
            isOpen
              ? 'Close support chat'
              : `Open support chat${unread ? `, ${unread} unread message${unread === 1 ? '' : 's'}` : ''}`
          }
          aria-expanded={isOpen}
          aria-controls="support-chat"
        >
          {isOpen ? (
            <Icon name="close" size={25} />
          ) : (
            <span className="launcher-chat-icon">
              <Icon name="chat" size={27} />
              <i />
              <i />
              <i />
            </span>
          )}
          {!isOpen && unread > 0 && <span className="unread-badge">{unread}</span>}
        </button>
      </div>
    </div>
  )
}
