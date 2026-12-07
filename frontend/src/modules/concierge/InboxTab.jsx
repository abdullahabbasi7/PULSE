import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Badge, Button, Card, CONTROL, EmptyState, Field, Modal, SelectField, Skeleton, useToast } from '../../components/ui/index.js'
import { api, errorText } from '../../lib/api.js'
import { clockTime, formatDate } from '../../lib/format.js'
import { query, useApi } from '../../lib/useApi.js'
import { EVENT_LABEL, EVENT_TYPES } from '../bookings/constants.js'
import { MessageBubble } from './MessageBubble.jsx'
import { CONV_STATUS, LANGUAGE } from './shared.js'

const FILTERS = [
  { id: '', label: 'All' },
  { id: 'waiting', label: 'Waiting' },
  { id: 'staff', label: 'With staff' },
  { id: 'bot', label: 'Assistant' },
  { id: 'closed', label: 'Closed' },
]

function DetailsList({ details }) {
  const rows = [
    ['Event', details.event_type && EVENT_LABEL[details.event_type]],
    ['Date', details.event_date && formatDate(details.event_date, { year: true })],
    ['Time', details.start_time],
    ['Guests', details.guest_count],
    ['Venue', details.venue],
    ['Dishes', details.menu?.join(', ')],
  ].filter(([, v]) => v)
  if (!rows.length) return <p className="text-sm text-ink-500">No event details yet.</p>
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-500">{k}</dt>
          <dd className="font-medium text-ink-900">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

function BookingModal({ conversation, onClose, onDone }) {
  const d = conversation.details || {}
  const [form, setForm] = useState({
    client_name: conversation.client_name || '',
    event_type: d.event_type || 'wedding',
    event_date: d.event_date || '',
    start_time: d.start_time || '',
    venue: d.venue || '',
    guest_count: d.guest_count ? String(d.guest_count) : '',
    menu: (d.menu || []).join(', '),
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  async function save() {
    setBusy(true)
    setError('')
    try {
      const body = { ...form, guest_count: Number(form.guest_count), start_time: form.start_time || null, menu: form.menu || null }
      if (!body.client_name) delete body.client_name
      const result = await api(`/concierge/conversations/${conversation.id}/booking`, { method: 'POST', body })
      onDone(result)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Make a booking from this chat"
      description="Check the details the assistant collected. The booking starts as an inquiry; nothing is confirmed to the client."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={busy}>Create inquiry booking</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="bk_client" label="Client name" value={form.client_name} onChange={set('client_name')} />
        <SelectField id="bk_type" label="Event type" value={form.event_type} onChange={set('event_type')} options={EVENT_TYPES} />
        <Field id="bk_date" label="Date" type="date" required value={form.event_date} onChange={set('event_date')} />
        <Field id="bk_time" label="Start time" type="time" value={form.start_time} onChange={set('start_time')} />
        <Field id="bk_venue" label="Venue" required value={form.venue} onChange={set('venue')} />
        <Field id="bk_guests" label="Guests" type="number" required value={form.guest_count} onChange={set('guest_count')} />
        <Field id="bk_menu" className="sm:col-span-2" label="Dishes" value={form.menu} onChange={set('menu')} />
      </div>
      <div className="mt-4"><Alert>{error}</Alert></div>
    </Modal>
  )
}

function Thread({ id, onChanged }) {
  const { user, company } = useAuth()
  const toast = useToast()
  const { data, setData, error, reload } = useApi(`/concierge/conversations/${id}`, { refreshMs: 8000 })
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const [booking, setBooking] = useState(false)
  const bottom = useRef(null)
  const canManage = ['owner', 'manager'].includes(user.role)

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [data?.messages?.length])

  async function act(path, body, label) {
    setBusy(label)
    try {
      setData(await api(`/concierge/conversations/${id}/${path}`, { method: 'POST', body }))
      onChanged()
      return true
    } catch (err) {
      toast(errorText(err), 'danger')
      return false
    } finally {
      setBusy('')
    }
  }

  async function send(event) {
    event.preventDefault()
    if (!text.trim()) return
    if (await act('reply', { text }, 'reply')) setText('')
  }

  async function remove() {
    if (!window.confirm('Delete this conversation and all its messages? This cannot be undone.')) return
    try {
      await api(`/concierge/conversations/${id}`, { method: 'DELETE' })
      toast('Conversation deleted')
      onChanged(null)
    } catch (err) {
      toast(errorText(err), 'danger')
    }
  }

  if (error) return <Alert>{error}</Alert>
  if (!data) return <Skeleton className="h-96 w-full" />
  const status = CONV_STATUS[data.status]

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_17rem]">
      <Card reveal={false} bodyClassName="p-0">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-100 px-5 py-4">
          <div className="min-w-0">
            <p className="font-semibold text-ink-900">{data.client_name || data.client_phone}</p>
            <p className="text-xs text-ink-500">
              {data.client_phone} · {data.channel === 'simulator' ? 'Simulator' : 'WhatsApp'}
              {data.language && ` · ${LANGUAGE[data.language]}`}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={status.tone} dot>{status.label}</Badge>
            {data.status !== 'staff' && <Button size="sm" variant="secondary" loading={busy === 'take'} onClick={() => act('take', undefined, 'take')}>Take over</Button>}
            {data.status !== 'bot' && <Button size="sm" variant="secondary" loading={busy === 'release'} onClick={() => act('release', undefined, 'release')}>Hand back to assistant</Button>}
            {data.status !== 'closed' && <Button size="sm" variant="ghost" loading={busy === 'close'} onClick={() => act('close', undefined, 'close')}>Close</Button>}
          </div>
        </header>
        {data.handoff_reason && data.status === 'waiting' && (
          <div className="border-b border-saffron-100 bg-saffron-50 px-5 py-2.5 text-sm text-saffron-900">Passed to staff: {data.handoff_reason}</div>
        )}
        {data.opted_out && <div className="border-b border-ink-100 bg-ink-50 px-5 py-2.5 text-sm text-ink-700">This client sent STOP: the assistant does not reply to them.</div>}
        <div className="max-h-[32rem] min-h-[18rem] space-y-3 overflow-y-auto bg-ink-50/60 px-5 py-5">
          {data.messages.map((m) => (
            <MessageBubble key={m.id} message={m} timeZone={company?.timezone} />
          ))}
          <div ref={bottom} />
        </div>
        <form onSubmit={send} className="flex items-end gap-2 border-t border-ink-100 px-5 py-4">
          <textarea
            className={`${CONTROL} min-h-[2.75rem] resize-y`}
            rows={2}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) send(e)
            }}
            placeholder="Reply as staff (the assistant stops replying to this client)"
            aria-label="Reply"
          />
          <Button type="submit" loading={busy === 'reply'}>Send</Button>
        </form>
      </Card>
      <div className="space-y-5">
        <Card title="Event details" description="Collected by the assistant from the chat." reveal={false}>
          <DetailsList details={data.details || {}} />
          {data.booking_id ? (
            <Link to={`/bookings/${data.booking_id}`} className="mt-4 inline-block text-sm font-semibold text-brand-700 hover:underline">Open the booking</Link>
          ) : (
            canManage && <Button className="mt-4 w-full" variant="soft" onClick={() => setBooking(true)}>Make booking…</Button>
          )}
        </Card>
        {user.role === 'owner' && (
          <Button variant="danger" size="sm" onClick={remove}>Delete conversation</Button>
        )}
      </div>
      {booking && (
        <BookingModal
          conversation={data}
          onClose={() => setBooking(false)}
          onDone={() => {
            setBooking(false)
            toast('Inquiry booking created')
            reload()
            onChanged()
          }}
        />
      )}
    </div>
  )
}

export function InboxTab({ selected, setSelected, onChanged }) {
  const { company } = useAuth()
  const [filter, setFilter] = useState('')
  const list = useApi(`/concierge/conversations${query({ status: filter })}`, { refreshMs: 8000 })

  const changed = (next) => {
    list.reload()
    onChanged()
    if (next === null) setSelected('')
  }

  return (
    <div className="grid animate-page-in items-start gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <Card reveal={false} bodyClassName="p-0">
        <div className="flex flex-wrap gap-1 border-b border-ink-100 p-3">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${filter === f.id ? 'bg-brand-600 text-white' : 'text-ink-600 hover:bg-ink-100'}`}
            >
              {f.label}
            </button>
          ))}
        </div>
        {list.error && <div className="p-4"><Alert>{list.error}</Alert></div>}
        {!list.data && !list.error && <div className="space-y-2 p-4"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>}
        {list.data?.length === 0 && <p className="p-5 text-sm text-ink-500">No conversations here yet. Try the simulator tab.</p>}
        <ul className="max-h-[38rem] divide-y divide-ink-100 overflow-y-auto">
          {list.data?.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                onClick={() => setSelected(c.id)}
                className={`flex w-full flex-col gap-1 px-4 py-3 text-left transition-colors hover:bg-ink-50 ${selected === c.id ? 'bg-brand-50/70' : ''}`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-semibold text-ink-900">{c.client_name || c.client_phone}</span>
                  <span className="shrink-0 text-[11px] text-ink-400">{clockTime(c.last_message_at, company?.timezone)}</span>
                </span>
                <span dir="auto" className="truncate text-xs text-ink-500">{c.last_text}</span>
                <span className="flex items-center gap-1.5">
                  <Badge tone={CONV_STATUS[c.status].tone}>{CONV_STATUS[c.status].label}</Badge>
                  {c.channel === 'simulator' && <Badge>Simulator</Badge>}
                  {c.unread > 0 && <span className="rounded-full bg-red-500 px-1.5 text-[11px] font-semibold text-white">{c.unread}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      {selected ? (
        <Thread key={selected} id={selected} onChanged={changed} />
      ) : (
        <EmptyState title="Pick a conversation" icon="phone">
          Chats the assistant could not finish wait here for a person. Reply to take a chat over, or hand it back to the assistant.
        </EmptyState>
      )}
    </div>
  )
}
