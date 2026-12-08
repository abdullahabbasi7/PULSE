// Trips for a day (FR46.3, FR46.4, FR46.8) and trip replay (FR46.13).
import { useMemo, useState } from 'react'
import { Alert, Button, Card, EmptyState, Field, Modal, SelectField, Skeleton, useToast } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { useApi, query } from '../../lib/useApi.js'
import { addDays, clockTime, formatDate } from '../../lib/format.js'
import { MapView } from './MapView.jsx'
import { StopStatus, TripStatus, windowText } from './shared.jsx'
import { BLANK_STOP, StopsEditor, stopBody, windowProblem } from './StopsEditor.jsx'

function NewTripModal({ open, onClose, day, vehicles, places, drivers, onSaved, onPlaceAdded }) {
  const depot = places.find((p) => p.kind === 'depot')
  const [form, setForm] = useState(null)
  const [stops, setStops] = useState([{ ...BLANK_STOP }])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const bookings = useApi(open ? `/fleet/bookings-for-day${query({ day: form?.trip_date || day })}` : null)
  const current = form || { vehicle_id: vehicles[0]?.id || '', driver_id: vehicles[0]?.default_driver_id || drivers[0]?.id || '', start_place_id: depot?.id || '', trip_date: day, start_time: '12:00', notes: '' }
  const set = (key) => (e) => {
    const next = { ...current, [key]: e.target.value }
    if (key === 'vehicle_id') {
      const v = vehicles.find((x) => x.id === e.target.value)
      if (v?.default_driver_id) next.driver_id = v.default_driver_id
    }
    setForm(next)
  }
  const close = () => {
    setForm(null)
    setStops([{ ...BLANK_STOP }])
    setError('')
    onClose()
  }

  async function save() {
    if (stops.some((s) => !s.place_id)) {
      setError('Choose a place for every stop.')
      return
    }
    const badWindow = stops.findIndex((st) => windowProblem(st))
    if (badWindow >= 0) {
      setError(`Stop ${badWindow + 1}: "Arrive before" must be later than "Arrive after". Fix the time shown in red.`)
      return
    }
    setBusy(true)
    setError('')
    try {
      const trip = await api('/fleet/trips', { method: 'POST', body: { ...current, notes: current.notes || null, stops: stops.map(stopBody) } })
      onSaved(trip)
      close()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open={open}
      onClose={close}
      size="lg"
      icon="truck"
      title="New trip"
      description="PULSE works out when the vehicle should reach each stop and warns you if a time window cannot be met."
      footer={
        <>
          <Button variant="ghost" onClick={close}>Cancel</Button>
          <Button onClick={save} loading={busy}>Save trip</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <SelectField id="t_vehicle" label="Vehicle" options={vehicles.map((v) => ({ value: v.id, label: `${v.name} (${v.plate_number})` }))} value={current.vehicle_id} onChange={set('vehicle_id')} />
        <SelectField id="t_driver" label="Driver" options={[{ value: '', label: 'Choose…' }, ...drivers.map((d) => ({ value: d.id, label: d.full_name }))]} value={current.driver_id} onChange={set('driver_id')} />
        <SelectField id="t_start" label="Leaves from" options={places.map((p) => ({ value: p.id, label: p.name }))} value={current.start_place_id} onChange={set('start_place_id')} />
        <Field id="t_date" type="date" label="Date" value={current.trip_date} onChange={set('trip_date')} />
        <Field id="t_time" type="time" label="Leaves at" value={current.start_time} onChange={set('start_time')} />
        <Field id="t_notes" label="Notes" value={current.notes} onChange={set('notes')} />
      </div>
      <h3 className="mb-2 mt-5 text-sm font-semibold text-ink-800">Stops, in order</h3>
      <StopsEditor stops={stops} setStops={setStops} places={places} bookings={bookings.data || []} onPlaceAdded={onPlaceAdded} />
      <div className="mt-4">
        <Alert key={error}>{error}</Alert>
      </div>
    </Modal>
  )
}

function ReplayModal({ tripId, tz, onClose }) {
  const replay = useApi(tripId ? `/fleet/trips/${tripId}/replay` : null)
  const r = replay.data
  const places = useMemo(
    () => (r ? [{ ...r.trip.start_place, label: 'D' }, ...r.trip.stops.map((s) => ({ id: s.id, name: s.place_name, kind: 'venue', lat: s.lat, lng: s.lng, label: String(s.seq) }))] : []),
    [r],
  )
  const paths = useMemo(() => (r ? [{ points: r.path.map((p) => [p.lat, p.lng]), colour: '#0f9488' }] : []), [r])
  return (
    <Modal open={Boolean(tripId)} onClose={onClose} size="lg" icon="history" title="Trip replay" description="The path the vehicle drove, and when it reached each stop compared with the plan.">
      {!r ? (
        <Skeleton className="h-72 w-full" />
      ) : (
        <>
          <MapView className="h-80" places={places} paths={paths} />
          <p className="mt-3 text-sm text-ink-700">
            {r.path.length} positions · {r.driven_km} km driven{r.trip.planned_km ? ` (planned ${r.trip.planned_km} km in a straight line)` : ''}
          </p>
          <table className="mt-3 w-full text-sm">
            <thead className="text-left text-xs text-ink-500">
              <tr><th className="py-1">Stop</th><th>Planned</th><th>Arrived</th><th>Status</th></tr>
            </thead>
            <tbody>
              {r.trip.stops.map((s) => (
                <tr key={s.id} className="border-t border-ink-100">
                  <td className="py-1.5">{s.seq}. {s.place_name}</td>
                  <td>{s.planned_arrival ? clockTime(s.planned_arrival, tz) : '—'}</td>
                  <td>{s.arrived_at ? clockTime(s.arrived_at, tz) : '—'}</td>
                  <td><StopStatus stop={s} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Modal>
  )
}

function TripCard({ trip, tz, onReplay, onChanged }) {
  const toast = useToast()
  const [cancelling, setCancelling] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')

  async function cancel() {
    try {
      await api(`/fleet/trips/${trip.id}/cancel`, { method: 'POST', body: { reason } })
      setCancelling(false)
      toast('Trip cancelled')
      onChanged()
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <div className="rounded-panel bg-white p-5 shadow-glaze ring-1 ring-ink-200/70">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-ink-900">
            {trip.vehicle_name} <span className="font-normal text-ink-500">{trip.plate_number}</span>
          </p>
          <p className="text-sm text-ink-600">
            {trip.driver_name} · leaves {trip.start_place.name} at {clockTime(trip.planned_start, tz)}
            {trip.planned_minutes ? ` · about ${Math.round(trip.planned_minutes / 6) / 10} h` : ''}
            {trip.from_plan ? ' · from route plan' : ''}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <TripStatus status={trip.status} />
          <Button size="sm" variant="ghost" onClick={() => onReplay(trip.id)}><Icon name="history" className="h-4 w-4" /> Replay</Button>
          {['planned', 'in_progress'].includes(trip.status) && (
            <Button size="sm" variant="danger" onClick={() => setCancelling(true)}>Cancel</Button>
          )}
        </div>
      </div>
      {trip.warnings.map((w) => (
        <div key={w} className="mt-3"><Alert tone="warning">{w}</Alert></div>
      ))}
      <ol className="mt-3 space-y-1.5">
        {trip.stops.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-ink-100 text-xs font-semibold">{s.seq}</span>
            <span className="font-medium text-ink-900">{s.place_name}</span>
            {s.booking_label && <span className="text-ink-500">{s.booking_label}</span>}
            <span className="text-ink-500">window {windowText(s, tz)}</span>
            <span className="text-ink-700">{trip.status === 'in_progress' ? 'ETA' : 'plan'} {s.eta ? clockTime(s.eta, tz) : '—'}</span>
            <StopStatus stop={s} />
          </li>
        ))}
      </ol>
      {trip.cancel_reason && <p className="mt-2 text-sm text-red-700">Cancelled: {trip.cancel_reason}</p>}
      <Modal
        open={cancelling}
        onClose={() => setCancelling(false)}
        size="sm"
        tone="danger"
        icon="alert"
        title="Cancel this trip?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setCancelling(false)}>Keep it</Button>
            <Button variant="danger" onClick={cancel} disabled={reason.trim().length < 3}>Cancel trip</Button>
          </>
        }
      >
        <Field id={`reason-${trip.id}`} label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        <div className="mt-3"><Alert key={error}>{error}</Alert></div>
      </Modal>
    </div>
  )
}

export function TripsTab({ tz, today, vehicles, places, drivers }) {
  const toast = useToast()
  const [day, setDay] = useState(today)
  const [creating, setCreating] = useState(false)
  const [replay, setReplay] = useState(null)
  const trips = useApi(`/fleet/trips${query({ day })}`, { refreshMs: 30000 })
  const ready = vehicles.data?.length && places.data?.length

  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" onClick={() => setDay(addDays(day, -1))} aria-label="Previous day">‹</Button>
        <input type="date" className="h-8 rounded-lg border border-ink-200 px-2 text-sm" value={day} onChange={(e) => setDay(e.target.value)} />
        <Button variant="secondary" size="sm" onClick={() => setDay(addDays(day, 1))} aria-label="Next day">›</Button>
        <span className="text-sm text-ink-600">{formatDate(day)}</span>
        <div className="flex-1" />
        <Button size="sm" onClick={() => setCreating(true)} disabled={!ready}><Icon name="plus" className="h-4 w-4" /> New trip</Button>
      </div>
      {!ready && vehicles.data && places.data && (
        <div className="mb-4"><Alert tone="brand">Add at least one vehicle and one place (your depot) under the Fleet tab first.</Alert></div>
      )}
      {trips.error && <Alert>{trips.error}</Alert>}
      {!trips.data ? (
        <Skeleton className="h-32 w-full" />
      ) : trips.data.length === 0 ? (
        <Card><EmptyState title="No trips on this day" icon="truck">Create a trip by hand, or let the route planner propose the day's routes.</EmptyState></Card>
      ) : (
        <div className="space-y-4">
          {trips.data.map((t) => <TripCard key={t.id} trip={t} tz={tz} onReplay={setReplay} onChanged={trips.reload} />)}
        </div>
      )}
      <NewTripModal
        open={creating}
        onClose={() => setCreating(false)}
        day={day}
        vehicles={vehicles.data || []}
        places={places.data || []}
        drivers={drivers.data || []}
        onPlaceAdded={(p) => places.setData([...(places.data || []), p])}
        onSaved={(trip) => {
          toast(trip.warnings.length ? 'Trip saved, with a timing warning' : 'Trip saved')
          if (trip.trip_date !== day) setDay(trip.trip_date)
          else trips.reload()
        }}
      />
      <ReplayModal tripId={replay} tz={tz} onClose={() => setReplay(null)} />
    </>
  )
}
