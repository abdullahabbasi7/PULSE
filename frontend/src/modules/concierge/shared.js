// M4 · WhatsApp concierge — owner: Abdullah Iftikhar Abbasi
export const CONV_STATUS = {
  bot: { label: 'Assistant replying', tone: 'brand' },
  waiting: { label: 'Waiting for staff', tone: 'warning' },
  staff: { label: 'With staff', tone: 'success' },
  closed: { label: 'Closed', tone: 'neutral' },
}

export const LANGUAGE = { en: 'English', ur: 'Urdu', roman_ur: 'Roman Urdu' }

export const INTENT = {
  greeting: 'Greeting',
  ask_menu: 'Menu question',
  ask_price: 'Price question',
  ask_policy: 'Terms question',
  ask_info: 'General information',
  check_availability: 'Availability check',
  event_details: 'Event details',
  ask_human: 'Asks for a person',
  complaint: 'Complaint',
  thanks_bye: 'Thanks or goodbye',
}

export const KB_KINDS = [
  { value: 'menu', label: 'Menu' },
  { value: 'package', label: 'Package and prices' },
  { value: 'terms', label: 'Terms (advance, cancellation...)' },
  { value: 'faq', label: 'Question and answer' },
  { value: 'other', label: 'Other' },
]
export const KB_KIND_LABEL = Object.fromEntries(KB_KINDS.map((k) => [k.value, k.label]))

export const DELIVERY = {
  sent: 'Sent on WhatsApp',
  simulated: 'Simulator',
  not_sent: 'Not sent',
  failed: 'Failed to send',
  received: 'Received',
}

export const ANSWERED_BY = {
  retrieval: 'Answer taken from the knowledge base',
  llm: 'Answer written by Claude from the knowledge base',
  rules: 'Fixed reply',
  none: 'No matching knowledge',
}
