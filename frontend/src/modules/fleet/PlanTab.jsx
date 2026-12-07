// Route planner (FR46.16): OR-Tools proposes the day's routes; a manager approves them.
import { useMemo, useState } from 'react'
import { Alert, Badge, Button, Card, Field, SelectField, useToast } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { useApi, query } from '../../lib/useApi.js'
import { addDays, clockTime } from '../../lib/format.js'
import { MapView, routeColour } from './MapView.jsx'
import { BLANK_STOP, StopsEditor, stopBody, timeLabel, windowProblem } from './StopsEditor.jsx'

function minus(hhmm, minutes) {
  const [h, m] = hhmm.split(':').map(Number)
  const t = Math.max(0, h * 60 + m - minutes)
  return `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`
}

export function PlanTab({ tz, today, vehicles, places, drivers, onApproved }) {
  const toast = useToast()
  const depots = (places.data || []).filter((p) => p.kind === 'depot')
  const [form, setForm] = useState({ trip_date: addDays(today, 1), start_time: '12:00', depot_place_id: '', return_to_depot: true })
  const [chosen, setChosen] = useState(null)
  const [stops, setStops] = useState([{ ...BLANK_STOP }])
  const [plan, setPlan] = useState(null)
  const [routeDrivers, setRouteDrivers] = useState({})
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const bookings = useApi(`/fleet/bookings-for-day${query({ day: form.trip_date })}`)

  const depotId = form.depot_place_id || depots[0]?.id || ''
  const vehicleIds = chosen ?? (vehicles.data || []).map((v) => v.id)
  const placeById = useMemo(() => Object.fromEntries((places.data || []).map((p) => [p.id, p])), [places.data])
  // Warn when a stop's window closes before the vehicles even leave, and suggest leaving an
  // hour before the earliest window (time to load and drive).
  const timed = stops.map((stop, index) => ({ stop, index })).filter(({ stop }) => stop.window_end)
  const tooLate = timed.find(({ stop }) => stop.window_end <= form.start_time)
  const earliest = timed.map(({ stop }) => stop.window_start || stop.window_end).sort()[0]
  const suggestedStart = earliest ? minus(earliest, 60) : form.start_time
  const plannedCount = plan ? plan.routes.filter((r) => r.stops.length).length : 0
  // The biggest load one vehicle can carry (only when every chosen vehicle has a capacity set).
  const chosenVehicles = (vehicles.data || []).filter((v) => vehicleIds.includes(v.id))
  const biggest = chosenVehicles.length && chosenVehicles.every((v) => v.capacity_kg) ? chosenVehicles.reduce((a, v) => (v.capacity_kg > a.capacity_kg ? v : a)) : null
  const set = (key) => (e) => {
    setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
    setPlan(null)
  }

  function addEvents() {
    const rows = (bookings.data || []).map((b) => ({
      ...BLANK_STOP,
      place_id: b.suggested_place_id || '',
      booking_id: b.booking_id,
      purpose: 'setup',
      // Arrive in the three hours before the event starts, to unload and set up.
      window_start: b.start_time ? minus(b.start_time.slice(0, 5), 180) : '',
      window_end: b.start_time ? minus(b.start_time.slice(0, 5), 45) : '',
      service_minutes: '30',
      load_kg: String(Math.round(b.guest_count * 1.2)),
    }))
    setStops([...stops.filter((s) => s.place_id), ...rows])
    setPlan(null)
    const missing = rows.filter((r) => !r.place_id).length
    toast(missing ? `${rows.length} events added; choose the place for ${missing}` : `${rows.length} events added`)
  }

  async function propose() {
    if (stops.some((s) => !s.place_id)) return setError('Choose a place for every stop.')
    if (!vehicleIds.length) return setError('Choose at least one vehicle.')
    const badWindow = stops.findIndex((st) => windowProblem(st))
    if (badWindow >= 0) return setError(`Stop ${badWindow + 1}: "Arrive before" must be later than "Arrive after". Fix the time shown in red.`)
    const heavy = biggest && stops.findIndex((st) => Number(st.load_kg || 0) > biggest.capacity_kg)
    if (biggest && heavy >= 0) {
      return setError(`Stop ${heavy + 1} carries ${Number(stops[heavy].load_kg).toLocaleString()} kg, more than the biggest vehicle chosen (${biggest.name}, ${biggest.capacity_kg.toLocaleString()} kg). Split it into smaller stops or choose a bigger vehicle.`)
    }
    setBusy('plan')
    setError('')
    try {
      const result = await api('/fleet/plan', {
        method: 'POST',
        body: { ...form, depot_place_id: depotId, vehicle_ids: vehicleIds, stops: stops.map(stopBody) },
      })
      setPlan(result)
      setRouteDrivers(Object.fromEntries(result.routes.map((r) => [r.vehicle_id, r.driver_id || ''])))
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy('')
    }
  }

  async function approve() {
    const routes = plan.routes.filter((r) => r.stops.length)
    if (routes.some((r) => !routeDrivers[r.vehicle_id])) return setError('Choose a driver for every route.')
    setBusy('approve')
    setError('')
    try {
      const trips = await api('/fleet/plan/approve', {
        method: 'POST',
        body: routes.map((r) => ({
          vehicle_id: r.vehicle_id,
          driver_id: routeDrivers[r.vehicle_id],
          start_place_id: depotId,
          trip_date: form.trip_date,
          start_time: form.start_time,
          stops: r.stops.map((s) => stopBody(stops[s.index])),
        })),
      })
      toast(`${trips.length} trip${trips.length === 1 ? '' : 's'} created`)
      setPlan(null)
      onApproved(form.trip_date)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy('')
    }
  }

  const mapPlaces = useMemo(() => {
    const depot = placeById[depotId]
    const pts = depot ? [{ ...depot, label: 'D' }] : []
    stops.forEach((s, i) => s.place_id && placeById[s.place_id] && pts.push({ ...placeById[s.place_id], id: `${s.place_id}-${i}`, label: String(i + 1) }))
    return pts
  }, [stops, placeById, depotId])
  const mapPaths = useMemo(() => {
    const depot = placeById[depotId]
    if (!plan || !depot) return []
    return plan.routes
      .filter((r) => r.stops.length)
      .map((r, i) => {
        const pts = [[depot.lat, depot.lng], ...r.stops.map((s) => [placeById[stops[s.index].place_id].lat, placeById[stops[s.index].place_id].lng])]
        if (form.return_to_depot) pts.push([depot.lat, depot.lng])
        return { points: pts, colour: routeColour(i) }
      })
  }, [plan, placeById, depotId, stops, form.return_to_depot])

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
      <Card title="The day's deliveries" description="Add the stops and the vehicles you have. The planner decides which vehicle goes where, and in what order.">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field id="pl_date" type="date" label="Date" value={form.trip_date} onChange={set('trip_date')} />
          <Field id="pl_time" type="time" label="Vehicles leave at" value={form.start_time} onChange={set('start_time')} />
          <SelectField id="pl_depot" label="From depot" options={depots.length ? depots.map((p) => ({ value: p.id, label: p.name })) : [{ value: '', label: 'Add a depot first' }]} value={depotId} onChange={set('depot_place_id')} />
        </div>
        {tooLate && (
          <p className="mt-2 text-sm text-saffron-800">
            Stop {tooLate.index + 1} must be reached by {timeLabel(tooLate.stop.window_end).replace(/ \(.*\)$/, '')}, but the vehicles leave at{' '}
            {timeLabel(form.start_time).replace(/ \(.*\)$/, '')}.{' '}
            <button type="button" className="font-semibold underline" onClick={() => { setForm({ ...form, start_time: suggestedStart }); setPlan(null) }}>
              Leave at {timeLabel(suggestedStart).replace(/ \(.*\)$/, '')}
            </button>
          </p>
        )}
        <fieldset className="mt-4">
          <legend className="mb-1.5 text-sm font-medium text-ink-700">Vehicles</legend>
          <div className="flex flex-wrap gap-2">
            {(vehicles.data || []).map((v) => (
              <label key={v.id} className="flex items-center gap-2 rounded-lg bg-ink-50 px-3 py-1.5 text-sm">
                <input
                  type="checkbox"
                  checked={vehicleIds.includes(v.id)}
                  onChange={(e) => {
                    setChosen(e.target.checked ? [...vehicleIds, v.id] : vehicleIds.filter((id) => id !== v.id))
                    setPlan(null)
                  }}
                />
                {v.name}{v.capacity_kg ? ` (${v.capacity_kg} kg)` : ''}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="mt-3 flex items-center gap-2 text-sm text-ink-700">
          <input type="checkbox" checked={form.return_to_depot} onChange={set('return_to_depot')} /> Vehicles come back to the depot
        </label>
        <div className="mb-2 mt-5 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-ink-800">Stops (any order)</h3>
          <Button size="sm" variant="soft" onClick={addEvents} disabled={!bookings.data?.length}>
            <Icon name="calendar" className="h-4 w-4" /> Add this day's events ({bookings.data?.length ?? 0})
          </Button>
        </div>
        <StopsEditor stops={stops} setStops={(s) => { setStops(s); setPlan(null) }} places={places.data || []} bookings={bookings.data || []} ordered={false} showLoad maxLoad={biggest ? { kg: biggest.capacity_kg, name: biggest.name } : null} onPlaceAdded={(p) => places.setData([...(places.data || []), p])} />
        <div className="mt-4"><Alert key={error}>{error}</Alert></div>
        <div className="mt-4 flex justify-end">
          <Button onClick={propose} loading={busy === 'plan'} disabled={!depotId}><Icon name="sparkle" className="h-4 w-4" /> Plan routes</Button>
        </div>
      </Card>

      <div className="space-y-4">
        <Card title={plan ? 'Proposed routes' : 'Map'} reveal={false}>
          <MapView className="h-80" places={mapPlaces} paths={mapPaths} />
        </Card>
        {plan && (
          <Card
            title="Planner vs first come, first served"
            description="Nothing is saved until you approve. You can change drivers before approving."
            actions={
              // Less driving only counts if the planner fitted at least as many stops as first come.
              plan.optimised.stops_unassigned > plan.baseline.stops_unassigned ? (
                <Badge tone="warning">Not comparable: {plan.optimised.stops_unassigned} stop{plan.optimised.stops_unassigned === 1 ? '' : 's'} not fitted</Badge>
              ) : (
                <Badge tone={plan.saving_pct > 0 ? 'success' : 'neutral'}>{plan.saving_pct > 0 ? `${plan.saving_pct}% less driving` : 'Same driving'}</Badge>
              )
            }
          >
            <table className="mb-4 w-full text-sm">
              <thead className="text-left text-xs text-ink-500">
                <tr><th className="py-1" /><th>Driving</th><th>On time</th><th>Late</th><th>Not fitted</th></tr>
              </thead>
              <tbody>
                {[['AI planner', plan.optimised], ['First come', plan.baseline]].map(([label, s]) => (
                  <tr key={label} className="border-t border-ink-100">
                    <td className="py-1.5 font-medium">{label}</td>
                    <td>{s.drive_minutes} min</td>
                    <td>{s.stops_on_time}</td>
                    <td className={s.stops_late ? 'text-red-700' : ''}>{s.stops_late}</td>
                    <td className={s.stops_unassigned ? 'text-red-700' : ''}>{s.stops_unassigned}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {plan.unassigned.length > 0 && (
              <div className="mb-3">
                <Alert tone="warning">
                  {plan.unassigned.length === 1 ? 'One stop could not be planned:' : `${plan.unassigned.length} stops could not be planned:`}
                  <ul className="mt-1 list-disc space-y-0.5 pl-5">
                    {plan.unassigned.map((i) => (
                      <li key={i}>
                        <strong>{i + 1}. {placeById[stops[i].place_id]?.name}</strong>: {plan.unassigned_reasons?.[i] || 'it does not fit with these vehicles and windows.'}
                      </li>
                    ))}
                  </ul>
                </Alert>
              </div>
            )}
            <div className="space-y-3">
              {plan.routes.map((r, i) => (
                <div key={r.vehicle_id} className="rounded-xl bg-ink-50 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="h-3 w-3 rounded-full" style={{ background: routeColour(i) }} />
                    <span className="font-medium">{r.vehicle_name}</span>
                    <span className="text-xs text-ink-500">
                      {r.stops.length ? `${r.drive_minutes} min driving · ${r.km} km · ${r.load_kg} kg${r.back_at ? ` · back ${clockTime(r.back_at, tz)}` : ''}` : 'Not needed'}
                    </span>
                    {r.stops.length > 0 && (
                      <select
                        aria-label="Driver"
                        className="ml-auto h-8 rounded-lg border border-ink-200 px-2 text-sm"
                        value={routeDrivers[r.vehicle_id] || ''}
                        onChange={(e) => setRouteDrivers({ ...routeDrivers, [r.vehicle_id]: e.target.value })}
                      >
                        <option value="">Driver…</option>
                        {(drivers.data || []).map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
                      </select>
                    )}
                  </div>
                  <ol className="mt-2 space-y-0.5 text-sm">
                    {r.stops.map((s) => (
                      <li key={s.index}>
                        {clockTime(s.arrival, tz)} · {s.index + 1}. {s.place_name}
                        {s.wait_minutes > 0 ? <span className="text-ink-500"> (waits {s.wait_minutes} min)</span> : null}
                      </li>
                    ))}
                  </ol>
                </div>
              ))}
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setPlan(null)}>Discard</Button>
              <Button onClick={approve} loading={busy === 'approve'} disabled={!plannedCount} title={plannedCount ? undefined : 'No stop could be planned, so there is nothing to approve yet.'}>
                <Icon name="check" className="h-4 w-4" /> Approve and create trips
              </Button>
            </div>
          </Card>
        )}
      </div>
    </div>
  )
}
