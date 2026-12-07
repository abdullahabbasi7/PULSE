import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Badge, Button, Card, CONTROL } from '../../components/ui/index.js'
import { api, errorText } from '../../lib/api.js'
import { MessageBubble } from './MessageBubble.jsx'
import { CONV_STATUS } from './shared.js'

const SAMPLES = [
  'Assalam o alaikum',
  'gold package ka rate kya hai?',
  'Do you have vegetarian dishes?',
  'ایڈوانس کتنا دینا ہوگا؟',
  'meri behn ki shadi hai 20 January ko',
  '400 mehman honge, Grand Marquee DHA mein',
  'manager se baat karni hai',
]

function randomPhone() {
  return '+92300' + String(Math.floor(1000000 + Math.random() * 8999999))
}

// Write as a client and see the assistant's answer and reasoning, with no WhatsApp account (FR44.14).
export function SimulatorTab({ onChanged, openInInbox }) {
  const { company } = useAuth()
  const [phone, setPhone] = useState(randomPhone)
  const [messages, setMessages] = useState([])
  const [conversation, setConversation] = useState(null)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const bottom = useRef(null)

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [messages.length])

  async function send(value) {
    const body = (value ?? text).trim()
    if (!body) return
    setBusy(true)
    setError('')
    try {
      const result = await api('/concierge/simulate', { method: 'POST', body: { phone, name: 'Test client', text: body } })
      setMessages((list) => [...list, result.incoming, result.reply].filter(Boolean))
      setConversation(result.conversation)
      setText('')
      onChanged()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  function restart() {
    setPhone(randomPhone())
    setMessages([])
    setConversation(null)
  }

  const status = conversation && CONV_STATUS[conversation.status]

  return (
    <div className="grid animate-page-in items-start gap-5 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
      <Card reveal={false} bodyClassName="p-0">
        <header className="flex items-center justify-between gap-3 rounded-t-panel bg-kashi-700 px-5 py-3 text-white">
          <div>
            <p className="text-sm font-semibold">{company?.name}</p>
            <p className="text-[11px] opacity-80">Test chat as client {phone}</p>
          </div>
          <Button size="sm" variant="secondary" onClick={restart}>New chat</Button>
        </header>
        <div className="h-[28rem] space-y-3 overflow-y-auto bg-[#efe7dd] px-4 py-4">
          {messages.length === 0 && (
            <p className="mx-auto mt-10 max-w-xs rounded-xl bg-white/80 px-4 py-3 text-center text-sm text-ink-600">
              Write as a client would on WhatsApp, in English, Urdu or Roman Urdu.
            </p>
          )}
          {messages.map((m) => (
            <MessageBubble key={m.id} message={m} timeZone={company?.timezone} />
          ))}
          <div ref={bottom} />
        </div>
        <form
          className="flex items-end gap-2 border-t border-ink-100 px-4 py-3"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <textarea
            dir="auto"
            rows={1}
            className={`${CONTROL} resize-none`}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send()
              }
            }}
            placeholder="Type a message"
            aria-label="Message"
          />
          <Button type="submit" loading={busy}>Send</Button>
        </form>
      </Card>
      <div className="space-y-5">
        <Alert>{error}</Alert>
        <Card title="Try these" description="Each one shows a different part of the assistant." reveal={false}>
          <div className="flex flex-wrap gap-2">
            {SAMPLES.map((s) => (
              <button key={s} type="button" dir="auto" onClick={() => send(s)} disabled={busy}
                className="rounded-full bg-ink-100 px-3 py-1.5 text-left text-xs font-medium text-ink-700 hover:bg-brand-50 hover:text-brand-700">
                {s}
              </button>
            ))}
          </div>
        </Card>
        {conversation && (
          <Card title="Conversation state" reveal={false}>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={status.tone} dot>{status.label}</Badge>
              {conversation.handoff_reason && <span className="text-sm text-ink-600">{conversation.handoff_reason}</span>}
            </div>
            <pre className="mt-3 overflow-x-auto rounded-xl bg-ink-50 p-3 text-xs text-ink-700">{JSON.stringify(conversation.details, null, 2)}</pre>
            {conversation.status !== 'bot' && (
              <Button className="mt-3" size="sm" variant="soft" onClick={() => openInInbox(conversation.id)}>Open in inbox</Button>
            )}
          </Card>
        )}
      </div>
    </div>
  )
}
