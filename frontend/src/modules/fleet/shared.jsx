// Shared bits for the M6 fleet screens.
import { Badge } from '../../components/ui/index.js'
import { getTokens } from '../../lib/api.js'
import { clockTime } from '../../lib/format.js'

export const VEHICLE_KINDS = [
  { value: 'van', label: 'Van' },
  { value: 'truck', label: 'Truck' },
  { value: 'pickup', label: 'Pickup' },
  { value: 'car', label: 'Car' },
  { value: 'motorbike', label: 'Motorbike' },
  { value: 'other', label: 'Other' },
]

export const PLACE_KINDS = [
  { value: 'venue', label: 'Venue' },
  { value: 'depot', label: 'Depot (kitchen or warehouse)' },
  { value: 'supplier', label: 'Supplier' },
  { value: 'other', label: 'Other' },
]

export const PURPOSES = [
  { value: 'deliver', label: 'Deliver' },
  { value: 'setup', label: 'Set up' },
  { value: 'pickup', label: 'Pick up' },
  { value: 'collect', label: 'Collect after event' },
  { value: 'other', label: 'Other' },
]

const TRIP_TONES = { planned: 'brand', in_progress: 'success', completed: 'neutral', cancelled: 'danger' }
const STOP_TONES = { pending: 'neutral', arrived: 'warning', done: 'success', skipped: 'danger' }

export function TripStatus({ status }) {
  return <Badge tone={TRIP_TONES[status]} dot={status === 'in_progress'}>{status.replace('_', ' ')}</Badge>
}

export function StopStatus({ stop }) {
  if (stop.late && stop.status === 'pending') return <Badge tone="danger">running late</Badge>
  return <Badge tone={STOP_TONES[stop.status]}>{stop.status}</Badge>
}

// "2:30 pm – 4:00 pm" for a stop's window, in the company's time zone.
export function windowText(stop, tz) {
  if (!stop.window_start && !stop.window_end) return 'Any time'
  const a = stop.window_start ? clockTime(stop.window_start, tz) : 'any time'
  const b = stop.window_end ? clockTime(stop.window_end, tz) : 'later'
  return `${a} – ${b}`
}

export function ago(seconds) {
  if (seconds == null) return 'no signal yet'
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  return `${Math.floor(seconds / 3600)} h ago`
}

// WebSocket to the API with the current access token (browsers cannot send headers on sockets).
export function fleetSocket(path) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const token = getTokens()?.access_token || ''
  return new WebSocket(`${proto}://${window.location.host}/api/v1/fleet/ws/${path}?token=${encodeURIComponent(token)}`)
}
