// Live map (FR46.12) with arrival estimates (FR46.14) and alerts (FR46.15).
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Badge, Card, EmptyState, Skeleton } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { useApi } from '../../lib/useApi.js'
import { clockTime } from '../../lib/format.js'
import { MapView, routeColour } from './MapView.jsx'
import { ago, fleetSocket, windowText } from './shared.jsx'

const STALE_SECONDS = 300

export function AlertsStrip({ alerts }) {
  if (!alerts?.length) return null
  return (
    <div className="mb-6 rounded-panel bg-saffron-50 px-5 py-4 ring-1 ring-inset ring-saffron-200">
      <p className="flex items-center gap-2 text-sm font-semibold text-saffron-900">
        <Icon name="alert" className="h-4 w-4" />
        {alerts.length === 1 ? '1 vehicle needs attention' : `${alerts.length} alerts`}
      </p>
      <ul className="mt-1.5 space-y-0.5 text-sm text-saffron-900">
        {alerts.slice(0, 6).map((a, i) => (
          <li key={`${a.trip_id}-${a.kind}-${i}`}>{a.message}</li>
        ))}
      </ul>
    </div>
  )
}

export function LiveTab({ tz }) {
  // The socket pushes positions as they arrive; polling every 15 s is the fallback (and refreshes alerts).
  const live = useApi('/fleet/live', { refreshMs: 15000 })
  const [connected, setConnected] = useState(false)
  const [tick, setTick] = useState(0)
  const reloadRef = useRef(live.reload)
  reloadRef.current = live.reload

  useEffect(() => {
    let ws
    let stopped = false
    let retry
    const open = () => {
      ws = fleetSocket('live')
      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        if (!stopped) retry = setTimeout(open, 5000)
      }
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data)
        if (msg.type === 'position') {
          live.setData((data) => {
            if (!data) return data
            const vehicles = data.vehicles.map((v) =>
              v.vehicle_id === msg.vehicle_id
                ? { ...v, position: msg.position, seconds_since_fix: 0, next_stop: msg.next_stop ?? v.next_stop }
                : v,
            )
            const others = data.alerts.filter((a) => a.trip_id !== msg.trip_id || a.kind === 'late_departure')
            return { ...data, vehicles, alerts: msg.trip_id ? [...others, ...msg.alerts] : data.alerts }
          })
        } else if (msg.type === 'trip') {
          reloadRef.current()
        }
      }
    }
    open()
    const ping = setInterval(() => ws?.readyState === 1 && ws.send('ping'), 25000)
    const clock = setInterval(() => setTick((t) => t + 1), 10000)
    return () => {
      stopped = true
      clearTimeout(retry)
      clearInterval(ping)
      clearInterval(clock)
      ws?.close()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const data = live.data
  const vehicles = useMemo(
    () =>
      (data?.vehicles || [])
        .filter((v) => v.position)
        .map((v, i) => {
          const age = Math.round((Date.now() - new Date(v.position.recorded_at)) / 1000)
          return {
            id: v.vehicle_id,
            name: v.name,
            lat: v.position.lat,
            lng: v.position.lng,
            stale: age > STALE_SECONDS,
            colour: routeColour(i),
            popup: `<b>${v.name}</b> (${v.plate_number})<br/>${v.driver_name || 'No trip'}${v.next_stop ? `<br/>Next: ${v.next_stop.place_name}` : ''}`,
          }
        }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, tick],
  )
  const places = useMemo(() => (data?.places || []).map((p) => ({ ...p, label: p.kind === 'depot' ? 'D' : '•' })), [data])

  if (live.error && !data) return <Alert>{live.error}</Alert>
  if (!data) return <Skeleton className="h-[420px] w-full" />

  return (
    <>
      <AlertsStrip alerts={data.alerts} />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <Card
          title="Live map"
          description={connected ? 'Updates the moment a vehicle reports its position.' : 'Live connection lost; refreshing every 15 seconds.'}
          actions={<Badge tone={connected ? 'success' : 'warning'} dot>{connected ? 'Live' : 'Polling'}</Badge>}
          reveal={false}
        >
          <MapView places={places} vehicles={vehicles} className="h-[480px]" />
        </Card>
        <div className="space-y-3">
          {data.vehicles.length === 0 && (
            <EmptyState title="No vehicles yet" icon="truck">Add your vans under the Fleet tab.</EmptyState>
          )}
          {data.vehicles.map((v) => {
            const age = v.position ? Math.round((Date.now() - new Date(v.position.recorded_at)) / 1000) : null
            return (
              <div key={v.vehicle_id} className="rounded-panel bg-white p-4 shadow-glaze ring-1 ring-ink-200/70">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-ink-900">{v.name}</p>
                    <p className="text-xs text-ink-500">{v.plate_number}{v.driver_name ? ` · ${v.driver_name}` : ''}</p>
                  </div>
                  {v.trip_status === 'in_progress' ? (
                    <Badge tone="success" dot>On a trip</Badge>
                  ) : v.trip_status === 'planned' ? (
                    <Badge tone="brand">Trip planned</Badge>
                  ) : (
                    <Badge>Idle</Badge>
                  )}
                </div>
                <p className={`mt-2 text-xs ${age != null && age > STALE_SECONDS ? 'text-red-700' : 'text-ink-600'}`}>
                  {v.position ? `Last fix ${ago(age)}` : 'No position yet'}
                  {v.position?.speed_kmh != null ? ` · ${Math.round(v.position.speed_kmh)} km/h` : ''}
                  {v.position ? ` · ${v.position.source === 'tracker' ? 'GPS tracker' : 'driver phone'}` : ''}
                </p>
                {v.next_stop && (
                  <div className={`mt-3 rounded-xl px-3 py-2 text-sm ${v.next_stop.late ? 'bg-red-50 text-red-900' : 'bg-ink-50 text-ink-800'}`}>
                    <p className="font-medium">
                      Next: {v.next_stop.place_name} ({v.stops_done + 1} of {v.stops_total})
                    </p>
                    <p className="text-xs">
                      {v.trip_status === 'in_progress' ? 'ETA' : 'Planned'} {v.next_stop.eta ? clockTime(v.next_stop.eta, tz) : '—'} · window{' '}
                      {windowText(v.next_stop, tz)}
                    </p>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </>
  )
}
