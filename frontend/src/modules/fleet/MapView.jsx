// Leaflet map with OpenStreetMap tiles. Used by the live map, trip replay, the planner and
// the place picker. Markers are plain HTML (divIcon), so no marker images are needed.
import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const DEFAULT_CENTRE = [33.6844, 73.0479] // Islamabad
const ROUTE_COLOURS = ['#2b3a9e', '#0f9488', '#d97706', '#be185d', '#4d7c0f', '#7c3aed']

export function routeColour(i) {
  return ROUTE_COLOURS[i % ROUTE_COLOURS.length]
}

function escape(text) {
  return String(text ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
}

function placeIcon(kind, label) {
  const depot = kind === 'depot'
  const bg = depot ? '#141b42' : '#ffffff'
  const fg = depot ? '#ffffff' : '#2b3a9e'
  return L.divIcon({
    className: '',
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    html: `<div style="width:26px;height:26px;border-radius:9999px;background:${bg};color:${fg};border:2px solid #2b3a9e;display:flex;align-items:center;justify-content:center;font:600 11px Figtree,sans-serif;box-shadow:0 1px 3px rgba(0,0,0,.3)">${escape(label ?? (depot ? 'D' : '•'))}</div>`,
  })
}

function vehicleIcon(name, stale, colour) {
  const bg = stale ? '#9ca3af' : colour || '#0f9488'
  return L.divIcon({
    className: '',
    iconSize: [120, 30],
    iconAnchor: [15, 15],
    html: `<div style="display:flex;align-items:center;gap:4px"><div style="width:30px;height:30px;border-radius:9999px;background:${bg};border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;color:#fff;font-size:14px">🚚</div><span style="background:#fff;border-radius:6px;padding:1px 6px;font:600 11px Figtree,sans-serif;box-shadow:0 1px 3px rgba(0,0,0,.25);white-space:nowrap">${escape(name)}</span></div>`,
  })
}

// places:   [{id, name, kind, lat, lng, label?}]
// vehicles: [{id, name, lat, lng, stale, colour, popup}]
// paths:    [{points: [[lat, lng], ...], colour, dashed}]
// onPick:   called with {lat, lng} when the map is clicked (place picker)
// picked:   {lat, lng} to show as a pin
// Map tiles. The public tile.openstreetmap.org servers block apps that don't meet
// their tile usage policy (we saw "403 Access blocked" from the Codespace), so we
// use CARTO's free Voyager basemap, which is built on OpenStreetMap data and needs
// no API key. Set VITE_MAP_TILE_URL to point at another provider if needed.
const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || 'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png'
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'

export function MapView({ places = [], vehicles = [], paths = [], onPick, picked, className = 'h-[420px]', fit = 'auto' }) {
  const box = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)
  const fitted = useRef('')
  const lastBounds = useRef(null)
  const pickRef = useRef(onPick)
  pickRef.current = onPick

  useEffect(() => {
    const m = L.map(box.current, { zoomControl: true, attributionControl: true }).setView(DEFAULT_CENTRE, 12)
    L.tileLayer(TILE_URL, {
      maxZoom: 19,
      subdomains: 'abcd',
      attribution: TILE_ATTRIBUTION,
    }).addTo(m)
    m.on('click', (e) => pickRef.current?.({ lat: Number(e.latlng.lat.toFixed(6)), lng: Number(e.latlng.lng.toFixed(6)) }))
    layer.current = L.layerGroup().addTo(m)
    map.current = m
    // Re-fit when the box changes size (cards animate in, the window is resized).
    const ro = new ResizeObserver(() => {
      m.invalidateSize()
      if (lastBounds.current) m.fitBounds(lastBounds.current, { padding: [40, 40], maxZoom: 15 })
    })
    ro.observe(box.current)
    return () => {
      ro.disconnect()
      m.remove()
    }
  }, [])

  useEffect(() => {
    const group = layer.current
    if (!group) return
    group.clearLayers()
    const bounds = []
    paths.forEach((p) => {
      if (p.points.length < 2) return
      L.polyline(p.points, { color: p.colour || '#2b3a9e', weight: 4, opacity: 0.8, dashArray: p.dashed ? '6 8' : null }).addTo(group)
      bounds.push(...p.points)
    })
    places.forEach((p) => {
      L.marker([p.lat, p.lng], { icon: placeIcon(p.kind, p.label) }).bindTooltip(escape(p.name)).addTo(group)
      bounds.push([p.lat, p.lng])
    })
    vehicles.forEach((v) => {
      const marker = L.marker([v.lat, v.lng], { icon: vehicleIcon(v.name, v.stale, v.colour), zIndexOffset: 1000 }).addTo(group)
      if (v.popup) marker.bindPopup(v.popup)
      bounds.push([v.lat, v.lng])
    })
    if (picked) {
      L.circleMarker([picked.lat, picked.lng], { radius: 9, color: '#be185d', weight: 3 }).addTo(group)
      bounds.push([picked.lat, picked.lng])
    }
    // Fit once per set of things shown, so live updates do not keep moving the map.
    const key = fit === 'always' ? Math.random().toString() : `${places.length}:${vehicles.map((v) => v.id).join(',')}:${paths.length}`
    if (bounds.length && key !== fitted.current && !onPick) {
      fitted.current = key
      lastBounds.current = bounds
      map.current.invalidateSize()
      map.current.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 })
    }
  }, [places, vehicles, paths, picked, fit, onPick])

  return <div ref={box} className={`z-0 w-full overflow-hidden rounded-xl ring-1 ring-ink-200 ${className}`} />
}
