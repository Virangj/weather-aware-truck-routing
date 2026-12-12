/**
 * Risk classification, mirrored from backend/routing_app/risk.py.
 * Used only for the heatmap slider: the backend sends each checkpoint's
 * 0-48h forecast (wind mph, rain in/hr, snow in/hr) and the frontend
 * re-classifies risk at the selected hour offset without a new request.
 * If the thresholds ever change, update both files together.
 *
 * Wind mph:  Low <25, Moderate 25-34, High 35-44, Severe 45-54, No Travel >=55
 * Rain in/hr: Low <0.10, Moderate 0.10-0.25, High 0.25-0.50, Severe 0.50-1.00, No Travel >1.00
 * Snow in/hr: Low <0.5, Moderate 0.5-1.0, High 1.0-2.0, Severe 2.0-3.0, No Travel >3.0
 * Load rules: 45-54 mph + >30,000 lb -> No Travel; 35-44 mph + >40,000 lb -> Severe.
 */

export const LEVELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel']

export const LEVEL_COLORS = {
  0: '#2e9e5b',
  1: '#e8b93c',
  2: '#e07b39',
  3: '#d64545',
  4: '#7a1f1f',
}

function windLevel(mph) {
  if (mph >= 55) return 4
  if (mph >= 45) return 3
  if (mph >= 35) return 2
  if (mph >= 25) return 1
  return 0
}

function rainLevel(inHr) {
  if (inHr > 1.0) return 4
  if (inHr >= 0.5) return 3
  if (inHr >= 0.25) return 2
  if (inHr >= 0.1) return 1
  return 0
}

function snowLevel(inHr) {
  if (inHr > 3.0) return 4
  if (inHr >= 2.0) return 3
  if (inHr >= 1.0) return 2
  if (inHr >= 0.5) return 1
  return 0
}

export function classify(windMph, rainInHr, snowInHr, loadWeightLb) {
  let level = Math.max(windLevel(windMph), rainLevel(rainInHr), snowLevel(snowInHr))
  if (windMph >= 45 && windMph <= 54 && loadWeightLb > 30000) level = 4
  else if (windMph >= 35 && windMph <= 44 && loadWeightLb > 40000) level = Math.max(level, 3)
  return level
}
