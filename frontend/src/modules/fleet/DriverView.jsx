// The driver's phone screen (FR46.5, FR46.6, FR46.9): next stop, big buttons, location sharing.
import { useEffect, useRef, useState } from 'react'
import { Alert, Badge, Button, Card, EmptyState, Field, Modal, Skeleton, useToast } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { useApi } from '../../lib/useApi.js'
import { clockTime, formatDate } from '../../lib/format.js'
import { fleetSocket, StopStatus, TripStatus, windowText } from './shared.jsx'

const SEND_EVERY_MS = 10000
const SEND_IF_MOVED_M = 25

function metres(a, b) {
  const r = 6371000
  const toRad = (d) => (d * Math.PI) / 180
  const dLat = toRad(b.lat - a.lat)
  const dLng = toRad(b.lng - a.lng)
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2
  return 2 * r * Math.asin(Math.sqrt(h))
}

// Watches the phone's GPS and sends a fix every 10 s, or sooner after moving 25 m.
// Uses the WebSocket when connected, and the REST API when not.
function useLocationSharing(active, onUpdate) {
  const [state, setState] = useState({ sharing: false, error: '', last: null, via: '' })
  const ws = useRef(null)
  const lastSent = useRef(null)
  const update = useRef(onUpdate)
  update.current = onUpdate

  useEffect(() => {
    if (!active) return undefined
    if (!('geolocation' in navigator)) {
      setState((s) => ({ ...s, error: 'This browser cannot share location.' }))
      return undefined
    }
    let closed = false
    const connect = () => {
      ws.current = fleetSocket('driver')
      ws.current.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'error') setState((s) => ({ ...s, error: msg.detail }))
        if (msg.type === 'ack') update.current(msg)
      }
      ws.current.onclose = () => {
        if (!closed) setTimeout(connect, 5000)
      }
    }
    connect()

    const send = async (fix) => {
      lastSent.current = { ...fix, at: Date.now() }
      if (ws.current?.readyState === 1) {
        ws.current.send(JSON.stringify(fix))
        setState((s) => ({ ...s, sharing: true, error: '', last: new Date(), via: 'live' }))
      } else {
        try {
          const msg = await api('/fleet/positions', { method: 'POST', body: fix })
          update.current(msg)
          setState((s) => ({ ...s, sharing: true, error: '', last: new Date(), via: 'backup' }))
        } catch (err) {
          setState((s) => ({ ...s, error: errorText(err) }))
        }
      }
    }

    const watch = navigator.geolocation.watchPosition(
      (p) => {
        const fix = {
          lat: p.coords.latitude,
          lng: p.coords.longitude,
          accuracy_m: p.coords.accuracy ?? null,
          speed_kmh: p.coords.speed != null ? Math.round(p.coords.speed * 3.6 * 10) / 10 : null,
          heading: p.coords.heading != null && !Number.isNaN(p.coords.heading) ? p.coords.heading : null,
          recorded_at: new Date(p.timestamp).toISOString(),
        }
        const prev = lastSent.current
        if (!prev || Date.now() - prev.at >= SEND_EVERY_MS || metres(prev, fix) >= SEND_IF_MOVED_M) send(fix)
      },
      (err) =>
        setState((s) => ({
          ...s,
          sharing: false,
          error: err.code === 1 ? 'Location permission was refused. Allow location for this site in the browser settings.' : 'Waiting for a GPS signal…',
        })),
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 },
    )
    return () => {
      closed = true
      navigator.geolocation.clearWatch(watch)
      ws.current?.close()
      setState({ sharing: false, error: '', last: null, via: '' })
    }
  }, [active])

  return state
}

export function DriverView({ tz }) {
  const toast = useToast()
  const trips = useApi('/fleet/my/trips', { refreshMs: 30000 })
  const [share, setShare] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [skipping, setSkipping] = useState(null)
  const [reason, setReason] = useState('')

  const current = trips.data?.find((t) => t.status === 'in_progress')
  const upcoming = trips.data?.filter((t) => t.status === 'planned') || []
  const next = current?.stops.find((s) => s.id === current.next_stop_id)
  const location = useLocationSharing(Boolean(current) && share, (msg) => {
    if (msg.arrived_stop_id) {
      toast('You have arrived at the stop')
      trips.reload()
    }
  })

  async function act(path, body, message) {
    setBusy(path)
    setError('')
    try {
      await api(path, { method: 'POST', body })
      if (message) toast(message)
      await trips.reload()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy('')
    }
  }

  if (trips.error && !trips.data) return <Alert>{trips.error}</Alert>
  if (!trips.data) return <Skeleton className="h-48 w-full" />

  return (
    <div className="mx-auto max-w-xl space-y-5">
      <Alert key={error}>{error}</Alert>
      {current ? (
        <Card title={`${current.vehicle_name} · ${current.plate_number}`} actions={<TripStatus status={current.status} />} reveal={false}>
          <div className={`rounded-2xl p-4 ${location.sharing ? 'bg-kashi-50' : 'bg-saffron-50'}`}>
            <label className="flex items-center justify-between gap-3">
              <span className="font-semibold text-ink-900">Share my location</span>
              <input type="checkbox" className="h-6 w-6" checked={share} onChange={(e) => setShare(e.target.checked)} />
            </label>
            <p className="mt-1 text-sm text-ink-700">
              {share
                ? location.error || (location.last ? `Sent ${clockTime(location.last.toISOString(), tz)}${location.via === 'backup' ? ' (backup connection)' : ''}` : 'Finding your position…')
                : 'Your manager sees the van on the map only while this is on, and only during a trip.'}
            </p>
          </div>

          {next ? (
            <div className="mt-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-ink-500">
                Next stop · {current.stops.filter((s) => ['done', 'skipped'].includes(s.status)).length + 1} of {current.stops.length}
              </p>
              <p className="mt-1 font-display text-2xl text-ink-900">{next.place_name}</p>
              {next.address && <p className="text-ink-700">{next.address}</p>}
              {next.booking_label && <p className="text-sm text-ink-600">{next.booking_label}</p>}
              <div className="mt-2 flex flex-wrap gap-2 text-sm">
                <Badge tone="brand">Window {windowText(next, tz)}</Badge>
                {next.eta && <Badge tone={next.late ? 'danger' : 'success'}>ETA {clockTime(next.eta, tz)}</Badge>}
                <StopStatus stop={next} />
              </div>
              <div className="mt-5 grid gap-3">
                <a href={current.directions_url} target="_blank" rel="noreferrer">
                  <Button size="lg" variant="secondary" className="w-full"><Icon name="pin" className="h-5 w-5" /> Directions</Button>
                </a>
                {next.status === 'pending' && (
                  <Button size="lg" variant="soft" loading={busy.endsWith('arrive')} onClick={() => act(`/fleet/trips/${current.id}/stops/${next.id}/arrive`, undefined, 'Arrival recorded')}>
                    I have arrived
                  </Button>
                )}
                <Button size="lg" loading={busy.endsWith('done')} onClick={() => act(`/fleet/trips/${current.id}/stops/${next.id}/done`, undefined, 'Stop done')}>
                  <Icon name="check" className="h-5 w-5" /> Done here
                </Button>
                <Button size="lg" variant="ghost" onClick={() => setSkipping(next)}>Cannot complete this stop</Button>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-ink-700">All stops are finished.</p>
          )}

          <ol className="mt-6 space-y-1 border-t border-ink-100 pt-4 text-sm">
            {current.stops.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2">
                <span>{s.seq}. {s.place_name}</span>
                <StopStatus stop={s} />
              </li>
            ))}
          </ol>
        </Card>
      ) : (
        <Card><EmptyState title="No trip in progress" icon="truck">Start your next trip below when you are ready to leave.</EmptyState></Card>
      )}

      {upcoming.map((t) => (
        <Card key={t.id} title={`${formatDate(t.trip_date)} · leave ${clockTime(t.planned_start, tz)}`} description={`${t.vehicle_name} (${t.plate_number}) from ${t.start_place.name}`}>
          <ol className="space-y-1 text-sm">
            {t.stops.map((s) => (
              <li key={s.id}>{s.seq}. {s.place_name} <span className="text-ink-500">· {windowText(s, tz)}</span></li>
            ))}
          </ol>
          <Button size="lg" className="mt-4 w-full" disabled={Boolean(current)} loading={busy === `/fleet/trips/${t.id}/start`} onClick={() => { setShare(true); act(`/fleet/trips/${t.id}/start`, undefined, 'Trip started') }}>
            <Icon name="play" className="h-5 w-5" /> Start trip
          </Button>
        </Card>
      ))}

      <Modal
        open={Boolean(skipping)}
        onClose={() => setSkipping(null)}
        size="sm"
        tone="danger"
        icon="alert"
        title="Skip this stop?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setSkipping(null)}>Back</Button>
            <Button variant="danger" disabled={reason.trim().length < 3} onClick={() => {
              act(`/fleet/trips/${current.id}/stops/${skipping.id}/skip`, { reason }, 'Stop skipped')
              setSkipping(null)
              setReason('')
            }}>Skip stop</Button>
          </>
        }
      >
        <Field id="skip_reason" label="What happened?" value={reason} onChange={(e) => setReason(e.target.value)} />
      </Modal>
    </div>
  )
}
