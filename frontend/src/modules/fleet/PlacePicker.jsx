// Place picker for trip stops: saved places as quick picks, a search over the whole map
// (OpenStreetMap search through our backend), or a pin dropped on the map. A place found by
// search or pinned on the map is saved to the company's places, because trips and the route
// planner work with saved places.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, CONTROL, Field, Modal } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { query } from '../../lib/useApi.js'
import { MapView } from './MapView.jsx'

const NEAR_METRES = 40
const dot = <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-600 border-r-transparent" aria-label="Searching" />

function metresBetween(a, b) {
  const rad = Math.PI / 180
  const x = (b.lng - a.lng) * rad * Math.cos(((a.lat + b.lat) / 2) * rad)
  const y = (b.lat - a.lat) * rad
  return Math.sqrt(x * x + y * y) * 6371000
}

function PinOnMapModal({ open, onClose, near, onUse }) {
  const [picked, setPicked] = useState(null)
  const [name, setName] = useState('')
  const [address, setAddress] = useState('')
  const [looking, setLooking] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (open) {
      setPicked(null)
      setName('')
      setAddress('')
      setError('')
    }
  }, [open])

  async function pick(point) {
    setPicked(point)
    setLooking(true)
    try {
      const found = await api(`/fleet/geocode/reverse${query(point)}`)
      setName((current) => current || found.name)
      setAddress(found.address)
    } catch {
      setAddress(`${point.lat}, ${point.lng}`)
    } finally {
      setLooking(false)
    }
  }

  function use() {
    if (!picked) return setError('Click the map where the vehicle should stop.')
    if (!name.trim()) return setError('Give this place a name.')
    onUse({ name: name.trim(), address, lat: picked.lat, lng: picked.lng })
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon="pin"
      title="Pick a place on the map"
      description="Click the gate of the venue or the door where the vehicle should stop. It is saved to your places."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={use}>Use this place</Button>
        </>
      }
    >
      <MapView className="h-72" picked={picked} places={near ? [{ ...near, id: 'near', label: 'D' }] : []} onPick={pick} />
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <Field id="pin_name" label="Name" placeholder="Grand Marquee" value={name} onChange={(e) => setName(e.target.value)} />
        <div className="text-sm text-ink-500 sm:self-end">
          {looking ? dot : address || 'No point picked yet'}
        </div>
      </div>
      <div className="mt-3"><Alert>{error}</Alert></div>
    </Modal>
  )
}

export function PlacePicker({ value, places, onChange, onPlaceAdded }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [results, setResults] = useState([])
  const [searching, setSearching] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [pinning, setPinning] = useState(false)
  const box = useRef(null)
  const selected = places.find((p) => p.id === value)
  const depot = places.find((p) => p.kind === 'depot')

  const saved = useMemo(() => {
    const needle = text.trim().toLowerCase()
    return places.filter((p) => !needle || `${p.name} ${p.address || ''}`.toLowerCase().includes(needle))
  }, [places, text])

  // Search the map after the user stops typing for a moment.
  useEffect(() => {
    const q = text.trim()
    if (!open || q.length < 3) {
      setResults([])
      return undefined
    }
    let alive = true
    const timer = setTimeout(async () => {
      setSearching(true)
      try {
        const near = depot ? { near_lat: depot.lat, near_lng: depot.lng } : {}
        const found = await api(`/fleet/geocode${query({ q, ...near })}`)
        if (alive) {
          setResults(found)
          setError('')
        }
      } catch (err) {
        if (alive) setError(errorText(err))
      } finally {
        if (alive) setSearching(false)
      }
    }, 450)
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [text, open, depot])

  // Close the list when clicking elsewhere.
  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  function choose(id) {
    onChange(id)
    setOpen(false)
    setText('')
  }

  // Reuse a saved place at (almost) the same spot; otherwise save the new one.
  async function pickFound(found) {
    const same = places.find((p) => metresBetween(p, found) < NEAR_METRES)
    if (same) return choose(same.id)
    setSaving(true)
    setError('')
    try {
      const body = { name: found.name.slice(0, 120), kind: 'venue', address: (found.address || '').slice(0, 300) || null, lat: found.lat, lng: found.lng }
      const place = await api('/fleet/places', { method: 'POST', body })
      onPlaceAdded?.(place)
      choose(place.id)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  const small = `${CONTROL} !h-9 !text-sm`
  return (
    <div ref={box} className="relative flex-1">
      <button
        type="button"
        aria-label="Place"
        aria-expanded={open}
        className={`${small} flex items-center justify-between gap-2 text-left`}
        onClick={() => setOpen(!open)}
      >
        <span className={`truncate ${selected ? 'text-ink-900' : 'text-ink-400'}`}>
          {selected ? `${selected.name}${selected.kind === 'depot' ? ' (depot)' : ''}` : 'Choose a place…'}
        </span>
        <Icon name="chevronDown" className="h-4 w-4 shrink-0 text-ink-400" />
      </button>

      {open && (
        <div className="absolute left-0 right-0 top-full z-30 mt-1 rounded-xl bg-white p-2 shadow-lift ring-1 ring-ink-200">
          <div className="relative">
            <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input
              autoFocus
              className={`${small} !pl-9`}
              placeholder="Search any address or area, e.g. F-7 Markaz"
              value={text}
              onChange={(e) => setText(e.target.value)}
              aria-label="Search places"
            />
          </div>

          <div className="mt-2 max-h-72 overflow-y-auto text-sm">
            {saved.length > 0 && <p className="px-2 pb-1 pt-1 text-xs font-semibold uppercase tracking-wide text-ink-400">Your places</p>}
            {saved.map((p) => (
              <button key={p.id} type="button" onClick={() => choose(p.id)} className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-ink-50">
                <Icon name="pin" className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
                <span className="min-w-0">
                  <span className="block truncate text-ink-900">{p.name}{p.kind === 'depot' ? ' (depot)' : ''}</span>
                  {p.address && <span className="block truncate text-xs text-ink-500">{p.address}</span>}
                </span>
              </button>
            ))}

            {text.trim().length >= 3 && (
              <p className="flex items-center gap-2 px-2 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-ink-400">
                On the map {searching && dot}
              </p>
            )}
            {results.map((r, i) => (
              <button key={`${r.lat},${r.lng},${i}`} type="button" disabled={saving} onClick={() => pickFound(r)} className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-ink-50 disabled:opacity-50">
                <Icon name="search" className="mt-0.5 h-4 w-4 shrink-0 text-kashi-600" />
                <span className="min-w-0">
                  <span className="block truncate text-ink-900">{r.name}</span>
                  <span className="block truncate text-xs text-ink-500">{r.address}</span>
                </span>
              </button>
            ))}
            {text.trim().length >= 3 && !searching && results.length === 0 && !error && (
              <p className="px-2 py-1.5 text-xs text-ink-500">No match on the map. Try another spelling, or pin it yourself.</p>
            )}
            {error && <p className="px-2 py-1.5 text-xs text-red-600">{error}</p>}

            <button type="button" onClick={() => { setPinning(true); setOpen(false) }} className="mt-1 flex w-full items-center gap-2 rounded-lg border-t border-ink-100 px-2 pb-1.5 pt-2.5 text-left font-medium text-brand-700 hover:bg-ink-50">
              <Icon name="pin" className="h-4 w-4" /> Pick a point on the map…
            </button>
          </div>
        </div>
      )}

      <PinOnMapModal
        open={pinning}
        onClose={() => setPinning(false)}
        near={depot}
        onUse={async (found) => {
          setPinning(false)
          await pickFound(found)
        }}
      />
    </div>
  )
}
