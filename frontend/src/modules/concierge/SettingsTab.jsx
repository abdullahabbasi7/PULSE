import { useEffect, useState } from 'react'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { Alert, Badge, Button, Card, CONTROL, Field, Skeleton, useToast } from '../../components/ui/index.js'
import { api, errorText } from '../../lib/api.js'
import { useApi } from '../../lib/useApi.js'

function Copyable({ label, value }) {
  const toast = useToast()
  return (
    <div>
      <p className="mb-1.5 text-sm font-medium text-ink-700">{label}</p>
      <div className="flex gap-2">
        <input readOnly className={`${CONTROL} font-mono text-xs`} value={value} aria-label={label} />
        <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(value).then(() => toast('Copied'))}>Copy</Button>
      </div>
    </div>
  )
}

// WhatsApp connection (FR44.1) and the automatic-reply switch (FR44.15).
export function SettingsTab() {
  const { user } = useAuth()
  const toast = useToast()
  const { data, setData, error } = useApi('/concierge/settings')
  const [form, setForm] = useState(null)
  const [busy, setBusy] = useState(false)
  const [saveError, setSaveError] = useState('')
  const isOwner = user.role === 'owner'

  useEffect(() => {
    if (data && !form) {
      setForm({ phone_number_id: data.phone_number_id || '', display_phone: data.display_phone || '', welcome_note: data.welcome_note || '', access_token: '', app_secret: '', auto_reply: data.auto_reply, enabled: data.enabled })
    }
  }, [data, form])

  if (error) return <Alert>{error}</Alert>
  if (!data || !form) return <Skeleton className="h-64 w-full" />

  const webhook = `${window.location.origin}/api/v1/concierge/webhook/${data.webhook_key}`
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function save() {
    setBusy(true)
    setSaveError('')
    const body = { ...form }
    if (!body.access_token) delete body.access_token
    if (!body.app_secret) delete body.app_secret
    try {
      const saved = await api('/concierge/settings', { method: 'PUT', body })
      setData(saved)
      setForm({ ...form, access_token: '', app_secret: '' })
      toast('WhatsApp settings saved')
    } catch (err) {
      setSaveError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  async function rotate() {
    if (!window.confirm('Make a new webhook address? The old address stops working until you paste the new one into the Meta app.')) return
    try {
      setData(await api('/concierge/settings/rotate-key', { method: 'POST' }))
      toast('New webhook address made')
    } catch (err) {
      toast(errorText(err), 'danger')
    }
  }

  return (
    <div className="grid animate-page-in items-start gap-5 lg:grid-cols-2">
      <Card title="WhatsApp Business number" description="From the Meta app dashboard: WhatsApp → API setup." reveal={false}
        actions={<Badge tone={data.connected ? 'success' : 'warning'} dot>{data.connected ? 'Connected' : 'Not connected'}</Badge>}>
        <fieldset disabled={!isOwner} className="space-y-4">
          <Field id="wa_pnid" label="Phone number ID" value={form.phone_number_id} onChange={set('phone_number_id')} hint="Digits only, e.g. 106540352242922" />
          <Field id="wa_display" label="Number clients see" value={form.display_phone} onChange={set('display_phone')} placeholder="+92 300 0000000" />
          <Field id="wa_token" label="Access token" type="password" value={form.access_token} onChange={set('access_token')}
            hint={data.has_access_token ? 'Saved. Leave empty to keep it, or paste a new one.' : 'A permanent token from a system user is best.'} />
          <Field id="wa_secret" label="App secret" type="password" value={form.app_secret} onChange={set('app_secret')}
            hint={data.has_app_secret ? 'Saved. Leave empty to keep it.' : 'App settings → Basic → App secret. Used to check that messages really come from WhatsApp.'} />
          <div>
            <label htmlFor="wa_note" className="mb-1.5 block text-sm font-medium text-ink-700">Extra line after the greeting (optional)</label>
            <textarea id="wa_note" dir="auto" rows={2} className={CONTROL} value={form.welcome_note} onChange={set('welcome_note')} placeholder="Ramzan offer: 10% off iftar packages." />
          </div>
          <label className="flex items-center gap-2 text-sm text-ink-700">
            <input type="checkbox" checked={form.auto_reply} onChange={set('auto_reply')} />
            Assistant replies automatically (when off, every message waits for staff)
          </label>
          <label className="flex items-center gap-2 text-sm text-ink-700">
            <input type="checkbox" checked={form.enabled} onChange={set('enabled')} />
            Accept messages from WhatsApp
          </label>
          <Alert>{saveError}</Alert>
          {isOwner ? <Button onClick={save} loading={busy}>Save</Button> : <p className="text-sm text-ink-500">Only the owner can change these settings.</p>}
        </fieldset>
      </Card>
      <Card title="Webhook for the Meta app" description="Paste both values in WhatsApp → Configuration → Webhook, then subscribe to the messages field." reveal={false}>
        <div className="space-y-4">
          <Copyable label="Callback URL" value={webhook} />
          <Copyable label="Verify token" value={data.verify_token} />
          <p className="text-xs leading-relaxed text-ink-500">
            The address must be reachable from the internet over https. In a Codespace, set port 5173 to Public in the Ports tab and use that address.
            WhatsApp only lets you send free text within 24 hours of the client's last message.
          </p>
          {isOwner && <Button size="sm" variant="ghost" onClick={rotate}>Make a new address</Button>}
          <div className="rounded-xl bg-ink-50 p-3 text-sm text-ink-700">
            Answer writer: <strong>{data.llm === 'claude' ? `Claude (${data.llm_model})` : 'knowledge-base passages'}</strong>
            <p className="mt-1 text-xs text-ink-500">Set CONCIERGE_LLM=claude on the server to let Claude word answers in the client's language.</p>
          </div>
        </div>
      </Card>
    </div>
  )
}
