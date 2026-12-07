import { useState } from 'react'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Button, Field, Modal, SelectField, useFormGuard } from '../../components/ui/index.js'
import { api, errorText } from '../../lib/api.js'
import { todayIn } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'
import { CLAIM_KINDS, KIND, KINDS, METHODS, ReceiptImage, ReceiptScanner, ScanNote, useBookingChoices } from './shared.jsx'

function blank(today, claim) {
  return {
    kind: claim ? 'fuel' : 'supplier_bill', entry_date: today, amount: '', method: 'cash', booking_id: '', staff_id: '',
    party_name: '', reference: '', description: '', receipt_id: null, ocr_used: false,
  }
}

function fromEntry(e) {
  return {
    kind: e.kind, entry_date: e.entry_date, amount: String(Number(e.amount)), method: e.method, booking_id: e.booking_id || '',
    staff_id: e.staff_id || '', party_name: e.party_name || '', reference: e.reference || '', description: e.description || '',
    receipt_id: e.receipt_id, ocr_used: e.ocr_used,
  }
}

// Add or edit a ledger entry; with `claim`, a staff member's own expense claim.
export function EntryModal({ open, entry, claim = false, currency, preset, onClose, onSaved }) {
  const { company } = useAuth()
  const guard = useFormGuard()
  const today = todayIn(company.timezone)
  const bookings = useBookingChoices(open && !claim)
  const staff = useApi(open && !claim ? '/attendance/staff' : null)
  const [form, setForm] = useState(null)
  const [scan, setScan] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current = form || (entry ? fromEntry(entry) : { ...blank(today, claim), ...preset })
  const set = (key) => (e) => setForm({ ...current, [key]: e.target.value })
  const needs = KIND[current.kind]?.needs

  function close() {
    setForm(null)
    setScan(null)
    setError('')
    onClose()
  }

  // On a transfer slip, money out goes to the payee ("Sending to") and money in comes from
  // the payer ("Sending from"); other receipts only have the shop name.
  const partyFrom = (result, kind) =>
    (KIND[kind]?.dir === 'in' ? result.payer : result.payee) || result.vendor || ''

  function changeKind(e) {
    const kind = e.target.value
    const auto = scan && current.party_name === partyFrom(scan, current.kind)
    setForm({ ...current, kind, party_name: auto ? partyFrom(scan, kind) : current.party_name })
  }

  function scanned(result) {
    setScan(result)
    const suggested = claim ? (CLAIM_KINDS.some((k) => k.value === result.kind) ? result.kind : 'other_expense') : result.kind
    setForm({
      ...current,
      receipt_id: result.receipt_id,
      ocr_used: result.total != null,
      amount: result.total != null ? String(Number(result.total)) : current.amount,
      entry_date: result.date || current.entry_date,
      party_name: !claim && !current.party_name ? partyFrom(result, entry ? current.kind : suggested) : current.party_name,
      kind: entry ? current.kind : suggested,
      method: result.method || current.method,
      reference: current.reference || result.reference || '',
    })
  }

  async function save() {
    if (!guard()) return
    setBusy(true)
    setError('')
    const body = {
      entry_date: current.entry_date, amount: current.amount.trim(), method: current.method,
      reference: current.reference || null, description: current.description || null,
      booking_id: current.booking_id || null, receipt_id: current.receipt_id || null,
    }
    if (!entry) body.ocr_used = current.ocr_used
    if (!claim) {
      body.staff_id = current.staff_id || null
      body.party_name = current.party_name || null
    }
    if (!entry) body.kind = current.kind
    try {
      const saved = entry
        ? await api(`/finance/entries/${entry.id}`, { method: 'PATCH', body })
        : await api(claim ? '/finance/claims' : '/finance/entries', { method: 'POST', body })
      onSaved(saved, !entry)
      close()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const kinds = claim ? CLAIM_KINDS : KINDS
  const staffOptions = [{ value: '', label: needs === 'staff' ? 'Choose a staff member' : 'No staff member' },
    ...(staff.data || []).filter((s) => s.is_active || s.id === current.staff_id).map((s) => ({ value: s.id, label: `${s.full_name} · ${s.designation}` }))]
  const bookingOptions = [{ value: '', label: needs === 'booking' ? 'Choose the booking' : 'Not linked to an event' }, ...bookings]

  return (
    <Modal
      open={open}
      onClose={close}
      icon={claim ? 'receipt' : 'wallet'}
      size="lg"
      title={entry ? 'Edit entry' : claim ? 'New expense claim' : 'New ledger entry'}
      description={
        claim
          ? 'Claim fuel, petty cash or another expense you paid. Add a photo of the receipt; accounts will approve it.'
          : 'Record money received or paid. Scan a receipt to fill in the form.'
      }
      footer={
        <>
          <Button variant="ghost" onClick={close}>Cancel</Button>
          <Button onClick={save} loading={busy}>{entry ? 'Save changes' : claim ? 'Submit claim' : 'Save entry'}</Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <ReceiptScanner onScanned={scanned} onError={setError} />
          {current.receipt_id && <span className="text-sm text-kashi-700">Receipt photo attached</span>}
        </div>
        <ScanNote scan={scan} currency={currency} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField id="f_kind" label="Type" options={kinds.map((k) => ({ value: k.value, label: `${k.label} (${k.dir === 'in' ? 'money in' : 'money out'})` }))}
            value={current.kind} onChange={changeKind} disabled={Boolean(entry)} />
          <Field id="f_date" type="date" kind="date" required label="Date" value={current.entry_date} max={today} onChange={set('entry_date')} />
          <Field id="f_amount" kind="money" required label={`Amount (${currency})`} inputMode="decimal" value={current.amount} onChange={set('amount')} />
          <SelectField id="f_method" label="Paid by" options={METHODS} value={current.method} onChange={set('method')} />
          {!claim && (
            <SelectField id="f_booking" label="Event" options={bookingOptions} value={current.booking_id} onChange={set('booking_id')}
              className="sm:col-span-2" />
          )}
          {!claim && needs !== 'booking' && (
            <SelectField id="f_staff" label="Staff member" options={staffOptions} value={current.staff_id} onChange={set('staff_id')} />
          )}
          {!claim && (needs === 'party' || needs === 'any') && (
            <Field id="f_party" label={needs === 'party' ? 'Supplier' : 'Paid to / received from'} value={current.party_name}
              onChange={set('party_name')} required={needs === 'party' && !current.staff_id} />
          )}
          <Field id="f_ref" label="Reference (bill or cheque number)" value={current.reference} onChange={set('reference')} />
          <Field id="f_desc" label="Description" value={current.description} onChange={set('description')} className="sm:col-span-2" />
        </div>
        {entry?.receipt_id && !scan && <ReceiptImage receiptId={entry.receipt_id} />}
        <Alert key={error}>{error}</Alert>
      </div>
    </Modal>
  )
}
