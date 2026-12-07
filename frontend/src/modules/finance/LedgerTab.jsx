import { useState } from 'react'
import { Alert, Button, Card, CONTROL, EmptyState, Skeleton } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { apiDownload, errorText } from '../../lib/api.js'
import { formatDate } from '../../lib/format.js'
import { query, useApi } from '../../lib/useApi.js'
import { FlagBadge, KINDS, money, StatusBadge } from './shared.jsx'

export function EntryTable({ entries, currency, onOpen, empty }) {
  if (!entries) {
    return (
      <div className="space-y-3 px-6 pb-6">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
      </div>
    )
  }
  if (entries.length === 0) return <div className="p-6"><EmptyState title={empty.title} icon="wallet">{empty.text}</EmptyState></div>
  return (
    <div className="overflow-x-auto border-t border-ink-100">
      <table className="w-full min-w-[820px] text-left text-sm">
        <thead className="text-xs uppercase tracking-wide text-ink-400">
          <tr>
            <th className="px-6 py-3 font-medium">Date</th>
            <th className="px-3 py-3 font-medium">Type · party</th>
            <th className="px-3 py-3 font-medium">Event</th>
            <th className="px-3 py-3 text-right font-medium">Amount</th>
            <th className="px-6 py-3 font-medium">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-ink-100">
          {entries.map((e) => (
            <tr key={e.id} onClick={() => onOpen(e)} className={`cursor-pointer transition-colors hover:bg-ink-50/70 ${e.status === 'void' ? 'opacity-50' : ''}`}>
              <td className="whitespace-nowrap px-6 py-3 text-ink-700">{formatDate(e.entry_date)}</td>
              <td className="px-3 py-3">
                <p className="font-semibold text-ink-900">{e.kind_label}{e.receipt_id && <Icon name="receipt" className="ml-1.5 inline h-3.5 w-3.5 text-ink-400" />}</p>
                <p className="text-xs text-ink-500">{e.party}{e.description && ` · ${e.description}`}</p>
              </td>
              <td className="max-w-[14rem] truncate px-3 py-3 text-ink-600">{e.booking_label || '—'}</td>
              <td className={`tabular whitespace-nowrap px-3 py-3 text-right font-semibold ${e.direction === 'in' ? 'text-kashi-700' : 'text-ink-900'} ${e.status === 'void' ? 'line-through' : ''}`}>
                {money(e.direction === 'in' ? e.amount : -e.amount, currency, { sign: e.direction === 'in' })}
              </td>
              <td className="whitespace-nowrap px-6 py-3">
                <div className="flex gap-1.5"><StatusBadge status={e.status} /><FlagBadge entry={e} /></div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function LedgerTab({ currency, range, setRange, onOpen, onAdd, version }) {
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const [error, setError] = useState('')
  const entries = useApi(`/finance/entries${query({ date_from: range.from, date_to: range.to, kind, q: q.trim(), v: version })}`)

  async function download() {
    setError('')
    try {
      await apiDownload(`/finance/export${query({ date_from: range.from, date_to: range.to })}`, `ledger-${range.from}-${range.to}.csv`)
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <div className="animate-page-in">
      <Card bodyClassName="" title="Ledger" description="Every payment in and out, newest first. Click an entry for its receipt and history."
        actions={
          <div className="flex flex-wrap gap-2">
            <input type="date" aria-label="From" style={{ width: "9.5rem" }} className={`${CONTROL} py-2`} value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} />
            <input type="date" aria-label="To" style={{ width: "9.5rem" }} className={`${CONTROL} py-2`} value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} />
            <select aria-label="Type" style={{ width: "11rem" }} className={`${CONTROL} py-2`} value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">All types</option>
              {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
            <input type="search" aria-label="Search" placeholder="Search party or note" style={{ width: "12rem" }} className={`${CONTROL} py-2`} value={q} onChange={(e) => setQ(e.target.value)} />
            <Button variant="secondary" onClick={download}><Icon name="download" className="h-4 w-4" /> CSV</Button>
            <Button onClick={onAdd}><Icon name="plus" className="h-4 w-4" strokeWidth={2.2} /> New entry</Button>
          </div>
        }
      >
        <div className="pt-4">
          {(entries.error || error) && <div className="px-6 pb-4"><Alert>{entries.error || error}</Alert></div>}
          <EntryTable entries={entries.data} currency={currency} onOpen={onOpen}
            empty={{ title: 'No entries in these dates', text: 'Record a client payment or a supplier bill, or scan a receipt to start.' }} />
        </div>
      </Card>
    </div>
  )
}

export function QueueTab({ path, title, description, empty, currency, onOpen, version }) {
  const entries = useApi(`${path}${path.includes('?') ? '&' : '?'}v=${version}`)
  return (
    <div className="animate-page-in">
      <Card bodyClassName="" title={title} description={description}>
        <div className="pt-4">
          {entries.error && <div className="px-6 pb-4"><Alert>{entries.error}</Alert></div>}
          <EntryTable entries={entries.data} currency={currency} onOpen={onOpen} empty={empty} />
        </div>
      </Card>
    </div>
  )
}
