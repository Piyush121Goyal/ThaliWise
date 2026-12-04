// Pure helpers (unit-tested with Vitest)

export const MEALS = ['breakfast', 'lunch', 'snack', 'dinner']

export function trafficLight(pct) {
  if (pct >= 95) return 'green'
  if (pct >= 75) return 'amber'
  return 'red'
}

export function perPersonPerDay(cost, members) {
  if (!members || members <= 0) return 0
  return Math.round((cost / 7 / members) * 10) / 10
}

export function pdsDefault(members) {
  // NFSA/PMGKAY: 5 kg per person per month -> kg per week, split rice/wheat equally
  const week = (5 * members * 12) / 52
  return { rice: Math.round((week / 2) * 10) / 10, wheat: Math.round((week / 2) * 10) / 10 }
}

export function fmtQty(row, lang) {
  if (row.unit === 'eggs') return lang === 'hi' ? `${row.quantity} अंडे` : `${row.quantity} eggs`
  if (row.quantity < 1) return `${Math.round(row.quantity * 1000)} ${row.unit === 'L' ? 'ml' : 'g'}`
  return `${row.quantity} ${row.unit === 'L' ? 'L' : (lang === 'hi' ? 'किलो' : 'kg')}`
}

export function whatsappText(result, lang) {
  const hi = lang === 'hi'
  const lines = [hi ? '🛒 थालीवाइज़ ख़रीदारी सूची (1 हफ़्ता)' : '🛒 ThaliWise shopping list (1 week)']
  for (const r of result.shopping_list) {
    if (r.quantity <= 0) continue
    lines.push(`• ${hi ? r.name_hi : r.name_en}: ${fmtQty(r, lang)} – ₹${Math.round(r.cost)}`)
  }
  lines.push(`${hi ? 'कुल' : 'Total'}: ₹${Math.round(result.cost)}`)
  return lines.join('\n')
}

export function maxDrift(validation) {
  const vals = Object.values(validation?.nutrient_drift_pct || {}).map(Math.abs)
  return vals.length ? Math.round(Math.max(...vals) * 10) / 10 : 0
}

export function newMember(age = 30, sex = 'F') {
  return { age, sex, activity: 'moderate', physiological: 'none' }
}

export const DEFAULT_FAMILY = [newMember(35, 'M'), newMember(32, 'F'), newMember(14, 'F'), newMember(8, 'M'), newMember(62, 'F')]
