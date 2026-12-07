// Editable list of stops, used by "New trip" and by the route planner.
import { Button, CONTROL } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { useState } from 'react'
import { PlacePicker } from './PlacePicker.jsx'
import { PURPOSES } from './shared.jsx'

export const BLANK_STOP = { place_id: '', booking_id: '', purpose: 'deliver', window_start: '', window_end: '', service_minutes: '20', load_kg: '' }

// Turns editor rows into the API's StopIn shape.
export function stopBody(s) {
  return {
    place_id: s.place_id,
    booking_id: s.booking_id || null,
    purpose: s.purpose,
    window_start: s.window_start || null,
    window_end: s.window_end || null,
    service_minutes: Number(s.service_minutes || 0),
    load_kg: Number(s.load_kg || 0),
  }
}

export function StopsEditor({ stops, setStops, places, bookings = [], ordered = true, showLoad = false, onPlaceAdded, maxLoad = null }) {
  // Places found by search or pinned on the map are saved; keep them here too until the parent reloads.
  const [added, setAdded] = useState([])
  const allPlaces = [...places, ...added.filter((a) => !places.some((p) => p.id === a.id))]
  const addPlace = (place) => {
    setAdded((list) => [...list, place])
    onPlaceAdded?.(place)
  }
  const update = (i, key, value) => setStops(stops.map((s, j) => (j === i ? { ...s, [key]: value } : s)))
  const move = (i, d) => {
    const next = [...stops]
    ;[next[i], next[i + d]] = [next[i + d], next[i]]
    setStops(next)
  }
  const small = `${CONTROL} !h-9 !text-sm`
  return (
    <div className="space-y-2">
      {stops.map((s, i) => (
        <div key={i} className="grid grid-cols-2 gap-2 rounded-xl bg-ink-50 p-3 md:grid-cols-3">
          <div className="col-span-2 flex items-center gap-2 md:col-span-3">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-600 text-xs font-semibold text-white">{i + 1}</span>
            <PlacePicker value={s.place_id} places={allPlaces} onChange={(id) => update(i, 'place_id', id)} onPlaceAdded={addPlace} />
            {ordered && (
              <>
                <Button size="sm" variant="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</Button>
                <Button size="sm" variant="ghost" disabled={i === stops.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</Button>
              </>
            )}
            <Button size="sm" variant="ghost" onClick={() => setStops(stops.filter((_, j) => j !== i))} aria-label="Remove stop">
              <Icon name="trash" className="h-4 w-4" />
            </Button>
          </div>
          <label className="text-xs text-ink-600">
            Purpose
            <select className={small} value={s.purpose} onChange={(e) => update(i, 'purpose', e.target.value)}>
              {PURPOSES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
          </label>
          <label className="text-xs text-ink-600">
            Arrive after
            <input type="time" className={small} value={s.window_start} onChange={(e) => update(i, 'window_start', e.target.value)} />
          </label>
          <label className="text-xs text-ink-600">
            Arrive before
            <input type="time" className={small} value={s.window_end} onChange={(e) => update(i, 'window_end', e.target.value)} />
          </label>
          <label className="text-xs text-ink-600">
            Minutes there
            <input inputMode="numeric" className={small} value={s.service_minutes} onChange={(e) => update(i, 'service_minutes', e.target.value.replace(/\D/g, ''))} />
          </label>
          {showLoad && (
            <label className="text-xs text-ink-600">
              Load kg
              <input
                inputMode="numeric"
                className={`${small} ${maxLoad && Number(s.load_kg || 0) > maxLoad.kg ? '!border-red-400 !ring-red-200' : ''}`}
                value={s.load_kg}
                onChange={(e) => update(i, 'load_kg', e.target.value.replace(/\D/g, ''))}
              />
              {maxLoad && Number(s.load_kg || 0) > maxLoad.kg && (
                <span className="mt-1 block text-red-600">More than the biggest vehicle ({maxLoad.name}, {maxLoad.kg.toLocaleString()} kg) can carry.</span>
              )}
            </label>
          )}
          <label className="text-xs text-ink-600">
            Event
            <select className={small} value={s.booking_id} onChange={(e) => update(i, 'booking_id', e.target.value)}>
              <option value="">None</option>
              {bookings.map((b) => <option key={b.booking_id} value={b.booking_id}>{b.label}</option>)}
            </select>
          </label>
        </div>
      ))}
      <Button size="sm" variant="soft" onClick={() => setStops([...stops, { ...BLANK_STOP }])}>
        <Icon name="plus" className="h-4 w-4" /> Add stop
      </Button>
    </div>
  )
}
