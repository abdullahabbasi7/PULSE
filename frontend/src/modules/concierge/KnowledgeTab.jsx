import { useState } from 'react'
import { Alert, Badge, Button, Card, CONTROL, EmptyState, Field, Modal, SelectField, Skeleton, useToast } from '../../components/ui/index.js'
import { api, errorText } from '../../lib/api.js'
import { KB_KINDS, KB_KIND_LABEL } from './shared.js'

function EntryModal({ entry, onClose, onSaved }) {
  const [form, setForm] = useState(entry ? { kind: entry.kind, title: entry.title, body: entry.body, is_active: entry.is_active } : { kind: 'menu', title: '', body: '', is_active: true })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    setError('')
    try {
      const saved = entry
        ? await api(`/concierge/knowledge/${entry.id}`, { method: 'PATCH', body: form })
        : await api('/concierge/knowledge', { method: 'POST', body: form })
      onSaved(saved)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      size="lg"
      onClose={onClose}
      title={entry ? 'Edit entry' : 'Add to knowledge base'}
      description="The assistant answers clients only from these entries. Write one fact per line; prices and terms exactly as you offer them."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={busy}>Save</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-[14rem_1fr]">
        <SelectField id="kb_kind" label="Kind" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} options={KB_KINDS} />
        <Field id="kb_title" label="Title" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g. Wedding menu" />
      </div>
      <label htmlFor="kb_body" className="mb-1.5 mt-4 block text-sm font-medium text-ink-700">Text</label>
      <textarea id="kb_body" dir="auto" rows={10} className={CONTROL} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
      <label className="mt-3 flex items-center gap-2 text-sm text-ink-700">
        <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        Use this entry in answers
      </label>
      <div className="mt-3"><Alert>{error}</Alert></div>
    </Modal>
  )
}

function SearchTester() {
  const [question, setQuestion] = useState('')
  const [hits, setHits] = useState(null)
  const [error, setError] = useState('')
  async function run(e) {
    e.preventDefault()
    if (!question.trim()) return
    try {
      setHits(await api('/concierge/knowledge/search', { method: 'POST', body: { question } }))
      setError('')
    } catch (err) {
      setError(errorText(err))
    }
  }
  return (
    <Card title="Test a question" description="See which passage the assistant would answer from, in any language." reveal={false}>
      <form onSubmit={run} className="flex gap-2">
        <input dir="auto" className={CONTROL} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="advance kitna dena hoga?" aria-label="Question" />
        <Button type="submit" variant="secondary">Search</Button>
      </form>
      <div className="mt-3"><Alert>{error}</Alert></div>
      {hits && hits.length === 0 && (
        <p className="mt-3 text-sm text-ink-500">
          No matching passage. The assistant won't answer this from the knowledge base: a greeting or small talk gets a
          welcome reply, and anything else is passed to your team.
        </p>
      )}
      <ol className="mt-3 space-y-2">
        {hits?.map((h, i) => (
          <li key={i} className={`rounded-xl p-3 text-sm ring-1 ${h.used ? 'bg-kashi-50 ring-kashi-200' : 'bg-white ring-ink-200'}`}>
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="font-semibold text-ink-900">{h.title}</span>
              <span className="tabular text-xs text-ink-500">score {h.score.toFixed(2)} {h.used && '· would be used'}</span>
            </div>
            <p className="whitespace-pre-line text-ink-600">{h.text.split(': ').slice(1).join(': ')}</p>
          </li>
        ))}
      </ol>
    </Card>
  )
}

export function KnowledgeTab({ entries, setEntries, error, canEdit }) {
  const toast = useToast()
  const [editing, setEditing] = useState(null)

  async function remove(entry) {
    if (!window.confirm(`Delete "${entry.title}"? The assistant will stop using it.`)) return
    try {
      await api(`/concierge/knowledge/${entry.id}`, { method: 'DELETE' })
      setEntries(entries.filter((e) => e.id !== entry.id))
      toast('Entry deleted')
    } catch (err) {
      toast(errorText(err), 'danger')
    }
  }

  function saved(entry) {
    const exists = entries.some((e) => e.id === entry.id)
    setEntries(exists ? entries.map((e) => (e.id === entry.id ? entry : e)) : [...entries, entry])
    setEditing(null)
    toast('Saved and indexed')
  }

  return (
    <div className="grid animate-page-in items-start gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="space-y-4">
        {canEdit && (
          <div className="flex justify-end">
            <Button onClick={() => setEditing('new')}>Add entry</Button>
          </div>
        )}
        <Alert>{error}</Alert>
        {!entries && !error && <Skeleton className="h-40 w-full" />}
        {entries?.length === 0 && (
          <EmptyState title="The knowledge base is empty" icon="sparkle">
            Add your menus, packages with per-head prices, and terms such as advance and cancellation. Until then the assistant passes every question to staff.
          </EmptyState>
        )}
        {entries?.map((entry) => (
          <Card key={entry.id} reveal={false}
            title={entry.title}
            description={`${KB_KIND_LABEL[entry.kind]} · ${entry.passages} passage${entry.passages === 1 ? '' : 's'} indexed`}
            actions={
              <div className="flex items-center gap-2">
                {!entry.is_active && <Badge>Off</Badge>}
                {canEdit && <Button size="sm" variant="ghost" onClick={() => setEditing(entry)}>Edit</Button>}
                {canEdit && <Button size="sm" variant="danger" onClick={() => remove(entry)}>Delete</Button>}
              </div>
            }
          >
            <p dir="auto" className="whitespace-pre-line text-sm leading-relaxed text-ink-700">{entry.body}</p>
          </Card>
        ))}
      </div>
      <SearchTester />
      {editing && <EntryModal entry={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={saved} />}
    </div>
  )
}
