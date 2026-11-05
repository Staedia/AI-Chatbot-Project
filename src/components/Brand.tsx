export function Brand({ small = false }: { small?: boolean }) {
  return (
    <span className={`brand ${small ? 'brand-small' : ''}`}>
      <span className="brand-mark" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
      </span>
      forma<span className="brand-period">.</span>
    </span>
  )
}

export function BotAvatar({ small = false }: { small?: boolean }) {
  return (
    <span className={`bot-avatar ${small ? 'bot-avatar-small' : ''}`} aria-hidden="true">
      <span className="bot-face">
        <i />
        <i />
        <b />
      </span>
      <span className="avatar-spark">✦</span>
    </span>
  )
}
