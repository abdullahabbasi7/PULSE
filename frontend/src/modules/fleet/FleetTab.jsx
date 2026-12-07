// Vehicles (FR46.1, FR46.10) and places (FR46.2).
import { useState } from 'react'
import { Alert, Badge, Button, Card, EmptyState, Field, Modal, SelectField, Skeleton, useFormGuard, useToast } from '../../components/ui/index.js'
import { Icon } from '../../layout/icons.jsx'
import { api, errorText } from '../../lib/api.js'
import { MapView } from './MapView.jsx'
import { PLACE_KINDS, VEHICLE_KINDS } from './shared.jsx'

function VehicleModal({ vehicle, drivers, open, onClose, onSaved }) {
  const guard = useFormGuard()
  const blank = { name: '', plate_number: '', kind: 'van', capacity_kg: '', default_driver_id: '', notes: '' }
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current =
    form ||
    (vehicle
      ? { ...blank, ...vehicle, capacity_kg: vehicle.capacity_kg ? String(vehicle.capacity_kg) : '', default_driver_id: vehicle.default_driver_id || '', notes: vehicle.notes || '' }
      : blank)
  const set = (key) => (e) => setForm({ ...current, [key]: e.target.value })
  const close = () => {
    setForm(null)
    setError('')
    onClose()
  }

  async function save() {
    if (!guard()) return
    setBusy(true)
    setError('')
    const body = {
      name: current.name.trim(),
      plate_number: current.plate_number.trim(),
      kind: current.kind,
      capacity_kg: current.capacity_kg ? Number(current.capacity_kg) : null,
      default_driver_id: current.default_driver_id || null,
      notes: current.notes.trim() || null,
    }
    try {
      const saved = vehicle
        ? await api(`/fleet/vehicles/${vehicle.id}`, { method: 'PATCH', body })
        : await api('/fleet/vehicles', { method: 'POST', body })
      onSaved(saved)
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
      icon="truck"
      title={vehicle ? 'Edit vehicle' : 'Add vehicle'}
      footer={
        <>
          <Button variant="ghost" onClick={close}>Cancel</Button>
          <Button onClick={save} loading={busy}>{vehicle ? 'Save' : 'Add vehicle'}</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="v_name" required label="Name" placeholder="Van 1" value={current.name} onChange={set('name')} />
        <Field id="v_plate" required label="Plate number" placeholder="LEA-1234" value={current.plate_number} onChange={set('plate_number')} />
        <SelectField id="v_kind" label="Type" options={VEHICLE_KINDS} value={current.kind} onChange={set('kind')} />
        <Field id="v_cap" kind="countZero" label="Load capacity (kg)" inputMode="numeric" value={current.capacity_kg} onChange={set('capacity_kg')} />
        <SelectField
          id="v_driver"
          label="Usual driver"
          className="sm:col-span-2"
          options={[{ value: '', label: 'None' }, ...drivers.map((d) => ({ value: d.id, label: d.full_name }))]}
          value={current.default_driver_id}
          onChange={set('default_driver_id')}
          hint={drivers.length ? undefined : 'Add team members with the Driver role under Team Accounts.'}
        />
        <Field id="v_notes" label="Notes" className="sm:col-span-2" value={current.notes} onChange={set('notes')} />
      </div>
      <div className="mt-4">
        <Alert key={error}>{error}</Alert>
      </div>
    </Modal>
  )
}

function TrackerModal({ vehicle, onClose }) {
  const toast = useToast()
  const [key, setKey] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const server = `${window.location.origin}/api/v1/fleet/tracker`

  async function generate() {
    setBusy(true)
    setError('')
    try {
      setKey(await api(`/fleet/vehicles/${vehicle.id}/tracker-key`, { method: 'POST' }))
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open={Boolean(vehicle)}
      onClose={() => {
        setKey(null)
        onClose(Boolean(key))
      }}
      icon="pin"
      title={`GPS tracker for ${vehicle?.name ?? ''}`}
      description="Use a GPS tracker or the free Traccar Client phone app kept in the vehicle. It reports the vehicle's position even when no driver is sharing."
      footer={<Button onClick={generate} loading={busy}>{vehicle?.has_tracker || key ? 'Make a new key' : 'Make a tracker key'}</Button>}
    >
      <ol className="list-decimal space-y-2 pl-5 text-sm text-ink-700">
        <li>Set the device's protocol to <b>OsmAnd</b> and its server address to <code className="break-all rounded bg-ink-50 px-1">{server}</code></li>
        <li>Set its device identifier to the tracker key below.</li>
        <li>Making a new key stops the old one from working.</li>
      </ol>
      {key && (
        <div className="mt-4 flex items-center gap-2 rounded-xl bg-kashi-50 px-3 py-2">
          <code className="flex-1 break-all text-sm">{key.tracker_key}</code>
          <Button size="sm" variant="secondary" onClick={() => navigator.clipboard?.writeText(key.tracker_key).then(() => toast('Key copied'))}>
            <Icon name="copy" className="h-4 w-4" /> Copy
          </Button>
        </div>
      )}
      {vehicle?.has_tracker && !key && <p className="mt-4 text-sm text-ink-600">This vehicle already has a key. It is shown only once, when made.</p>}
      <div className="mt-4">
        <Alert key={error}>{error}</Alert>
      </div>
    </Modal>
  )
}

function PlaceModal({ place, open, onClose, onSaved }) {
  const guard = useFormGuard()
  const blank = { name: '', kind: 'venue', address: '', lat: '', lng: '' }
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current = form || (place ? { ...place, address: place.address || '', lat: String(place.lat), lng: String(place.lng) } : blank)
  const set = (key) => (e) => setForm({ ...current, [key]: e.target.value })
  const close = () => {
    setForm(null)
    setError('')
    onClose()
  }
  const picked = current.lat !== '' && current.lng !== '' && !Number.isNaN(Number(current.lat)) ? { lat: Number(current.lat), lng: Number(current.lng) } : null

  async function save() {
    if (!guard()) return
    if (!picked) {
      setError('Click the map to place the pin, or type the latitude and longitude.')
      return
    }
    setBusy(true)
    setError('')
    const body = { name: current.name.trim(), kind: current.kind, address: current.address.trim() || null, lat: picked.lat, lng: picked.lng }
    try {
      const saved = place ? await api(`/fleet/places/${place.id}`, { method: 'PATCH', body }) : await api('/fleet/places', { method: 'POST', body })
      onSaved(saved)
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
      icon="pin"
      title={place ? 'Edit place' : 'Add place'}
      description="Click the map where the vehicle should stop: the gate of the venue or the loading door of the kitchen."
      footer={
        <>
          <Button variant="ghost" onClick={close}>Cancel</Button>
          <Button onClick={save} loading={busy}>{place ? 'Save' : 'Add place'}</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="p_name" required label="Name" placeholder="Grand Marquee" value={current.name} onChange={set('name')} />
        <SelectField id="p_kind" label="Type" options={PLACE_KINDS} value={current.kind} onChange={set('kind')} />
        <Field id="p_addr" label="Address" className="sm:col-span-2" value={current.address} onChange={set('address')} />
        <Field id="p_lat" label="Latitude" inputMode="decimal" value={current.lat} onChange={set('lat')} />
        <Field id="p_lng" label="Longitude" inputMode="decimal" value={current.lng} onChange={set('lng')} />
      </div>
      <div className="mt-4">
        <MapView
          className="h-72"
          picked={picked}
          onPick={({ lat, lng }) => setForm({ ...current, lat: String(lat), lng: String(lng) })}
        />
      </div>
      <div className="mt-4">
        <Alert key={error}>{error}</Alert>
      </div>
    </Modal>
  )
}

export function FleetTab({ vehicles, places, drivers }) {
  const toast = useToast()
  const [editVehicle, setEditVehicle] = useState(undefined)
  const [editPlace, setEditPlace] = useState(undefined)
  const [tracker, setTracker] = useState(null)

  async function toggleActive(v) {
    try {
      await api(`/fleet/vehicles/${v.id}`, { method: 'PATCH', body: { is_active: !v.is_active } })
      vehicles.reload()
      toast(v.is_active ? `${v.name} deactivated` : `${v.name} active again`)
    } catch (err) {
      toast(errorText(err), 'danger')
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card title="Vehicles" actions={<Button size="sm" onClick={() => setEditVehicle(null)}><Icon name="plus" className="h-4 w-4" /> Add vehicle</Button>}>
        {!vehicles.data ? (
          <Skeleton className="h-24 w-full" />
        ) : vehicles.data.length === 0 ? (
          <EmptyState title="No vehicles yet" icon="truck">Add each van or truck once, with its plate number and usual driver.</EmptyState>
        ) : (
          <ul className="divide-y divide-ink-100">
            {vehicles.data.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-ink-900">
                    {v.name} <span className="text-sm font-normal text-ink-500">{v.plate_number}</span>
                  </p>
                  <p className="text-xs text-ink-500">
                    {VEHICLE_KINDS.find((k) => k.value === v.kind)?.label}
                    {v.capacity_kg ? ` · ${v.capacity_kg} kg` : ''}
                    {v.default_driver_name ? ` · ${v.default_driver_name}` : ''}
                  </p>
                </div>
                {!v.is_active && <Badge tone="danger">Inactive</Badge>}
                {v.has_tracker && <Badge tone="success">Tracker</Badge>}
                <Button size="sm" variant="ghost" onClick={() => setTracker(v)}>Tracker</Button>
                <Button size="sm" variant="ghost" onClick={() => setEditVehicle(v)}>Edit</Button>
                <Button size="sm" variant={v.is_active ? 'danger' : 'secondary'} onClick={() => toggleActive(v)}>
                  {v.is_active ? 'Deactivate' : 'Activate'}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Places" description="Your depot and the venues you deliver to." actions={<Button size="sm" onClick={() => setEditPlace(null)}><Icon name="plus" className="h-4 w-4" /> Add place</Button>}>
        {!places.data ? (
          <Skeleton className="h-24 w-full" />
        ) : (
          <>
            <MapView className="mb-4 h-64" places={places.data.map((p) => ({ ...p, label: p.kind === 'depot' ? 'D' : '•' }))} />
            {places.data.length === 0 ? (
              <EmptyState title="No places yet" icon="pin">Add your kitchen or warehouse as a depot first, then the venues.</EmptyState>
            ) : (
              <ul className="divide-y divide-ink-100">
                {places.data.map((p) => (
                  <li key={p.id} className="flex items-center gap-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-ink-900">{p.name}</p>
                      <p className="truncate text-xs text-ink-500">{p.address || `${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}`}</p>
                    </div>
                    {p.kind === 'depot' && <Badge tone="brand">Depot</Badge>}
                    <Button size="sm" variant="ghost" onClick={() => setEditPlace(p)}>Edit</Button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Card>

      <VehicleModal
        open={editVehicle !== undefined}
        vehicle={editVehicle}
        drivers={drivers.data || []}
        onClose={() => setEditVehicle(undefined)}
        onSaved={(v) => {
          vehicles.reload()
          toast(`${v.name} saved`)
        }}
      />
      <PlaceModal
        open={editPlace !== undefined}
        place={editPlace}
        onClose={() => setEditPlace(undefined)}
        onSaved={(p) => {
          places.reload()
          toast(`${p.name} saved`)
        }}
      />
      <TrackerModal
        vehicle={tracker}
        onClose={(changed) => {
          setTracker(null)
          if (changed) vehicles.reload()
        }}
      />
    </div>
  )
}
