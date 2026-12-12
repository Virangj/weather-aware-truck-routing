import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { LEVELS, LEVEL_COLORS, classify } from './risk'

const ROUTE_COLORS = ['#2563eb', '#7c3aed', '#0d9488']

function formatEta(iso) {
  const d = new Date(iso)
  return d.toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * Leaflet map showing all routes, checkpoints and the heatmap.
 *
 * Props:
 * - result: the /api/routes/ response (or null)
 * - selectedRank: rank of the route currently selected in the UI
 * - heatHour: 0-48 forecast hour offset, or null for "ETA risk" mode
 * - onSelectRoute(rank): called when a route line is clicked
 */
export default function MapView({ result, selectedRank, heatHour, onSelectRoute }) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const layerRef = useRef(null)

  // Create the map once.
  useEffect(() => {
    if (!mapRef.current) {
      mapRef.current = L.map(containerRef.current, {
        center: [39.5, -98.35],
        zoom: 4,
        scrollWheelZoom: true,
      })
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        maxZoom: 18,
      }).addTo(mapRef.current)
    }
    return () => {
      if (mapRef.current) {
        mapRef.current.remove()
        mapRef.current = null
      }
    }
  }, [])

  // Redraw routes / checkpoints whenever the data or the heat slider moves.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (layerRef.current) {
      layerRef.current.remove()
      layerRef.current = null
    }
    if (!result) return

    const group = L.layerGroup()
    const bounds = []

    result.routes.forEach((route, i) => {
      const selected = route.rank === selectedRank
      const latlngs = route.geometry.map(([lon, lat]) => [lat, lon])
      latlngs.forEach((p) => bounds.push(p))
      const line = L.polyline(latlngs, {
        color: selected ? ROUTE_COLORS[i % ROUTE_COLORS.length] : '#9aa5b1',
        weight: selected ? 5 : 3,
        opacity: selected ? 0.95 : 0.6,
      })
      line.bindTooltip(
        `Route ${route.rank}${route.recommended ? ' — Recommended' : ''} · ${route.distance_miles} mi · ${route.duration_minutes} min`,
      )
      line.on('click', () => onSelectRoute(route.rank))
      line.addTo(group)

      route.checkpoints.forEach((cp) => {
        let level = cp.risk.level
        let label = cp.risk.level_name
        let weather = cp.weather
        let when = `ETA ${formatEta(cp.eta)}`
        if (heatHour !== null) {
          const f = cp.forecast_48h?.[heatHour]
          if (f && f.wind_mph !== null) {
            level = classify(f.wind_mph, f.rain_in_hr, f.snow_in_hr, result.load_weight_lb)
            label = LEVELS[level]
            weather = f
            const t = new Date(result.departure)
            t.setHours(t.getHours() + heatHour)
            when = `Forecast +${heatHour}h (${t.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })})`
          } else {
            level = null
            label = 'No data'
          }
        }
        const color = level === null ? '#9aa5b1' : LEVEL_COLORS[level]
        const marker = L.circleMarker([cp.lat, cp.lon], {
          radius: selected ? 9 : 6,
          color: '#ffffff',
          weight: 2,
          fillColor: color,
          fillOpacity: 0.95,
        })
        const weatherLines = weather
          ? `<br>Wind ${weather.wind_mph} mph · Rain ${weather.rain_in_hr} in/hr · Snow ${weather.snow_in_hr} in/hr`
          : '<br>Weather data not available for this time.'
        marker.bindPopup(
          `<strong>Checkpoint — ${cp.miles_from_origin} mi from origin</strong><br>` +
            `${when}<br>Risk: <strong>${label}</strong>${weatherLines}`,
        )
        marker.addTo(group)
      })
    })

    // Origin / destination markers.
    const originIcon = L.divIcon({
      className: 'endpoint-marker',
      html: '<div style="background:#16a34a;color:#fff;border-radius:50%;width:26px;height:26px;display:flex;align-items:center;justify-content:center;font-weight:700;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)">A</div>',
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    })
    const destIcon = L.divIcon({
      className: 'endpoint-marker',
      html: '<div style="background:#dc2626;color:#fff;border-radius:50%;width:26px;height:26px;display:flex;align-items:center;justify-content:center;font-weight:700;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)">B</div>',
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    })
    L.marker([result.origin.lat, result.origin.lon], { icon: originIcon })
      .bindPopup(`<strong>Origin</strong><br>${result.origin.name}`)
      .addTo(group)
    L.marker([result.destination.lat, result.destination.lon], { icon: destIcon })
      .bindPopup(`<strong>Destination</strong><br>${result.destination.name}`)
      .addTo(group)
    bounds.push([result.origin.lat, result.origin.lon])
    bounds.push([result.destination.lat, result.destination.lon])

    group.addTo(map)
    layerRef.current = group
    if (bounds.length) map.fitBounds(bounds, { padding: [40, 40] })
  }, [result, selectedRank, heatHour, onSelectRoute])

  return <div ref={containerRef} style={{ height: '100%', width: '100%' }} />
}
