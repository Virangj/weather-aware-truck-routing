import { useState } from 'react'
import MapView from './MapView'
import { LEVELS, LEVEL_COLORS } from './risk'

// Deployed frontend? Set VITE_API_URL to the backend's public URL
// (e.g. https://spotter-routing-api.onrender.com) in Vercel. Locally it
// stays empty, so the Vite dev proxy keeps forwarding /api to :8000.
const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

function RiskBadge({ level, levelName }) {
  const color = level === null || level === undefined ? '#9aa5b1' : LEVEL_COLORS[level]
  return (
    <span
      style={{
        display: 'inline-block',
        background: color,
        color: '#fff',
        borderRadius: 12,
        padding: '2px 10px',
        fontSize: 12,
        fontWeight: 600,
        whiteSpace: 'nowrap',
      }}
    >
      {levelName ?? 'No data'}
    </span>
  )
}

function formatEta(iso) {
  return new Date(iso).toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

function formatDuration(minutes) {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h > 0 ? `${h}h ${m}m` : `${m}m`
}

function defaultDeparture() {
  // Tomorrow 08:00 local time, in datetime-local format.
  const d = new Date()
  d.setDate(d.getDate() + 1)
  d.setHours(8, 0, 0, 0)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export default function App() {
  const [origin, setOrigin] = useState('Dallas, TX')
  const [destination, setDestination] = useState('Houston, TX')
  const [departure, setDeparture] = useState(defaultDeparture)
  const [loadWeight, setLoadWeight] = useState('35000')
  const [interval, setInterval] = useState('25')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [selectedRank, setSelectedRank] = useState(null)
  const [heatHour, setHeatHour] = useState(null) // null = ETA risk; 0-48 = heatmap hour

  const selectedRoute = result?.routes.find((r) => r.rank === selectedRank) ?? result?.routes[0]

  async function handleSubmit(e) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      const res = await fetch(`${API_BASE}/api/routes/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin,
          destination,
          departure: new Date(departure).toISOString(),
          load_weight_lb: Number(loadWeight),
          interval_miles: Number(interval),
        }),
      })
      const data = await res.json()
      if (!res.ok) {
        throw new Error(data.error || `Request failed (${res.status}).`)
      }
      setResult(data)
      setSelectedRank(data.routes.find((r) => r.recommended)?.rank ?? data.routes[0]?.rank)
      setHeatHour(null)
    } catch (err) {
      setError(
        err.message.includes('Failed to fetch')
          ? API_BASE
            ? 'Could not reach the backend. Check the deployed API is awake — Render free services sleep and take ~30–60s to wake — then try again.'
            : 'Could not reach the server. Make sure the Django backend is running on port 8000.'
          : err.message,
      )
    } finally {
      setLoading(false)
    }
  }

  const heatDate = result && heatHour !== null
    ? new Date(new Date(result.departure).getTime() + heatHour * 3600 * 1000)
    : null

  return (
    <div style={{ fontFamily: 'system-ui, -apple-system, sans-serif', color: '#1f2937', background: '#f3f4f6', minHeight: '100vh' }}>
      <header style={{ background: '#111827', color: '#fff', padding: '16px 24px' }}>
        <h1 style={{ margin: 0, fontSize: 22 }}>Weather-Aware Truck Routing</h1>
        <p style={{ margin: '4px 0 0', color: '#9ca3af', fontSize: 14 }}>
          Pick the safest route for your load — weather risk at every checkpoint, not just at departure.
        </p>
      </header>

      <main style={{ maxWidth: 1200, margin: '0 auto', padding: 20 }}>
        <form
          onSubmit={handleSubmit}
          style={{ background: '#fff', borderRadius: 8, padding: 20, boxShadow: '0 1px 3px rgba(0,0,0,.1)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16 }}
        >
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600 }}>
            Origin
            <input value={origin} onChange={(e) => setOrigin(e.target.value)} required placeholder="e.g. Dallas, TX"
              style={{ padding: '8px 10px', border: '1px solid #d1d5db', borderRadius: 6, fontSize: 14 }} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600 }}>
            Destination
            <input value={destination} onChange={(e) => setDestination(e.target.value)} required placeholder="e.g. Houston, TX"
              style={{ padding: '8px 10px', border: '1px solid #d1d5db', borderRadius: 6, fontSize: 14 }} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600 }}>
            Departure date &amp; time
            <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required
              style={{ padding: '8px 10px', border: '1px solid #d1d5db', borderRadius: 6, fontSize: 14 }} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600 }}>
            Load weight (lb)
            <input type="number" min="1" max="100000" value={loadWeight} onChange={(e) => setLoadWeight(e.target.value)} required
              style={{ padding: '8px 10px', border: '1px solid #d1d5db', borderRadius: 6, fontSize: 14 }} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 600 }}>
            Weather checkpoints every
            <select value={interval} onChange={(e) => setInterval(e.target.value)}
              style={{ padding: '8px 10px', border: '1px solid #d1d5db', borderRadius: 6, fontSize: 14 }}>
              <option value="10">10 miles</option>
              <option value="25">25 miles</option>
              <option value="50">50 miles</option>
            </select>
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <button type="submit" disabled={loading}
              style={{ padding: '10px 20px', background: loading ? '#9ca3af' : '#2563eb', color: '#fff', border: 'none', borderRadius: 6, fontSize: 15, fontWeight: 600, cursor: loading ? 'default' : 'pointer' }}>
              {loading ? 'Finding routes…' : 'Find safest route'}
            </button>
          </div>
        </form>

        {error && (
          <div style={{ background: '#fef2f2', border: '1px solid #fca5a5', color: '#991b1b', borderRadius: 8, padding: 14, marginTop: 16 }}>
            <strong>Could not plan this trip.</strong> {error} Try again, or check that the place names are spelled correctly.
          </div>
        )}

        {result && (
          <>
            <section style={{ marginTop: 20 }}>
              <h2 style={{ fontSize: 18, margin: '0 0 10px' }}>
                {result.origin.name.split(',')[0]} → {result.destination.name.split(',')[0]}
                <span style={{ fontWeight: 400, color: '#6b7280', fontSize: 14, marginLeft: 8 }}>
                  {result.routes_returned} route{result.routes_returned !== 1 ? 's' : ''} · {result.load_weight_lb.toLocaleString()} lb load · checkpoints every {result.interval_miles} mi
                </span>
              </h2>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
                {result.routes.map((route) => (
                  <article
                    key={route.rank}
                    onClick={() => setSelectedRank(route.rank)}
                    style={{
                      background: '#fff', borderRadius: 8, padding: 16, cursor: 'pointer',
                      border: route.rank === selectedRank ? '2px solid #2563eb' : '2px solid transparent',
                      boxShadow: '0 1px 3px rgba(0,0,0,.1)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong style={{ fontSize: 16 }}>Route {route.rank}</strong>
                      {route.recommended
                        ? <span style={{ background: '#16a34a', color: '#fff', borderRadius: 12, padding: '2px 10px', fontSize: 12, fontWeight: 700 }}>RECOMMENDED</span>
                        : <span style={{ color: '#6b7280', fontSize: 12 }}>Alternative</span>}
                    </div>
                    <p style={{ margin: '8px 0 4px', fontSize: 14 }}>
                      {route.distance_miles} mi · {formatDuration(route.duration_minutes)}
                    </p>
                    <p style={{ margin: '4px 0', fontSize: 14 }}>
                      <RiskBadge level={route.summary.worst_level} levelName={`Worst: ${route.summary.worst_level_name}`} />{' '}
                      <span style={{ color: '#4b5563' }}>
                        {route.summary.severe_miles} mi Severe · {route.summary.high_miles} mi High · avg risk {route.summary.avg_risk ?? 'n/a'}
                      </span>
                    </p>
                    <p style={{ margin: '8px 0 0', fontSize: 13, color: '#6b7280' }}>
                      Why this rank: {route.ranking_reason}
                    </p>
                  </article>
                ))}
              </div>
            </section>

            <section style={{ marginTop: 20, background: '#fff', borderRadius: 8, padding: 16, boxShadow: '0 1px 3px rgba(0,0,0,.1)' }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'center', justifyContent: 'space-between' }}>
                <h2 style={{ fontSize: 18, margin: 0 }}>Map — Route {selectedRoute?.rank} checkpoints</h2>
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 13 }}>
                  {LEVELS.map((name, i) => (
                    <span key={name} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <span style={{ width: 12, height: 12, borderRadius: '50%', background: LEVEL_COLORS[i], display: 'inline-block' }} />
                      {name}
                    </span>
                  ))}
                </div>
              </div>

              <div style={{ marginTop: 12, background: '#f9fafb', border: '1px solid #e5e7eb', borderRadius: 8, padding: 12 }}>
                <label style={{ fontSize: 14, fontWeight: 600, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                  <input
                    type="checkbox"
                    checked={heatHour !== null}
                    onChange={(e) => setHeatHour(e.target.checked ? 0 : null)}
                  />
                  Weather heatmap — show risk at a future hour instead of at each checkpoint&apos;s ETA
                </label>
                {heatHour !== null && (
                  <div style={{ marginTop: 10 }}>
                    <input
                      type="range" min="0" max="48" value={heatHour}
                      onChange={(e) => setHeatHour(Number(e.target.value))}
                      style={{ width: '100%' }}
                    />
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, color: '#4b5563' }}>
                      <span>Departure +0h</span>
                      <strong>+{heatHour}h — {heatDate?.toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</strong>
                      <span>+48h</span>
                    </div>
                    <p style={{ fontSize: 13, color: '#6b7280', margin: '6px 0 0' }}>
                      Checkpoint colours now show the forecast risk {heatHour} hour{heatHour === 1 ? '' : 's'} after departure, along the whole corridor. Click a checkpoint for wind, rain and snow at that hour.
                    </p>
                  </div>
                )}
              </div>

              <div style={{ height: 480, marginTop: 12, borderRadius: 8, overflow: 'hidden', border: '1px solid #e5e7eb' }}>
                <MapView
                  result={result}
                  selectedRank={selectedRank}
                  heatHour={heatHour}
                  onSelectRoute={setSelectedRank}
                />
              </div>
              <p style={{ fontSize: 13, color: '#6b7280', margin: '10px 0 0' }}>
                Click a route line to select it, or a checkpoint dot for its weather and ETA. Colours show risk
                {heatHour === null ? ' at the truck’s estimated arrival time' : ` at departure +${heatHour}h`}.
              </p>
            </section>

            {selectedRoute && (
              <section style={{ marginTop: 20, background: '#fff', borderRadius: 8, padding: 16, boxShadow: '0 1px 3px rgba(0,0,0,.1)' }}>
                <h2 style={{ fontSize: 18, margin: '0 0 10px' }}>
                  Route {selectedRoute.rank} checkpoints — weather at ETA
                </h2>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
                    <thead>
                      <tr style={{ textAlign: 'left', borderBottom: '2px solid #e5e7eb', color: '#6b7280' }}>
                        <th style={{ padding: '8px 6px' }}>Mile</th>
                        <th style={{ padding: '8px 6px' }}>ETA</th>
                        <th style={{ padding: '8px 6px' }}>Wind</th>
                        <th style={{ padding: '8px 6px' }}>Rain</th>
                        <th style={{ padding: '8px 6px' }}>Snow</th>
                        <th style={{ padding: '8px 6px' }}>Risk</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedRoute.checkpoints.map((cp) => (
                        <tr key={cp.miles_from_origin} style={{ borderBottom: '1px solid #f3f4f6' }}>
                          <td style={{ padding: '8px 6px' }}>{cp.miles_from_origin} mi</td>
                          <td style={{ padding: '8px 6px' }}>{formatEta(cp.eta)}</td>
                          <td style={{ padding: '8px 6px' }}>{cp.weather ? `${cp.weather.wind_mph} mph` : '—'}</td>
                          <td style={{ padding: '8px 6px' }}>{cp.weather ? `${cp.weather.rain_in_hr} in/hr` : '—'}</td>
                          <td style={{ padding: '8px 6px' }}>{cp.weather ? `${cp.weather.snow_in_hr} in/hr` : '—'}</td>
                          <td style={{ padding: '8px 6px' }}>
                            <RiskBadge level={cp.risk.level} levelName={cp.risk.level_name} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </>
        )}

        <footer style={{ marginTop: 24, fontSize: 13, color: '#6b7280' }}>
          Routes: OSRM (OpenStreetMap) · Geocoding: Open-Meteo · Weather: Open-Meteo (free, no key).
          Risk thresholds and load rules follow the Spotter.Ai assessment brief.
        </footer>
      </main>
    </div>
  )
}
