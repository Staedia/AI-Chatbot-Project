import type { ChatConfig } from './types'

/** Merchant-facing branding can eventually populate this configuration. */
export const chatConfig: ChatConfig = {
  botName: 'Milo',
  storeName: 'Forma',
  accentColor: '#b94e2b',
  welcomeMessage:
    'Hey there! 👋 Welcome to Forma. I’m Milo, your shopping sidekick. Looking for something lovely, or need a hand with an order?',
  suggestions: ['Where is my order?', 'Shipping & delivery', 'Returns & exchanges'],
  maxMessageLength: 2000,
}
