import type { ChatService } from '../types.ts'

function wait(delayMs: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Request cancelled', 'AbortError'))
      return
    }
    const cancel = () => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', cancel)
      reject(new DOMException('Request cancelled', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', cancel)
      resolve()
    }, delayMs)
    signal?.addEventListener('abort', cancel, { once: true })
  })
}

/** Fictional store policies, deliberately isolated from the presentation layer. */
export function getMockResponse(message: string): string {
  const text = message.toLowerCase().trim()
  if (/\b(human|agent|person|representative|handoff)\b/.test(text)) {
    return 'A little human help is always welcome! In the full platform, I’ll be able to connect you with the Forma team. This prototype has simulated replies only, so a live handoff isn’t available yet.'
  }
  if (/\b(track|tracking|order|ordered|parcel)\b/.test(text)) {
    return 'Let’s find your order! 📦 In our demo store, you’d find a tracking link in your shipping confirmation email. Orders are usually packed within 1–2 business days. I can’t access real orders in this prototype, but I can help with our sample shipping policy.'
  }
  if (/\b(ship|shipping|delivery|deliver|freight|international)\b/.test(text)) {
    return 'Good things are on their way. We offer free standard shipping on Australian orders over $100; otherwise it’s $9.95. Allow 3–7 business days after dispatch. These are example policies for our fictional store. 📦'
  }
  if (/\b(return|returns|exchange|exchanges|refund|damaged)\b/.test(text)) {
    return 'We want your space to feel just right. Our sample policy allows returns within 30 days for unused items in their original packaging. For a damaged item, the store team would help arrange a replacement. No real return requests are submitted in this demo.'
  }
  if (
    /\b(material|materials|sustainable|sustainability|ceramic|linen|wood|made|care|wash)\b/.test(
      text,
    )
  ) {
    return 'Thoughtful materials, everyday favorites. Our fictional collection features glazed stoneware, natural linen, and responsibly sourced wood. For care: hand-wash ceramics, cold-wash linen, and wipe wood with a soft cloth. Which piece caught your eye?'
  }
  if (
    /\b(recommend|recommendation|gift|gifts|product|products|shop|vase|throw|lamp|bowl|mug|cushion|pillow)\b/.test(
      text,
    )
  ) {
    return 'A few lovely places to start: the Everyday Ceramic Set ($48) for a little shelf moment, the Soft Linen Pillow ($65) for a cozy corner, or the Studio Floor Lamp ($129) for a warm evening glow. You’ll find them in our collection below. What are you shopping for?'
  }
  if (/\b(pay|payment|checkout|card|discount|price|pricing)\b/.test(text)) {
    return 'All prices in this demo are in Australian dollars. The storefront is a prototype, so checkout and payments aren’t enabled. You can still browse, filter the collection, and build a sample shopping bag!'
  }
  if (/\b(thanks|thank|cheers)\b/.test(text)) {
    return 'You’re very welcome! A little help goes a long way. Let me know if there’s anything else I can help you find. ✨'
  }
  if (/^(hi|hello|hey|good morning|good afternoon)[!.,\s]*$/.test(text)) {
    return 'Hello, lovely to see you! 👋 I’m here to make finding your next favorite thing a little easier. Ask me about our collection, delivery, or returns.'
  }
  return 'Happy to help! I’m a demo assistant with a few things up my sleeve. Try asking about shipping, tracking an order, returns, product materials, or a gift recommendation. These replies are simulated — no AI service is connected yet.'
}

export function createMockChatService({ delayMs }: { delayMs?: number } = {}): ChatService {
  return {
    async reply({ message, signal }) {
      await wait(delayMs ?? 900 + Math.random() * 700, signal)
      return getMockResponse(message)
    },
  }
}
