import { Badge } from '../../components/ui/index.js'
import { clockTime } from '../../lib/format.js'
import { ANSWERED_BY, DELIVERY, INTENT, LANGUAGE } from './shared.js'

// Shows what the AI made of a client message: language, intent, details found, passages used.
export function Analysis({ message }) {
  const a = message.analysis
  if (!message.intent && !a) return null
  const extracted = a?.extracted ? Object.entries(a.extracted) : []
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-500">
      {message.language && <Badge>{LANGUAGE[message.language]}</Badge>}
      {message.intent && (
        <Badge tone="brand">
          {INTENT[message.intent] || message.intent}
          {message.intent_confidence != null && ` · ${Math.round(message.intent_confidence * 100)}%`}
        </Badge>
      )}
      {extracted.map(([key, value]) => (
        <Badge key={key} tone="success">
          {key.replace('_', ' ')}: {Array.isArray(value) ? value.join(', ') : String(value)}
        </Badge>
      ))}
      {a?.sources?.map((s) => (
        <Badge key={s.entry_id} tone="warning">
          {s.title} · {s.score.toFixed(2)}
        </Badge>
      ))}
      {a?.answered_by && a.answered_by !== 'rules' && <span>{ANSWERED_BY[a.answered_by]}</span>}
    </div>
  )
}

export function MessageBubble({ message, timeZone, showAnalysis = true }) {
  const mine = message.direction === 'out'
  const who = message.sender === 'staff' ? message.staff_name || 'Staff' : message.sender === 'assistant' ? 'Assistant' : null
  return (
    <div className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
      <div className={`max-w-[85%] ${mine ? 'items-end' : 'items-start'} flex flex-col`}>
        <div
          className={`rounded-2xl px-3.5 py-2 text-sm leading-relaxed shadow-sm ${
            mine
              ? message.sender === 'staff'
                ? 'rounded-br-md bg-kashi-600 text-white'
                : 'rounded-br-md bg-brand-600 text-white'
              : 'rounded-bl-md bg-white text-ink-900 ring-1 ring-ink-200'
          }`}
        >
          {/* Each line sets its own direction, so Urdu and English lines both read correctly. */}
          {message.text.split('\n').map((line, i) => (
            <p key={i} dir="auto" className={line ? '' : 'h-2'}>
              {/^\*.+\*$/.test(line) ? <strong>{line.slice(1, -1)}</strong> : line}
            </p>
          ))}
        </div>
        <div className="mt-1 flex items-center gap-2 text-[11px] text-ink-400">
          {who && <span className="font-medium text-ink-500">{who}</span>}
          <span>{clockTime(message.created_at, timeZone)}</span>
          {mine && message.delivery !== 'sent' && (
            <span className={message.delivery === 'failed' || message.delivery === 'not_sent' ? 'text-red-600' : ''} title={message.delivery_error || ''}>
              {DELIVERY[message.delivery]}
            </span>
          )}
        </div>
        {!mine && showAnalysis && <Analysis message={message} />}
      </div>
    </div>
  )
}
