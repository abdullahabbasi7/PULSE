import { useEffect, useRef, useState } from 'react'
import { Badge, Button } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, ApiError, errorText, getTokens } from '../../lib/api.js'
import { useApi } from '../../lib/useApi.js'

export const FIN_ROLES = ['owner', 'manager', 'accounts']
export const CONTROL_ROLES = ['owner', 'accounts']

export const KINDS = [
  { value: 'client_payment', label: 'Client payment', dir: 'in', needs: 'booking' },
  { value: 'client_refund', label: 'Client refund', dir: 'out', needs: 'booking' },
  { value: 'supplier_bill', label: 'Supplier bill', dir: 'out', needs: 'party' },
  { value: 'wage', label: 'Wage', dir: 'out', needs: 'staff' },
  { value: 'salary', label: 'Salary', dir: 'out', needs: 'staff' },
  { value: 'staff_advance', label: 'Staff advance', dir: 'out', needs: 'staff' },
  { value: 'fuel', label: 'Fuel', dir: 'out', needs: 'any' },
  { value: 'petty_cash', label: 'Petty cash', dir: 'out', needs: 'any' },
  { value: 'other_income', label: 'Other income', dir: 'in', needs: 'any' },
  { value: 'other_expense', label: 'Other expense', dir: 'out', needs: 'any' },
]
export const KIND = Object.fromEntries(KINDS.map((k) => [k.value, k]))
export const CLAIM_KINDS = KINDS.filter((k) => ['fuel', 'petty_cash', 'other_expense'].includes(k.value))

export const METHODS = [
  { value: 'cash', label: 'Cash' },
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'card', label: 'Card' },
  { value: 'cheque', label: 'Cheque' },
  { value: 'mobile_wallet', label: 'Mobile wallet' },
  { value: 'other', label: 'Other' },
]

const STATUS = {
  posted: { tone: 'success', label: 'Posted' },
  pending: { tone: 'warning', label: 'Pending' },
  rejected: { tone: 'danger', label: 'Rejected' },
  void: { tone: 'neutral', label: 'Void' },
}

export function StatusBadge({ status }) {
  const s = STATUS[status] || STATUS.posted
  return <Badge tone={s.tone}>{s.label}</Badge>
}

export function FlagBadge({ entry }) {
  if (entry.anomaly_status === 'flagged') return <Badge tone="danger" dot>Flagged</Badge>
  if (entry.anomaly_status === 'confirmed') return <Badge tone="danger">Problem confirmed</Badge>
  if (entry.anomaly_status === 'cleared') return <Badge tone="success">Checked</Badge>
  return null
}

// The company's currency, from the ledger settings.
export function useCurrency() {
  const { data } = useApi('/finance/settings')
  return data?.currency || 'PKR'
}

export function money(value, currency, { sign = false } = {}) {
  if (value == null || value === '') return '—'
  const n = Number(value)
  let text
  try {
    text = new Intl.NumberFormat('en', { style: 'currency', currency, currencyDisplay: 'code', maximumFractionDigits: 3 }).format(Math.abs(n))
  } catch {
    text = `${currency} ${Math.abs(n).toLocaleString('en')}`
  }
  text = text.replace(/ /g, ' ')
  if (n < 0) return `−${text}`
  return sign ? `+${text}` : text
}

// Bookings from six months back to three months ahead, for linking entries to events.
export function useBookingChoices(enabled = true) {
  const { data } = useApi(enabled ? '/finance/bookings' : null)
  return (data || []).map((b) => ({ value: b.id, label: b.label, status: b.status }))
}

// Shrinks a photo in the browser before upload (receipts stay readable at 1600 px).
function shrink(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('The photo could not be read.'))
    reader.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('This file is not a photo PULSE can read. Use a JPEG or PNG.'))
      img.onload = () => {
        const scale = Math.min(1, 1600 / Math.max(img.width, img.height))
        const canvas = document.createElement('canvas')
        canvas.width = Math.round(img.width * scale)
        canvas.height = Math.round(img.height * scale)
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height)
        resolve(canvas.toDataURL('image/jpeg', 0.88))
      }
      img.src = reader.result
    }
    reader.readAsDataURL(file)
  })
}

// "Scan receipt" button: takes or picks a photo, reads it on the server and hands back
// the suggested fields. The person checks them before saving.
export function ReceiptScanner({ onScanned, onError }) {
  const input = useRef(null)
  const [busy, setBusy] = useState(false)

  async function picked(e) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setBusy(true)
    onError?.('')
    try {
      const image = await shrink(file)
      const result = await api('/finance/receipts/scan', { method: 'POST', body: { image } })
      onScanned(result, image)
    } catch (err) {
      onError?.(err instanceof ApiError ? errorText(err) : err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <input ref={input} type="file" accept="image/*" capture="environment" className="hidden" onChange={picked} />
      <Button variant="soft" onClick={() => input.current?.click()} loading={busy}>
        <Icon name="camera" className="h-4 w-4" />
        {busy ? 'Reading receipt…' : 'Scan receipt'}
      </Button>
    </>
  )
}

// Shows a stored receipt photo (fetched with the sign-in token).
export function ReceiptImage({ receiptId, className = '' }) {
  const [src, setSrc] = useState('')
  useEffect(() => {
    if (!receiptId) return undefined
    let url = ''
    let alive = true
    const tokens = getTokens()
    fetch(`/api/v1/finance/receipts/${receiptId}/image`, {
      headers: tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {},
    })
      .then((r) => (r.ok ? r.blob() : null))
      .then((blob) => {
        if (blob && alive) {
          url = URL.createObjectURL(blob)
          setSrc(url)
        }
      })
      .catch(() => {})
    return () => {
      alive = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [receiptId])
  if (!receiptId) return null
  if (!src) return <div className={`skeleton h-40 w-full ${className}`} />
  return (
    <a href={src} target="_blank" rel="noreferrer">
      <img src={src} alt="Receipt photo" className={`max-h-80 w-full rounded-xl object-contain ring-1 ring-ink-200 ${className}`} />
    </a>
  )
}

// What the receipt reader found, shown above the form.
export function ScanNote({ scan, currency }) {
  if (!scan) return null
  const read = scan.total != null
  return (
    <div className="rounded-xl bg-brand-50 px-4 py-3 text-sm text-brand-900 ring-1 ring-inset ring-brand-100">
      <p className="flex items-center gap-2 font-semibold">
        <Icon name="sparkle" className="h-4 w-4" />
        {read ? 'Filled in from the receipt. Check each field before saving.' : 'The receipt could not be read clearly. Enter the amounts by hand.'}
      </p>
      {read && (
        <p className="mt-1 text-brand-800">
          Total {money(scan.total, scan.currency || currency)}
          {scan.date && ` · dated ${scan.date}`}
          {scan.payer && scan.payee ? ` · ${scan.payer} → ${scan.payee}` : scan.vendor && ` · ${scan.vendor}`}
          {scan.method && ` · ${METHODS.find((m) => m.value === scan.method)?.label || scan.method}`}
          {` · ${Math.round(scan.confidence * 100)}% sure of the total · ${scan.seconds}s`}
        </p>
      )}
      {read && scan.direction_reason && (
        <p className="mt-1 text-brand-800">{scan.direction_reason} You can change the Type below.</p>
      )}
      {scan.currency_matches === false && (
        <p className="mt-1 font-medium text-saffron-800">
          The receipt is in {scan.currency}, but your ledger is in {currency}. Convert the amount before saving.
        </p>
      )}
    </div>
  )
}
