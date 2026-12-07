// M5 · Finance ledger, receipt reader and anomaly flags — owner: Amna Arslan
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Button, Card, PageHeader, SelectField, Tabs, useToast } from '../../components/ui/index.js'
import { PHOTOS } from '../../components/EventPhotos.jsx'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { addDays, todayIn } from '../../lib/format.js'
import { useApi, query } from '../../lib/useApi.js'
import { BalancesTab, Stat, WagesTab } from './BalancesTab.jsx'
import { EntryDetail } from './EntryDetail.jsx'
import { EntryModal } from './EntryModal.jsx'
import { EntryTable, LedgerTab, QueueTab } from './LedgerTab.jsx'
import { CONTROL_ROLES, FIN_ROLES, money } from './shared.jsx'

const CURRENCIES = ['PKR', 'AED', 'SAR', 'QAR', 'KWD', 'OMR', 'BHD', 'INR', 'BDT', 'GBP', 'EUR', 'USD', 'CAD', 'AUD', 'MYR', 'SGD', 'TRY', 'EGP']

function Overview({ summary, currency }) {
  if (!summary) return null
  return (
    <div className="mb-6 grid gap-3 sm:grid-cols-4">
      <Stat label="Money in" value={money(summary.money_in, currency)} tone="text-kashi-700" hint="This month" />
      <Stat label="Money out" value={money(summary.money_out, currency)} hint="This month" />
      <Stat label="Net" value={money(summary.net, currency)} tone={Number(summary.net) < 0 ? 'text-red-700' : 'text-ink-900'} hint="This month" />
      <Stat label="Needs a look" value={`${summary.open_flags} ${summary.open_flags === 1 ? 'flag' : 'flags'} · ${summary.pending_claims} ${summary.pending_claims === 1 ? 'claim' : 'claims'}`} hint="Flags and claims waiting for review" />
    </div>
  )
}

function AiTab({ settings, canSet, onCurrency }) {
  const metrics = useApi('/finance/ai-metrics')
  const [currency, setCurrency] = useState('')
  const [error, setError] = useState('')
  const toast = useToast()
  const a = metrics.data?.anomaly
  const r = metrics.data?.receipt

  async function save() {
    setError('')
    try {
      const out = await api('/finance/settings', { method: 'PUT', body: { currency: currency || settings.currency } })
      toast(`Ledger currency set to ${out.currency}`)
      onCurrency()
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <div className="grid animate-page-in gap-6 lg:grid-cols-2">
      <Card title="Receipt reader" description="Reads a photo of a bill and fills in the entry form. You check every field before it is saved.">
        {r ? (
          <div className="space-y-2 text-sm text-ink-700">
            <p>PaddleOCR (PP-OCRv4) models on ONNX Runtime read the text. A trained ranker picks the total from every number on the receipt, so the cash handed over or a subtotal is not mistaken for it.</p>
            <p>On {r.data}: total correct {Math.round(r.test_accuracy.total * 100)}% (taking the largest number: {Math.round(r.test_accuracy.baseline_largest * 100)}%), date {Math.round(r.test_accuracy.date * 100)}%.</p>
          </div>
        ) : <p className="text-sm text-ink-500">Loading…</p>}
      </Card>
      <Card title="Anomaly flags" description="Every entry is compared with your own past entries of the same type and for the same person or supplier.">
        {a ? (
          <div className="space-y-2 text-sm text-ink-700">
            <p>An Isolation Forest scores how unusual an entry is, using measures that do not depend on your currency, plus rules for likely duplicates, entries long after their event and overpayments.</p>
            <p>On {a.test_entries.toLocaleString()} simulated entries: precision {a.test.precision}, recall {a.test.recall}, F1 {a.test.f1}; the "three times the usual amount" rule scores F1 {a.baseline_rule.f1}.</p>
          </div>
        ) : <p className="text-sm text-ink-500">Loading…</p>}
      </Card>
      {canSet && (
        <Card title="Ledger currency" description={settings?.is_set ? 'Amounts are recorded in this currency.' : 'Suggested from your time zone. Confirm it before recording amounts.'}>
          <div className="flex items-end gap-3">
            <SelectField id="cur" label="Currency" className="w-40" options={CURRENCIES.map((c) => ({ value: c, label: c }))}
              value={currency || settings?.currency || 'PKR'} onChange={(e) => setCurrency(e.target.value)} />
            <Button onClick={save}>Save</Button>
          </div>
          <div className="mt-3"><Alert key={error}>{error}</Alert></div>
        </Card>
      )}
    </div>
  )
}

function MyClaims({ currency, onOpen, onAdd, version }) {
  const { data, error } = useApi(`/finance/claims/mine?v=${version}`)
  return (
    <Card bodyClassName="" title="My expense claims" description="Fuel, petty cash and other costs you paid for the company. Accounts approves each claim."
      actions={<Button onClick={onAdd}><Icon name="plus" className="h-4 w-4" strokeWidth={2.2} /> New claim</Button>}>
      <div className="pt-4">
        {error && <div className="px-6 pb-4"><Alert>{error}</Alert></div>}
        <EntryTable entries={data} currency={currency} onOpen={onOpen} empty={{ title: 'No claims yet', text: 'Take a photo of the receipt and submit it here.' }} />
      </div>
    </Card>
  )
}

export function FinancePage() {
  const { user, company } = useAuth()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const fin = FIN_ROLES.includes(user.role)
  const tab = params.get('tab') || (fin ? 'ledger' : 'claims')
  const today = todayIn(company.timezone)
  const [range, setRange] = useState({ from: today.slice(0, 8) + '01', to: today })
  const [wageRange, setWageRange] = useState({ from: addDays(today, -13), to: today })
  const [version, setVersion] = useState(0)
  const [modal, setModal] = useState(null) // { entry?, claim?, preset? }
  const [openId, setOpenId] = useState(null)
  const settings = useApi(`/finance/settings?v=${version}`)
  const summary = useApi(fin ? `/finance/summary${query({ v: version })}` : null)
  const currency = settings.data?.currency || 'PKR'
  const bump = () => setVersion((v) => v + 1)

  const tabs = fin
    ? [
        { id: 'ledger', label: 'Ledger', icon: 'wallet' },
        { id: 'claims', label: 'Claims', icon: 'receipt', count: summary.data?.pending_claims || undefined },
        { id: 'flags', label: 'Flags', icon: 'alert', count: summary.data?.open_flags || undefined },
        { id: 'balances', label: 'Client balances', icon: 'users' },
        { id: 'wages', label: 'Wages due', icon: 'badge' },
        { id: 'ai', label: 'AI & settings', icon: 'sparkle' },
      ]
    : [{ id: 'claims', label: 'My claims', icon: 'receipt' }]

  function saved(entry, isNew) {
    toast(isNew ? (entry.status === 'pending' ? 'Claim submitted for approval' : 'Entry saved') : 'Entry updated')
    if (entry.anomaly_status === 'flagged' && fin) toast('This entry was flagged as unusual. Open it to see why.')
    // The ledger shows this month by default; a receipt from last month would be saved but out of
    // sight. Widen the dates so the entry just saved is always in the list.
    if (entry.status !== 'pending' && (entry.entry_date < range.from || entry.entry_date > range.to)) {
      setRange({ from: entry.entry_date < range.from ? entry.entry_date : range.from, to: entry.entry_date > range.to ? entry.entry_date : range.to })
      toast(`Showing entries from ${entry.entry_date < range.from ? entry.entry_date : range.from} so you can see it`)
    }
    bump()
  }

  const open = (e) => setOpenId(e.id)
  return (
    <>
      <PageHeader context="M5 · Finance" photos={[PHOTOS.hallTables, PHOTOS.tableDay]} title="Finance & Ledger"
        description="Client payments, supplier bills, wages, fuel and petty cash against each event and person. Scan a receipt to fill the form; unusual entries are flagged for a second look." />
      {fin && settings.data && !settings.data.is_set && CONTROL_ROLES.includes(user.role) && (
        <div className="mb-6"><Alert tone="warning">Your ledger currency is suggested as {currency}. Confirm or change it under AI &amp; settings.</Alert></div>
      )}
      {fin && <Overview summary={summary.data} currency={currency} />}
      <Tabs value={tab} onChange={(id) => setParams({ tab: id }, { replace: true })} tabs={tabs} />

      {!fin && <MyClaims currency={currency} onOpen={open} onAdd={() => setModal({ claim: true })} version={version} />}
      {fin && tab === 'ledger' && <LedgerTab currency={currency} range={range} setRange={setRange} onOpen={open} onAdd={() => setModal({})} version={version} />}
      {fin && tab === 'claims' && (
        <QueueTab path="/finance/entries?status=pending" title="Claims waiting for approval" currency={currency} onOpen={open} version={version}
          description="Expense claims from staff and drivers. Open one to see the receipt, then approve or reject it."
          empty={{ title: 'No claims waiting', text: 'Staff and drivers submit fuel and petty cash claims from their phones.' }} />
      )}
      {fin && tab === 'flags' && (
        <QueueTab path="/finance/entries?flagged=true" title="Flagged entries" currency={currency} onOpen={open} version={version}
          description="Entries that look unusual compared with your own history. Mark each one as fine or as a real problem."
          empty={{ title: 'Nothing flagged', text: 'Unusual payments, duplicates and late claims will appear here.' }} />
      )}
      {fin && tab === 'balances' && (
        <BalancesTab currency={currency} onOpen={open} version={version}
          onRecordPayment={(b) => setModal({ preset: { kind: 'client_payment', booking_id: b.booking_id, amount: String(Number(b.due)) } })} />
      )}
      {fin && tab === 'wages' && <WagesTab currency={currency} range={wageRange} setRange={setWageRange} onChanged={bump} />}
      {fin && tab === 'ai' && <AiTab settings={settings.data} canSet={CONTROL_ROLES.includes(user.role)} onCurrency={bump} />}

      <EntryModal open={Boolean(modal)} entry={modal?.entry} claim={modal?.claim} preset={modal?.preset} currency={currency}
        onClose={() => setModal(null)} onSaved={saved} />
      <EntryDetail entryId={openId} currency={currency} onClose={() => setOpenId(null)} onChanged={bump}
        onEdit={(entry) => { setOpenId(null); setModal({ entry }) }} />
    </>
  )
}
