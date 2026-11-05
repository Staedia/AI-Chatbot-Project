import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Icon } from '../../../components/Icon'

export function ChatComposer({
  onSend,
  disabled,
  maxLength,
}: {
  onSend: (message: string) => boolean
  disabled: boolean
  maxLength: number
}) {
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)

  const fitInput = useCallback(() => {
    const input = inputRef.current
    if (!input) return
    input.style.height = 'auto'
    input.style.height = `${Math.min(input.scrollHeight, 100)}px`
    input.style.overflowY = input.scrollHeight > 100 ? 'auto' : 'hidden'
  }, [])

  useLayoutEffect(fitInput, [draft, fitInput])

  useEffect(() => {
    window.addEventListener('resize', fitInput)
    void document.fonts.ready.then(fitInput)
    return () => window.removeEventListener('resize', fitInput)
  }, [fitInput])

  const submit = () => {
    if (onSend(draft)) {
      setDraft('')
      inputRef.current?.focus()
    }
  }

  return (
    <form
      className="chat-composer"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <div className="composer-field">
        <label htmlFor="chat-message" className="sr-only">
          Your message
        </label>
        <textarea
          ref={inputRef}
          id="chat-message"
          name="message"
          rows={1}
          maxLength={maxLength}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Write a message…"
          aria-describedby="composer-hint"
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              if (!disabled) submit()
            }
          }}
        />
        <button
          className="send-button"
          type="submit"
          aria-label="Send message"
          disabled={disabled || !draft.trim()}
        >
          <Icon name="arrow" size={20} />
        </button>
      </div>
      <div className="composer-meta">
        <span id="composer-hint">
          {disabled ? 'Waiting for a reply' : 'Enter to send · Shift + Enter for a new line'}
        </span>
        {draft.length > maxLength * 0.8 && (
          <span>
            {draft.length}/{maxLength}
          </span>
        )}
        <Icon name="smile" size={15} />
      </div>
    </form>
  )
}
