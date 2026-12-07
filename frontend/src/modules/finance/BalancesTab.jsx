import { useState } from 'react'
import { Alert, Badge, Button, Card, CONTROL, EmptyState, Modal, Skeleton, useToast } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { formatDate, percent } from '../../lib/format.js'
import { query, useApi } from '../../lib/useApi.js'
import { EntryTable } from './LedgerTab.jsx'
import { money } from './shared.jsx'

const STATE = {
  paid: { tone: 'success', label: 'Paid' },
  part_paid: { tone: 'warning', label: 'Part paid' },
  unpaid: { tone: 'danger', label: 'Unpaid' },
  overpaid: { tone: 'brand', label: 'Overpaid' },
}

function StatementModal({ bookingId, currency, onClose, onOpen }) {
  const { data, error } = useApi(bookingId ? `/finance/bookings/${bookingId}/statement` : null)
  return (
    <Modal open={Boolean(bookingId)} onClose={onClose} icon="chart" size="lg" title="Event statement" description={data?.booking_label}
      footer={<Button variant="ghost" onClick={onClose}>Close</Button>}>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <Skeleton className="h-40 w-full" />}
      {data && (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-4">
            <Stat label="Income" value={money(data.income, currency)} />
            <Stat label="Costs" value={money(data.expenses, currency)} />
            <Stat label="Profit" value={money(data.profit, currency)} tone={Number(data.profit) < 0 ? 'text-red-700' : 'text-kashi-700'} />
            <Stat label="Cost per guest" value={data.cost_per_guest ? money(data.cost_per_guest, currency) : '—'} hint={`${data.guest_count} guests${data.margin != null ? ` · margin ${percent(data.margin)}` : ''}`} />
          </div>
          {data.by_kind.length > 0 && (
            <ul className="divide-y divide-ink-100 text-sm">
              {data.by_kind.map((k) => (
                <li key={k.kind} className="flex justify-between py-1.5">
                  <span className="text-ink-700">{k.label} <span className="text-ink-400">× {k.count}</span></span>
                  <span className="tabular font-medium">{money(k.direction === 'in' ? k.total : -k.total, currency)}</span>
                </li>
              ))}
            </ul>
          )}
          <EntryTable entries={data.entries} currency={currency} onOpen={onOpen} empty={{ title: 'Nothing recorded for this event yet', text: 'Link payments and bills to this booking to see its profit.' }} />
        </div>
      )}
    </Modal>
  )
}

export function Stat({ label, value, hint, tone = 'text-ink-900' }) {
  return (
    <div className="rounded-xl bg-ink-50 px-4 py-3">
      <p className="text-xs uppercase tracking-wide text-ink-400">{label}</p>
      <p className={`tabular mt-0.5 text-lg font-semibold ${tone}`}>{value}</p>
      {hint && <p className="text-xs text-ink-500">{hint}</p>}
    </div>
  )
}

export function BalancesTab({ currency, onOpen, onRecordPayment, version }) {
  const toast = useToast()
  const [onlyDue, setOnlyDue] = useState(true)
  const [statement, setStatement] = useState(null)
  const { data, error } = useApi(`/finance/balances${query({ only_due: onlyDue, v: version })}`)
  const totalDue = (data || []).reduce((t, b) => t + Number(b.due), 0)

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text)
      toast('Reminder copied')
    } catch {
      toast('Copy failed; select the text instead')
    }
  }

  return (
    <div className="animate-page-in">
      <Card bodyClassName="" title="Client balances"
        description={data ? `${money(totalDue, currency)} still to collect across ${data.filter((b) => Number(b.due) > 0).length} bookings. Reminders are prepared for you to send.` : 'What each client has paid against the quote.'}
        actions={
          <label className="flex items-center gap-2 text-sm text-ink-700">
            <input type="checkbox" checked={onlyDue} onChange={(e) => setOnlyDue(e.target.checked)} className="h-4 w-4 rounded border-ink-300" />
            Only balances due
          </label>
        }
      >
        <div className="pt-4">
          {error && <div className="px-6 pb-4"><Alert>{error}</Alert></div>}
          {!data && !error && <div className="px-6 pb-6"><Skeleton className="h-24 w-full" /></div>}
          {data && data.length === 0 && <div className="p-6"><EmptyState title="Nothing due" icon="wallet">Bookings with a quoted amount appear here once they are saved.</EmptyState></div>}
          {data && data.length > 0 && (
            <ul className="divide-y divide-ink-100 border-t border-ink-100">
              {data.map((b) => (
                <li key={b.booking_id} className="flex flex-wrap items-center gap-4 px-6 py-4">
                  <div className="min-w-[14rem] flex-1">
                    <p className="font-semibold text-ink-900">{b.client_name}</p>
                    <p className="text-xs text-ink-500">{b.booking_label}</p>
                  </div>
                  <div className="text-sm">
                    <p className="tabular text-ink-700">{money(b.received, currency)} of {money(Number(b.quoted) + Number(b.loss_charge || 0), currency)}</p>
                    {Number(b.loss_charge) > 0 && (
                      <p className="text-xs text-red-700" title={b.loss_charge_note || ''}>Includes {money(b.loss_charge, currency)} for broken or lost items</p>
                    )}
                    <div className="mt-1 h-1.5 w-40 overflow-hidden rounded-full bg-ink-100">
                      <div className="h-full rounded-full bg-kashi-500" style={{ width: `${Math.min(100, (Number(b.received) / Math.max(1, Number(b.quoted) + Number(b.loss_charge || 0))) * 100)}%` }} />
                    </div>
                  </div>
                  <div className="w-36 text-right">
                    <p className="tabular font-semibold text-ink-900">{Number(b.due) > 0 ? money(b.due, currency) : '—'}</p>
                    <div className="mt-0.5 flex justify-end gap-1">
                      <Badge tone={STATE[b.state].tone}>{STATE[b.state].label}</Badge>
                      {b.overdue && <Badge tone="danger">Overdue</Badge>}
                    </div>
                  </div>
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setStatement(b.booking_id)} aria-label="Event statement"><Icon name="chart" className="h-4 w-4" /></Button>
                    {Number(b.due) > 0 && (
                      <>
                        <Button size="sm" variant="secondary" onClick={() => onRecordPayment(b)}>Record payment</Button>
                        <Button size="sm" variant="ghost" onClick={() => copy(b.reminder)} aria-label="Copy reminder"><Icon name="copy" className="h-4 w-4" /></Button>
                        {b.whatsapp_url && (
                          <a href={b.whatsapp_url} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-sm font-semibold text-kashi-700 hover:bg-kashi-50">
                            <Icon name="phone" className="h-4 w-4" /> Remind
                          </a>
                        )}
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
      <StatementModal bookingId={statement} currency={currency} onClose={() => setStatement(null)} onOpen={(e) => { setStatement(null); onOpen(e) }} />
    </div>
  )
}

export function WagesTab({ currency, range, setRange, onChanged }) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  const { data, error: loadError } = useApi(`/finance/wages-due${query({ date_from: range.from, date_to: range.to, v: version })}`)

  async function post(row) {
    setBusy(row.staff_id)
    setError('')
    try {
      await api('/finance/entries', {
        method: 'POST',
        body: { kind: 'wage', entry_date: range.to, amount: String(row.due), staff_id: row.staff_id, description: `Wages ${range.from} to ${range.to} (${row.days_present} days)` },
      })
      toast(`Wage posted for ${row.full_name}`)
      setVersion((v) => v + 1)
      onChanged()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="animate-page-in">
      <Card bodyClassName="" title="Wages due" description="Days present from Staff & Attendance times each person's daily wage, minus wages already paid in these dates."
        actions={
          <div className="flex gap-2">
            <input type="date" aria-label="From" style={{ width: "9.5rem" }} className={`${CONTROL} py-2`} value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} />
            <input type="date" aria-label="To" style={{ width: "9.5rem" }} className={`${CONTROL} py-2`} value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} />
          </div>
        }
      >
        <div className="pt-4">
          {(loadError || error) && <div className="px-6 pb-4"><Alert>{loadError || error}</Alert></div>}
          {!data && !loadError && <div className="px-6 pb-6"><Skeleton className="h-24 w-full" /></div>}
          {data && data.length === 0 && <div className="p-6"><EmptyState title="No attendance in these dates" icon="badge">Wages appear here once staff check in.</EmptyState></div>}
          {data && data.length > 0 && (
            <div className="overflow-x-auto border-t border-ink-100">
              <table className="w-full min-w-[700px] text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-ink-400">
                  <tr>
                    <th className="px-6 py-3 font-medium">Staff member</th>
                    <th className="px-3 py-3 text-right font-medium">Days</th>
                    <th className="px-3 py-3 text-right font-medium">Earned</th>
                    <th className="px-3 py-3 text-right font-medium">Paid</th>
                    <th className="px-3 py-3 text-right font-medium">Due</th>
                    <th className="px-6 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {data.map((r) => (
                    <tr key={r.staff_id}>
                      <td className="px-6 py-3"><p className="font-semibold text-ink-900">{r.full_name}</p><p className="text-xs text-ink-500">{r.designation} · {money(r.daily_wage, currency)} a day</p></td>
                      <td className="tabular px-3 py-3 text-right">{r.days_present}</td>
                      <td className="tabular px-3 py-3 text-right">{money(r.earned, currency)}</td>
                      <td className="tabular px-3 py-3 text-right">{money(r.paid, currency)}</td>
                      <td className="tabular px-3 py-3 text-right font-semibold">{money(r.due, currency)}</td>
                      <td className="px-6 py-3 text-right">
                        {Number(r.due) > 0 && <Button size="sm" variant="secondary" onClick={() => post(r)} loading={busy === r.staff_id}>Post wage</Button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </div>
  )
}
