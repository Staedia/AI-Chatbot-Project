import { BotAvatar } from '../../../components/Brand'
import { Icon } from '../../../components/Icon'
import type { ChatMessage } from '../types'

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' })

export function MessageBubble({ message, botName }: { message: ChatMessage; botName: string }) {
  const fromBot = message.role === 'assistant'
  return (
    <div className={`message-row ${fromBot ? 'message-assistant' : 'message-user'}`}>
      {fromBot && <BotAvatar small />}
      <div className="message-content">
        <span className="sr-only">{fromBot ? botName : 'You'}: </span>
        <div className="message-bubble">{message.content}</div>
        <div className="message-meta">
          <time dateTime={message.createdAt}>{timeFormat.format(new Date(message.createdAt))}</time>
          {!fromBot && (
            <>
              <Icon name="check" size={12} />
              <span className="sr-only">Sent</span>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export function TypingIndicator({ botName }: { botName: string }) {
  return (
    <div className="message-row message-assistant">
      <BotAvatar small />
      <div className="typing-bubble" role="status" aria-label={`${botName} is typing`}>
        <span />
        <span />
        <span />
      </div>
    </div>
  )
}
