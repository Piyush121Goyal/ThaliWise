import { describe, expect, it } from 'vitest'
import { fmtQty, maxDrift, pdsDefault, perPersonPerDay, trafficLight, whatsappText } from './lib'

describe('lib', () => {
  it('FT1 traffic light thresholds', () => {
    expect(trafficLight(100)).toBe('green')
    expect(trafficLight(95)).toBe('green')
    expect(trafficLight(80)).toBe('amber')
    expect(trafficLight(60)).toBe('red')
  })
  it('FT2 per-person-per-day cost', () => {
    expect(perPersonPerDay(1400, 5)).toBe(40)
    expect(perPersonPerDay(100, 0)).toBe(0)
  })
  it('FT3 PDS default for family of 5 (~5.8 kg/week)', () => {
    const p = pdsDefault(5)
    expect(p.rice + p.wheat).toBeCloseTo(5.8, 1)
  })
  it('FT4 quantity formatting', () => {
    expect(fmtQty({ quantity: 0.25, unit: 'kg' }, 'en')).toBe('250 g')
    expect(fmtQty({ quantity: 2.5, unit: 'kg' }, 'hi')).toBe('2.5 किलो')
    expect(fmtQty({ quantity: 12, unit: 'eggs' }, 'en')).toBe('12 eggs')
  })
  it('FT5 WhatsApp text has total and skips zero rows', () => {
    const txt = whatsappText({ cost: 100.4, shopping_list: [
      { name_en: 'Rice', name_hi: 'चावल', quantity: 2, unit: 'kg', cost: 84 },
      { name_en: 'Atta', name_hi: 'आटा', quantity: 0, unit: 'kg', cost: 0 }] }, 'en')
    expect(txt).toContain('Rice: 2 kg – ₹84')
    expect(txt).not.toContain('Atta')
    expect(txt).toContain('Total: ₹100')
  })
  it('FT6 max drift', () => {
    expect(maxDrift({ nutrient_drift_pct: { a: -1.24, b: 0.5 } })).toBe(1.2)
  })
})
