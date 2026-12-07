// M4 · WhatsApp concierge — owner: Abdullah Iftikhar Abbasi
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { PageHeader, Tabs } from '../../components/ui/index.js'
import { PHOTOS } from '../../components/EventPhotos.jsx'
import { useApi } from '../../lib/useApi.js'
import { InboxTab } from './InboxTab.jsx'
import { KnowledgeTab } from './KnowledgeTab.jsx'
import { SettingsTab } from './SettingsTab.jsx'
import { SimulatorTab } from './SimulatorTab.jsx'

export function ConciergePage() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'inbox'
  const selected = params.get('chat') || ''
  const summary = useApi('/concierge/conversations/summary', { refreshMs: 15000 })
  const knowledge = useApi('/concierge/knowledge')
  const canManage = ['owner', 'manager'].includes(user.role)

  const go = (next) => setParams((p) => ({ ...Object.fromEntries(p), ...next }), { replace: true })

  const tabs = [
    { id: 'inbox', label: 'Inbox', icon: 'phone', count: summary.data?.waiting || undefined },
    { id: 'simulator', label: 'Simulator', icon: 'play' },
    { id: 'knowledge', label: 'Knowledge base', icon: 'sparkle', count: knowledge.data?.length },
  ]
  if (canManage) tabs.push({ id: 'settings', label: 'WhatsApp', icon: 'settings' })

  return (
    <>
      <PageHeader
        context="M4 · WhatsApp concierge"
        photos={[PHOTOS.tableDay, PHOTOS.hallTables]}
        title="WhatsApp Concierge"
        description="An assistant on your WhatsApp number answers in English, Urdu and Roman Urdu from your own menus and terms, collects event details, and passes chats to your team when a person is needed."
      />
      <Tabs value={tab} onChange={(id) => go({ tab: id })} tabs={tabs} />
      {tab === 'inbox' && <InboxTab selected={selected} setSelected={(id) => go({ chat: id })} onChanged={summary.reload} />}
      {tab === 'simulator' && <SimulatorTab onChanged={summary.reload} openInInbox={(id) => go({ tab: 'inbox', chat: id })} />}
      {tab === 'knowledge' && <KnowledgeTab entries={knowledge.data} setEntries={knowledge.setData} error={knowledge.error} canEdit={canManage} />}
      {tab === 'settings' && canManage && <SettingsTab />}
    </>
  )
}
