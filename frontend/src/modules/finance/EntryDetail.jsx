import { useState } from 'react'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Button, Field, Modal } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { formatDate, formatDateTime } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'
import { CONTROL_ROLES, FIN_ROLES, FlagBadge, money, ReceiptImage, StatusBadge } from './shared.jsx'

// One entry: its details, receipt, flags and history, with the actions the user may take.
export function EntryDetail({ entryId, currency, onClose, onChanged, onEdit }) {
  const { user, company } = useAuth()
  const { data: entry, setData, error: loadError } = useApi(entryId ? `/finance/entries/${entryId}` : null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const fin = FIN_ROLES.includes(user.role)
  const control = CONTROL_ROLES.includes(user.role)

  async function act(name, path, body) {
    setBusy(name)
    setError('')
    try {
      await api(`/finance/entries/${entryId}/${path}`, { method: 'POST', body })
      const fresh = await api(`/finance/entries/${entryId}`)
      setData(fresh)
      setNote('')
      onChanged?.(fresh)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy('')
    }
  }

  function close() {
    setNote('')
    setError('')
    onClose()
  }

  const open = Boolean(entryId)
  const live = entry && !['void', 'rejected'].includes(entry.status)
  return (
    <Modal open={open} onClose={close} icon="receipt" size="lg" title={entry ? `${entry.kind_label} · ${money(entry.amount, currency)}` : 'Entry'}
      description={entry ? `${formatDate(entry.entry_date, { year: true })} · ${entry.party}` : undefined}
      footer={
        <>
          {fin && live && entry.status !== 'pending' && (
            <Button variant="secondary" onClick={() => onEdit(entry)}>
              <Icon name="edit" className="h-4 w-4" /> Edit
            </Button>
          )}
          <Button variant="ghost" onClick={close}>Close</Button>
        </>
      }
    >
      {loadError && <Alert>{loadError}</Alert>}
      {entry && (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <StatusBadge status={entry.status} />
            <FlagBadge entry={entry} />
            {entry.ocr_used && <span className="text-xs text-ink-500">Read from receipt</span>}
          </div>
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            <Info label="Money">{entry.direction === 'in' ? 'In' : 'Out'} · {entry.method.replace('_', ' ')}</Info>
            <Info label="Event">{entry.booking_label || '—'}</Info>
            <Info label="Reference">{entry.reference || '—'}</Info>
            {(entry.bank_name || entry.bank_charges != null) && (
              <Info label="Bank">
                {entry.bank_name || '—'}
                {entry.bank_charges != null && ` · charges ${Number(entry.bank_charges).toLocaleString()}`}
              </Info>
            )}
            <Info label="Recorded by">{entry.submitted_by_name}</Info>
            <Info label="Description" wide>{entry.description || '—'}</Info>
            {entry.void_reason && <Info label="Why it was voided" wide>{entry.void_reason}</Info>}
            {entry.review_note && <Info label={`Note from ${entry.reviewed_by_name}`} wide>{entry.review_note}</Info>}
          </dl>

          {fin && entry.anomaly_reasons.length > 0 && (
            <div className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-900 ring-1 ring-inset ring-red-200">
              <p className="flex items-center gap-2 font-semibold"><Icon name="alert" className="h-4 w-4" /> Why this was flagged</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {entry.anomaly_reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>
              <p className="mt-1 text-xs text-red-800">Anomaly score {entry.anomaly_score?.toFixed(2)}. A flag never changes the entry; you decide.</p>
              {entry.anomaly_note && <p className="mt-1">Checked: {entry.anomaly_note}</p>}
            </div>
          )}

          <ReceiptImage receiptId={entry.receipt_id} />

          {fin && (entry.status === 'pending' || entry.anomaly_status === 'flagged' || (control && entry.status !== 'void')) && (
            <div className="space-y-3 rounded-xl bg-ink-50 p-4">
              <Field id="d_note" label="Note (needed to reject or void)" value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {entry.status === 'pending' && entry.submitted_by !== user.id && (
                  <>
                    <Button size="sm" onClick={() => act('approve', 'review', { approve: true, note: note || null })} loading={busy === 'approve'}>Approve claim</Button>
                    <Button size="sm" variant="danger" onClick={() => act('reject', 'review', { approve: false, note })} loading={busy === 'reject'}>Reject</Button>
                  </>
                )}
                {entry.anomaly_status === 'flagged' && (
                  <>
                    <Button size="sm" variant="secondary" onClick={() => act('clear', 'anomaly', { status: 'cleared', note: note || null })} loading={busy === 'clear'}>It's fine</Button>
                    <Button size="sm" variant="danger" onClick={() => act('confirm', 'anomaly', { status: 'confirmed', note: note || null })} loading={busy === 'confirm'}>Confirm problem</Button>
                  </>
                )}
                {control && entry.status !== 'void' && (
                  <Button size="sm" variant="danger" onClick={() => act('void', 'void', { reason: note })} loading={busy === 'void'} disabled={note.trim().length < 3}>
                    Void entry
                  </Button>
                )}
              </div>
            </div>
          )}
          <Alert key={error}>{error}</Alert>

          <div>
            <h3 className="mb-2 text-sm font-semibold text-ink-900">History</h3>
            <ol className="space-y-1.5 text-sm">
              {entry.history.map((h, i) => (
                <li key={i} className="flex gap-3">
                  <span className="w-32 shrink-0 text-ink-500">{formatDateTime(h.created_at, company.timezone)}</span>
                  <span className="text-ink-800">
                    <span className="font-medium capitalize">{h.action}</span> by {h.actor_name || '—'}
                    {h.detail && <span className="text-ink-500"> · {h.detail}</span>}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
    </Modal>
  )
}

function Info({ label, children, wide }) {
  return (
    <div className={wide ? 'sm:col-span-2' : ''}>
      <dt className="text-xs uppercase tracking-wide text-ink-400">{label}</dt>
      <dd className="text-ink-900">{children}</dd>
    </div>
  )
}
