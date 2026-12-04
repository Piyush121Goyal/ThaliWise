import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DEFAULT_FAMILY, MEALS, fmtQty, maxDrift, newMember, pdsDefault, perPersonPerDay, trafficLight, whatsappText } from './lib'

// ---------- storage + api
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d } catch { return d } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* storage blocked */ } },
}
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts })
  if (!r.ok) throw new Error((await r.text()).slice(0, 300))
  return r.json()
}

// ---------- visual vocab (monochrome UI; colour only where it carries meaning)
const BTN = 'rounded-full bg-white text-black font-medium hover:bg-neutral-200 transition disabled:opacity-50'
const BTN_GHOST = 'rounded-full border border-white/20 text-white font-medium hover:bg-white/10 transition'
const MEAL_ICON = { breakfast: '🌅', lunch: '🍛', snack: '🥜', dinner: '🌙' }
const DIETS = [
  { id: 'veg', icon: '🥦' }, { id: 'egg', icon: '🥚' }, { id: 'nonveg', icon: '🍗' }, { id: 'jain', icon: '🌿' },
]
// food group -> display bucket (≤ 7 buckets, fixed colour order, dark-surface steps)
const BUCKET_OF = { cereal: 'grains', millet: 'grains', pulse: 'pulses', glv: 'veg', veg: 'veg', root: 'veg', fruit: 'fruit',
  dairy: 'protein', egg: 'protein', flesh: 'protein', nut_seed: 'nuts', fat: 'oil', sugar: 'oil' }
const BUCKETS = [
  { id: 'grains', color: '#f0b429', icon: '🌾' }, { id: 'pulses', color: '#f2865e', icon: '🫘' },
  { id: 'veg', color: '#3fb950', icon: '🥬' }, { id: 'fruit', color: '#f08fb5', icon: '🍌' },
  { id: 'protein', color: '#5b9cf0', icon: '🥛' }, { id: 'nuts', color: '#2fc79a', icon: '🥜' },
  { id: 'oil', color: '#9d8ff2', icon: '🫙' },
]
const TL = { green: 'bg-emerald-400', amber: 'bg-amber-300', red: 'bg-rose-400' }
const TL_TEXT = { green: 'text-emerald-300', amber: 'text-amber-300', red: 'text-rose-300' }

function memberLook(m) {
  if (m.physiological === 'pregnant') return { icon: '🤰', key: 'pregnant' }
  if (m.physiological === 'lactating') return { icon: '🤱', key: 'lactating' }
  if (m.age >= 60) return { icon: m.sex === 'M' ? '👴' : '👵', key: 'elder' }
  if (m.age < 13) return { icon: m.sex === 'M' ? '👦' : '👧', key: m.sex === 'M' ? 'boy' : 'girl' }
  return { icon: m.sex === 'M' ? '👨' : '👩', key: m.sex === 'M' ? 'man' : 'woman' }
}

// ================================================================ App
export default function App() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const [consent, setConsent] = useState(store.get('tw_consent', false))
  const [view, setView] = useState('form')
  const [members, setMembers] = useState(DEFAULT_FAMILY)
  const [budget, setBudget] = useState(1400)
  const [region, setRegion] = useState('delhi')
  const [diet, setDiet] = useState('veg')
  const [pdsOn, setPdsOn] = useState(false)
  const [pds, setPds] = useState(pdsDefault(5))
  const [regions, setRegions] = useState([{ id: 'delhi', label_en: 'Delhi-NCR', label_hi: 'दिल्ली-एनसीआर' }])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => { api('/api/regions').then(setRegions).catch(() => {}) }, [])
  useEffect(() => { document.documentElement.lang = lang }, [lang])

  const switchLang = () => { const n = lang === 'hi' ? 'en' : 'hi'; i18n.changeLanguage(n); try { localStorage.setItem('tw_lang', n) } catch { /* ignore */ } }
  const regionLabel = (id) => { const r = regions.find((x) => x.id === id); return r ? (lang === 'hi' ? r.label_hi : r.label_en) : id }

  const request = () => ({
    members, budget: Number(budget), region, diet, language: lang,
    pds_rice_kg: pdsOn ? Number(pds.rice) : 0, pds_wheat_kg: pdsOn ? Number(pds.wheat) : 0,
  })

  const makePlan = async () => {
    setLoading(true); setError(null)
    try {
      const r = await api('/api/plan', { method: 'POST', body: JSON.stringify(request()) })
      setResult(r); store.set('tw_last_plan', r); setOffline(false); setView('result'); window.scrollTo(0, 0)
    } catch (e) {
      const last = store.get('tw_last_plan', null)
      if (last && !navigator.onLine) { setResult(last); setOffline(true); setView('result') } else setError(e.message)
    } finally { setLoading(false) }
  }

  if (!consent) return <Consent {...{ t, lang, switchLang }} onAgree={() => { store.set('tw_consent', true); setConsent(true) }} />

  return (
    <div className="min-h-screen bg-black text-white">
      <Header {...{ t, lang, switchLang, setView, view }} />
      {view === 'form' && <Hero {...{ t, lang, makePlan, loading }} />}
      <main className="max-w-6xl mx-auto px-4 sm:px-6 pb-32 pt-6 sm:pt-10">
        {view === 'form' && (
          <Form {...{ t, lang, members, setMembers, budget, setBudget, region, setRegion, regions, diet, setDiet, pdsOn, setPdsOn, pds, setPds, error }} />
        )}
        {view === 'result' && result && (
          <Result {...{ t, lang, result, setResult, offline, members: members.length, request, regionLabel: regionLabel(region), back: () => setView('form') }} />
        )}
        {view === 'counsellor' && (
          <Counsellor {...{ t, lang, regionLabel, onOpen: (h) => {
            setMembers(h.members); setBudget(h.weekly_budget); setRegion(h.region_id); setDiet(h.diet)
            setPdsOn(h.pds_kg_rice + h.pds_kg_wheat > 0); setPds({ rice: h.pds_kg_rice, wheat: h.pds_kg_wheat }); setView('form')
          } }} />
        )}
        <p className="mt-12 pt-6 border-t border-white/10 text-xs text-neutral-500 leading-relaxed flex gap-2"><span>⚕️</span><span>{t('disclaimer')}</span></p>
      </main>
      {view === 'form' && <ActionBar {...{ t, members, budget, loading, makePlan }} />}
      {loading && <Loader t={t} />}
    </div>
  )
}

// ================================================================ chrome
// Monochrome thali: plate rim with four katoris and the rice in the middle.
function Logo({ size = 40, stroke = 2.5 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth={stroke} aria-hidden="true">
      <circle cx="32" cy="32" r="29" />
      <circle cx="21" cy="22" r="6.5" /><circle cx="43" cy="22" r="6.5" />
      <circle cx="21" cy="42" r="6.5" /><circle cx="43" cy="42" r="6.5" />
      <circle cx="32" cy="32" r="3" fill="currentColor" />
    </svg>
  )
}

function Header({ t, lang, switchLang, setView, view }) {
  return (
    <header className="sticky top-0 z-20 bg-black/80 backdrop-blur border-b border-white/10">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 h-14 flex items-center gap-3">
        <button className="flex items-center gap-2.5 text-left" onClick={() => setView('form')}>
          <Logo size={24} stroke={3} />
          <span className="font-display font-bold text-[17px] tracking-tight">{t('app')}</span>
        </button>
        <div className="ml-auto flex gap-1 sm:gap-3 items-center">
          <button onClick={() => setView(view === 'counsellor' ? 'form' : 'counsellor')} data-testid="counsellor-btn"
            className="hidden sm:block text-sm px-3 py-2 text-neutral-400 hover:text-white transition">{t('counsellor')}</button>
          <button onClick={() => setView(view === 'counsellor' ? 'form' : 'counsellor')} aria-label={t('counsellor')} data-testid="counsellor-btn"
            className="sm:hidden w-10 h-10 rounded-full text-neutral-300 hover:bg-white/10 transition">👥</button>
          <button onClick={switchLang} data-testid="lang-btn" className={`${BTN} text-sm px-4 py-1.5`}>
            {lang === 'hi' ? 'English' : 'हिंदी'}</button>
        </div>
      </div>
    </header>
  )
}

function Hero({ t, lang, makePlan, loading }) {
  const toForm = () => document.getElementById('plan-form')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  return (
    <section className="border-b border-white/10">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-14 sm:py-24 grid lg:grid-cols-[1.4fr_1fr] gap-10 items-center">
        <div>
          <h1 className={`font-display font-bold tracking-tight text-[40px] sm:text-7xl ${lang === 'hi' ? 'leading-[1.25]' : 'leading-[0.95]'}`}>
            {t('heroA')}<br />{t('heroB')}
          </h1>
          <p className="mt-6 max-w-lg text-neutral-400 text-[15px] sm:text-base leading-relaxed">{t('heroSub')}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button onClick={toForm} className={`${BTN} px-5 py-3 text-[15px]`}>{t('heroCta')} <span className="ml-1">→</span></button>
            <button onClick={makePlan} disabled={loading} data-testid="try-sample" className={`${BTN_GHOST} px-5 py-3 text-[15px]`}>{t('heroTry')}</button>
          </div>
        </div>
        <div className="hidden sm:flex flex-col items-center">
          <div className="relative w-80 h-80 flex items-center justify-center">
            <div className="halo absolute inset-0 rounded-full blur-2xl" />
            <div className="relative text-white drop-shadow-[0_0_18px_rgba(255,255,255,.35)]"><Logo size={150} stroke={1.6} /></div>
          </div>
          <div className="mt-4 font-mono text-[13px] text-neutral-400 text-center space-y-1.5">
            <div>{t('heroL1')}</div><div>{t('heroL2')}</div><div>{t('heroL3')}</div>
          </div>
        </div>
      </div>
      <div className="border-t border-white/10 py-6 text-center">
        <div className="text-[11px] uppercase tracking-[0.25em] text-neutral-500">{t('builtOn')}</div>
        <div className="mt-3 flex flex-wrap justify-center gap-x-10 gap-y-2 px-4 text-sm text-neutral-300">
          {['ICMR-NIN 2020', 'IFCT 2017', 'HiGHS LP', 'Groq LLM', 'PDS-aware'].map((x) => <span key={x}>{x}</span>)}
        </div>
      </div>
    </section>
  )
}

function Consent({ t, lang, switchLang, onAgree }) {
  return (
    <div className="min-h-screen bg-black text-white flex items-center justify-center p-5 relative overflow-hidden">
      <div className="halo absolute w-[520px] h-[520px] rounded-full blur-3xl opacity-40 -top-40 left-1/2 -translate-x-1/2" />
      <div className="relative card rounded-3xl max-w-md w-full p-7">
        <div className="flex flex-col items-center text-center mb-6">
          <Logo size={64} stroke={2} />
          <div className="font-display text-4xl font-bold tracking-tight mt-4">{t('app')}</div>
          <div className="text-neutral-400 mt-1">{t('tagline')}</div>
        </div>
        <div className="grid grid-cols-3 gap-2 mb-6 text-center text-xs text-neutral-400">
          {[['💰', t('step2')], ['🍛', t('tabPlan')], ['🛒', t('tabShop')]].map(([i, l]) => (
            <div key={l} className="rounded-2xl border border-white/10 py-3 px-1"><div className="text-2xl mb-1">{i}</div>{l}</div>
          ))}
        </div>
        <h2 className="font-display font-medium text-lg mb-1.5">{t('consentTitle')}</h2>
        <p className="text-neutral-400 leading-relaxed mb-6 text-[15px]">{t('consentText')}</p>
        <button onClick={onAgree} data-testid="agree" className={`${BTN} w-full py-3.5`}>{t('agree')} →</button>
        <button onClick={switchLang} className="w-full mt-3 text-neutral-400 hover:text-white py-2 transition">{lang === 'hi' ? 'Switch to English' : 'हिंदी में देखें'}</button>
      </div>
    </div>
  )
}

function Section({ step, title, sub, children, id }) {
  return (
    <section id={id} className="card rounded-3xl p-5 sm:p-7 scroll-mt-20">
      <div className="mb-6">
        <div className="font-mono text-xs text-neutral-500 mb-2">0{step}</div>
        <h2 className="font-display font-bold text-2xl sm:text-[28px] tracking-tight leading-tight">{title}</h2>
        <p className="text-sm text-neutral-400 mt-1.5">{sub}</p>
      </div>
      {children}
    </section>
  )
}

// ================================================================ form
function Form({ t, lang, members, setMembers, budget, setBudget, region, setRegion, regions, diet, setDiet, pdsOn, setPdsOn, pds, setPds, error }) {
  const upd = (i, patch) => setMembers(members.map((m, j) => (j === i ? { ...m, ...patch } : m)))
  const ppd = perPersonPerDay(budget, members.length)
  const presets = [[25, 'presetTight'], [35, 'presetUsual'], [45, 'presetComfort']].map(([v, k]) => [Math.round((v * 7 * members.length) / 50) * 50, k])
  return (
    <div className="grid lg:grid-cols-2 gap-5 items-start" id="plan-form">
      <Section step="1" title={t('step1')} sub={t('step1Sub')}>
        <div className="space-y-3">
          {members.map((m, i) => {
            const look = memberLook(m)
            const canPreg = m.sex === 'F' && m.age >= 18 && m.age <= 50
            return (
              <div key={i} className="rounded-2xl border border-white/10 bg-white/[0.02] p-3" data-testid="member-row">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-2xl bg-white/5 border border-white/10 flex items-center justify-center text-3xl">{look.icon}</div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium">{t(look.key)}</div>
                    <div className="text-xs text-neutral-500">{m.age} {t('yrs')} · {t(m.activity)}</div>
                  </div>
                  <div className="flex items-center rounded-full border border-white/15">
                    <button className="w-9 h-9 text-lg text-neutral-400 hover:text-white" onClick={() => upd(i, { age: Math.max(1, m.age - 1) })} aria-label="-">−</button>
                    <input type="number" min="1" max="110" value={m.age} aria-label={t('age')}
                      onChange={(e) => upd(i, { age: Math.max(1, Math.min(110, Number(e.target.value) || 1)) })}
                      className="w-10 text-center font-semibold outline-none bg-transparent" />
                    <button className="w-9 h-9 text-lg text-neutral-400 hover:text-white" onClick={() => upd(i, { age: Math.min(110, m.age + 1) })} aria-label="+">+</button>
                  </div>
                  <button onClick={() => setMembers(members.filter((_, j) => j !== i))} disabled={members.length === 1}
                    className="w-8 h-8 rounded-full text-neutral-500 hover:bg-white/10 hover:text-white disabled:opacity-30" aria-label={t('remove')}>✕</button>
                </div>
                <div className="flex flex-wrap gap-1.5 mt-3">
                  {[['F', 'female'], ['M', 'male']].map(([v, k]) => (
                    <Chip key={v} on={m.sex === v} onClick={() => upd(i, { sex: v, physiological: v === 'M' ? 'none' : m.physiological })}>{t(k)}</Chip>
                  ))}
                  <span className="w-px bg-white/10 mx-1" />
                  {['sedentary', 'moderate', 'heavy'].map((a) => <Chip key={a} on={m.activity === a} onClick={() => upd(i, { activity: a })}>{t(a)}</Chip>)}
                  {canPreg && <span className="w-px bg-white/10 mx-1" />}
                  {canPreg && ['pregnant', 'lactating'].map((p) => (
                    <Chip key={p} on={m.physiological === p} onClick={() => upd(i, { physiological: m.physiological === p ? 'none' : p })}>{t(p)}</Chip>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
        <button onClick={() => setMembers([...members, newMember()])}
          className="mt-3 w-full py-3 rounded-2xl border border-dashed border-white/20 text-neutral-300 hover:text-white hover:border-white/40 hover:bg-white/[0.03] transition">{t('addMember')}</button>
      </Section>

      <Section step="2" title={t('step2')} sub={t('step2Sub')}>
        <div className="rounded-2xl card-hi p-5 text-center mb-6">
          <div className="font-mono text-[11px] uppercase tracking-[0.2em] text-neutral-500">{t('weeklyBudget')}</div>
          <div className="flex items-center justify-center gap-1 mt-2">
            <span className="font-display text-3xl text-neutral-500">₹</span>
            <input type="number" value={budget} onChange={(e) => setBudget(Number(e.target.value))} data-testid="budget"
              className="w-44 font-display text-6xl font-bold tracking-tight bg-transparent text-center outline-none" />
          </div>
          <div className="font-mono text-[13px] text-neutral-400 mt-1">{t('perPersonHint', { v: ppd })}</div>
          <input type="range" min="300" max="4000" step="50" value={budget} onChange={(e) => setBudget(Number(e.target.value))}
            className="w-full mt-5 accent-white" aria-label={t('weeklyBudget')} />
          <div className="flex flex-wrap gap-2 justify-center mt-3">
            {presets.map(([v, k]) => <Chip key={k} on={budget === v} onClick={() => setBudget(v)}>{t(k)} · ₹{v}</Chip>)}
          </div>
        </div>

        <Label>{t('diet')}</Label>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-6" data-testid="diet">
          {DIETS.map((d) => (
            <button key={d.id} onClick={() => setDiet(d.id)}
              className={`rounded-2xl p-3 text-left transition border ${diet === d.id ? 'bg-white text-black border-white' : 'border-white/10 hover:border-white/30'}`}>
              <div className="text-2xl">{d.icon}</div>
              <div className="font-semibold text-sm mt-1">{t(d.id)}</div>
              <div className={`text-[11px] leading-tight ${diet === d.id ? 'text-neutral-600' : 'text-neutral-500'}`}>{t(`diet${d.id[0].toUpperCase()}${d.id.slice(1)}Sub`)}</div>
            </button>
          ))}
        </div>

        <Label>{t('region')}</Label>
        <div className="relative mb-6">
          <span className="absolute left-4 top-1/2 -translate-y-1/2 text-sm">📍</span>
          <select value={region} onChange={(e) => setRegion(e.target.value)} data-testid="region"
            className="w-full appearance-none rounded-full bg-transparent border border-white/15 pl-11 pr-10 py-3 outline-none focus:border-white/50">
            {regions.map((r) => <option key={r.id} value={r.id}>{lang === 'hi' ? r.label_hi : r.label_en}</option>)}
          </select>
          <span className="absolute right-5 top-1/2 -translate-y-1/2 text-neutral-500 pointer-events-none">▾</span>
        </div>

        <label className="flex items-center gap-3 rounded-2xl border border-white/10 p-3.5 cursor-pointer hover:border-white/25 transition">
          <span className="text-2xl">🌾</span>
          <span className="flex-1"><span className="font-medium block">{t('pds')}</span><span className="text-xs text-neutral-500">{t('pdsSub')}</span></span>
          <input type="checkbox" className="sr-only peer" checked={pdsOn} data-testid="pds"
            onChange={(e) => { setPdsOn(e.target.checked); if (e.target.checked) setPds(pdsDefault(members.length)) }} />
          <span className="w-12 h-7 rounded-full bg-white/15 peer-checked:bg-white relative transition after:content-[''] after:absolute after:top-1 after:left-1 after:w-5 after:h-5 after:rounded-full after:bg-neutral-300 peer-checked:after:bg-black after:transition peer-checked:after:translate-x-5" />
        </label>
        {pdsOn && (
          <div className="grid grid-cols-2 gap-3 mt-3">
            {[['rice', 'pdsRice'], ['wheat', 'pdsWheat']].map(([k, l]) => (
              <label key={k} className="text-xs text-neutral-500">{t(l)}
                <input type="number" step="0.1" value={pds[k]} onChange={(e) => setPds({ ...pds, [k]: e.target.value })}
                  className="mt-1 w-full rounded-xl bg-transparent border border-white/15 px-3 py-2 text-base text-white outline-none focus:border-white/50" />
              </label>
            ))}
            <p className="col-span-2 font-mono text-[11px] text-neutral-500">{t('pdsHint')}</p>
          </div>
        )}
        {error && <div className="border border-rose-400/40 bg-rose-500/10 text-rose-200 rounded-2xl p-3 mt-4 text-sm">{t('error')}: {error}</div>}
      </Section>
    </div>
  )
}

function Label({ children }) { return <div className="font-mono text-[11px] uppercase tracking-[0.2em] text-neutral-500 mb-2.5">{children}</div> }

function Chip({ on, onClick, children }) {
  return (
    <button onClick={onClick} className={`px-3 py-1.5 rounded-full text-sm border transition ${on ? 'bg-white text-black border-white' : 'text-neutral-300 border-white/15 hover:border-white/40'}`}>{children}</button>
  )
}

function ActionBar({ t, members, budget, loading, makePlan }) {
  return (
    <div className="fixed bottom-0 inset-x-0 z-20 bg-black/85 backdrop-blur border-t border-white/10">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-3 flex items-center gap-3">
        <div className="hidden sm:block font-mono text-[13px] text-neutral-400">
          <b className="text-white font-normal">{members.length}</b> {t('people')} · <b className="text-white font-normal">₹{budget}</b>/{t('week')} ·
          <span className="text-white"> ₹{perPersonPerDay(budget, members.length)}</span> {t('perPersonDay')}
        </div>
        <button onClick={makePlan} disabled={loading} data-testid="make-plan"
          className={`${BTN} flex-1 sm:flex-none sm:ml-auto sm:px-10 font-semibold text-base py-3.5 shadow-[0_0_30px_rgba(255,255,255,.15)]`}>
          {t('makePlan')} →
        </button>
      </div>
    </div>
  )
}

function Loader({ t }) {
  const msgs = ['load1', 'load2', 'load3', 'load4']
  const [i, setI] = useState(0)
  useEffect(() => { const id = setInterval(() => setI((x) => Math.min(x + 1, msgs.length - 1)), 2500); return () => clearInterval(id) }, [])
  return (
    <div className="fixed inset-0 z-30 bg-black/85 backdrop-blur-sm flex items-center justify-center p-6" role="status">
      <div className="card rounded-3xl p-8 max-w-sm w-full text-center">
        <div className="relative mx-auto w-28 h-28 flex items-center justify-center">
          <div className="halo absolute inset-0 rounded-full blur-xl animate-pulse" />
          <div className="relative animate-spin [animation-duration:4s]"><Logo size={64} stroke={2} /></div>
        </div>
        <div className="mt-6 space-y-2.5 text-left font-mono text-[13px]">
          {msgs.map((m, k) => (
            <div key={m} className={`flex items-center gap-2.5 transition ${k <= i ? 'text-white' : 'text-neutral-600'}`}>
              <span className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] border ${k < i ? 'bg-white text-black border-white' : k === i ? 'border-white animate-pulse' : 'border-neutral-700'}`}>{k < i ? '✓' : k + 1}</span>
              {t(m)}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// ================================================================ result
function Ring({ value, total, size = 96 }) {
  const r = 40, c = 2 * Math.PI * r, f = total ? value / total : 0
  const col = f >= 1 ? '#6ee7b7' : f >= 0.7 ? '#fcd34d' : '#fda4af'
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <circle cx="50" cy="50" r={r} fill="none" stroke="#262626" strokeWidth="8" />
      <circle cx="50" cy="50" r={r} fill="none" stroke={col} strokeWidth="8" strokeLinecap="round"
        strokeDasharray={`${c * f} ${c}`} transform="rotate(-90 50 50)" />
      <text x="50" y="57" textAnchor="middle" fontSize="22" fontWeight="700" fill="#fff" fontFamily="Space Grotesk, sans-serif">{value}/{total}</text>
    </svg>
  )
}

function Result({ t, lang, result, setResult, offline, members, request, regionLabel, back }) {
  const [tab, setTab] = useState('plan')
  const [saved, setSaved] = useState(false)
  const met = result.nutrients.filter((n) => result.adequacy[n] >= 95).length
  const tone = {
    optimal: { dot: 'bg-emerald-400', text: 'text-emerald-300' },
    guidelines_relaxed: { dot: 'bg-amber-300', text: 'text-amber-300' },
    budget_limited: { dot: 'bg-rose-400', text: 'text-rose-300' },
  }[result.status] || { dot: 'bg-neutral-400', text: 'text-neutral-300' }
  const saveHousehold = async () => {
    const r = request()
    await api('/api/households', { method: 'POST', body: JSON.stringify({ label: `${lang === 'hi' ? 'परिवार' : 'Family'} (${r.members.length}) ₹${r.budget}`, ...r }) })
    setSaved(true)
  }
  return (
    <>
      <div className="flex items-center justify-between mb-6">
        <button onClick={back} className="text-neutral-400 hover:text-white flex items-center gap-1 transition">← {t('back')}</button>
        <button onClick={back} className={`${BTN_GHOST} text-sm px-4 py-2`}>{t('newPlan')}</button>
      </div>
      {offline && <div className="border border-white/15 rounded-2xl p-3 mb-3 text-sm text-neutral-300">📴 {t('offline')}</div>}

      <div className="grid lg:grid-cols-[1.4fr_1fr] gap-4 mb-5">
        <div className="card-hi rounded-3xl p-6 sm:p-7 relative overflow-hidden" data-testid="status">
          <div className="halo absolute w-72 h-72 rounded-full blur-3xl opacity-20 -right-24 -top-24" />
          <div className="relative">
            <div className="font-mono text-xs text-neutral-500">{t('yourPlan')} · {t('planFor', { n: members, region: regionLabel })}</div>
            <div className={`mt-3 flex items-start gap-2.5 text-xl sm:text-2xl font-display font-bold tracking-tight leading-snug`}>
              <span className={`mt-2.5 w-2.5 h-2.5 rounded-full shrink-0 ${tone.dot}`} />
              <span>{t('st_' + result.status)}</span>
            </div>
            {result.shortfall > 0 && <div className={`mt-3 text-sm ${tone.text} border border-white/10 rounded-xl px-3 py-2`}>{t('shortfallMsg', { amt: Math.ceil(result.shortfall) })}</div>}
            <div className="grid grid-cols-2 gap-6 mt-6">
              <div><div className="font-display text-4xl sm:text-5xl font-bold tracking-tight">₹{Math.round(result.cost)}</div><div className="font-mono text-xs text-neutral-500 mt-1">{t('perWeek')}</div></div>
              <div><div className="font-display text-4xl sm:text-5xl font-bold tracking-tight">₹{perPersonPerDay(result.cost, members)}</div><div className="font-mono text-xs text-neutral-500 mt-1">{t('perPersonDay')}</div></div>
            </div>
          </div>
        </div>
        <div className="card rounded-3xl p-6 flex items-center gap-5">
          <Ring value={met} total={result.nutrients.length} />
          <div className="text-sm">
            <div className="font-display font-bold text-lg">{t('nutrientsMet')}</div>
            <div className="mt-2 text-neutral-400" data-testid="validation">
              <b className="text-white font-medium">{t('checked')} ✓</b> {t('checkedText', { d: maxDrift(result.validation) })}
            </div>
            <div className="mt-2 font-mono text-[11px] text-neutral-500">
              {result.generator.startsWith('llm') ? t('genLLM', { p: result.generator.split(':')[1] }) : t('genTemplate')}
            </div>
          </div>
        </div>
      </div>

      <div className="py-1">
        <div className="inline-flex w-full sm:w-auto gap-1 border border-white/10 rounded-full p-1" role="tablist">
          {[['plan', t('tabPlan')], ['nutrients', t('tabNutrients')], ['shop', t('tabShop')]].map(([k, l]) => (
            <button key={k} onClick={() => setTab(k)} data-testid={`tab-${k}`} role="tab" aria-selected={tab === k}
              className={`flex-1 sm:flex-none sm:px-6 py-2 rounded-full text-sm font-medium transition ${tab === k ? 'bg-white text-black' : 'text-neutral-400 hover:text-white'}`}>
              {l}</button>
          ))}
        </div>
      </div>

      <div className="mt-4">
        {tab === 'plan' && <PlanView {...{ t, lang, result, setResult }} />}
        {tab === 'nutrients' && <NutrientView {...{ t, lang, result }} />}
        {tab === 'shop' && <ShopView {...{ t, lang, result }} />}
      </div>

      <button onClick={saveHousehold} disabled={saved} className={`${BTN_GHOST} mt-6 w-full sm:w-auto sm:px-8 py-3 disabled:opacity-60`}>
        {saved ? `✓ ${t('saved')}` : t('save')}</button>
    </>
  )
}

function PlanView({ t, lang, result, setResult }) {
  const [day, setDay] = useState(1)
  const [open, setOpen] = useState(null)
  const d = result.plan.days.find((x) => x.day === day)
  const name = (id) => (lang === 'hi' ? result.foods[id]?.name_hi : result.foods[id]?.name_en) || id
  const swap = async (meal) => {
    if (!result.plan_id) return
    const r = await api(`/api/plan/${result.plan_id}/swap`, { method: 'POST', body: JSON.stringify({ day, meal }) })
    setResult({ ...result, plan: { ...result.plan, days: r.days } })
  }
  return (
    <>
      <div className="flex gap-2 overflow-x-auto pb-4 -mx-1 px-1" data-testid="days">
        {result.plan.days.map((x) => (
          <button key={x.day} onClick={() => setDay(x.day)}
            className={`shrink-0 w-16 py-2 rounded-2xl text-center transition border ${day === x.day ? 'bg-white text-black border-white' : 'border-white/10 hover:border-white/30'}`}>
            <div className={`font-mono text-[10px] uppercase ${day === x.day ? 'text-neutral-600' : 'text-neutral-500'}`}>{t('day')}</div>
            <div className="font-display text-xl font-bold leading-tight">{x.day}</div>
          </button>
        ))}
      </div>
      <div className="grid md:grid-cols-2 gap-3">
        {MEALS.map((m) => {
          const meal = d?.meals.find((x) => x.meal === m)
          if (!meal) return null
          const key = `${day}-${m}`
          const steps = (lang === 'hi' ? (meal.recipe_hi || meal.recipe_en) : (meal.recipe_en || meal.recipe_hi)) || []
          return (
            <article key={m} className="card rounded-3xl p-5 flex flex-col hover:border-white/20 transition" data-testid="meal-card">
              <div className="flex items-start gap-3">
                <div className="w-12 h-12 shrink-0 rounded-2xl bg-white/5 border border-white/10 flex items-center justify-center text-2xl">{MEAL_ICON[m]}</div>
                <div className="flex-1 min-w-0">
                  <div className="font-mono text-[11px] uppercase tracking-[0.15em] text-neutral-500">{t(m)}</div>
                  <h3 className="font-display font-bold text-lg leading-snug mt-0.5">{lang === 'hi' ? meal.dish_hi : meal.dish_en}</h3>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5 mt-4">
                {meal.ingredients.map((i) => (
                  <span key={i.food_id} className="text-xs border border-white/10 text-neutral-300 rounded-full px-2.5 py-1">
                    {name(i.food_id)} <span className="font-mono text-white">{Math.round(i.grams)}{i.food_id === 'milk' ? 'ml' : 'g'}</span>
                  </span>
                ))}
              </div>
              {open === key && steps.length > 0 && (
                <ol className="mt-4 space-y-2 text-sm text-neutral-300">
                  {steps.map((s, k) => (
                    <li key={k} className="flex gap-2.5"><span className="w-5 h-5 shrink-0 rounded-full border border-white/30 font-mono text-[11px] flex items-center justify-center mt-0.5">{k + 1}</span>{s}</li>
                  ))}
                </ol>
              )}
              <div className="flex gap-2 mt-auto pt-4 text-sm">
                <button onClick={() => setOpen(open === key ? null : key)}
                  className={`px-3.5 py-1.5 rounded-full border transition ${open === key ? 'bg-white text-black border-white' : 'border-white/15 text-neutral-300 hover:border-white/40'}`}>{t('howToCook')}</button>
                <button onClick={() => swap(m)} data-testid="swap" className="px-3.5 py-1.5 rounded-full border border-white/15 text-neutral-300 hover:border-white/40 transition">⇄ {t('swap')}</button>
              </div>
            </article>
          )
        })}
      </div>
    </>
  )
}

function NutrientView({ t, result }) {
  return (
    <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3" data-testid="nutrients">
      {result.nutrients.map((n) => {
        const pct = result.adequacy[n]
        const c = trafficLight(pct)
        return (
          <div key={n} className="card rounded-2xl p-4">
            <div className="flex justify-between items-baseline">
              <span className="font-medium">{t(n)}</span>
              <span className={`${TL_TEXT[c]} font-display font-bold text-xl`}>{Math.round(pct)}%</span>
            </div>
            <div className="h-1.5 bg-white/10 rounded-full overflow-hidden mt-3">
              <div className={`h-full ${TL[c]} rounded-full transition-all`} style={{ width: `${Math.min(100, pct)}%` }} />
            </div>
            <div className="font-mono text-[11px] text-neutral-500 mt-2">{Math.round(result.intake[n] / 7)} / {Math.round(result.targets[n] / 7)} {result.units[n]} · {t('target')} / day</div>
          </div>
        )
      })}
    </div>
  )
}

function Donut({ parts, size = 150 }) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1
  const r = 52, c = 2 * Math.PI * r
  let acc = 0
  return (
    <svg width={size} height={size} viewBox="0 0 140 140" role="img" aria-label="cost share">
      {parts.map((p) => {
        const len = (p.value / total) * c
        const el = <circle key={p.id} cx="70" cy="70" r={r} fill="none" stroke={p.color} strokeWidth="18"
          strokeDasharray={`${Math.max(0, len - 2)} ${c}`} strokeDashoffset={-acc} transform="rotate(-90 70 70)" />
        acc += len
        return el
      })}
    </svg>
  )
}

function ShopView({ t, lang, result }) {
  const [got, setGot] = useState(() => store.get(`tw_got_${result.plan_id}`, {}))
  const toggle = (id) => { const n = { ...got, [id]: !got[id] }; setGot(n); store.set(`tw_got_${result.plan_id}`, n) }
  const share = () => window.open(`https://wa.me/?text=${encodeURIComponent(whatsappText(result, lang))}`, '_blank')
  const groups = useMemo(() => BUCKETS.map((b) => {
    const rows = result.shopping_list.filter((r) => BUCKET_OF[r.group] === b.id)
    return { ...b, rows, value: rows.reduce((a, r) => a + r.cost, 0) }
  }).filter((g) => g.rows.length), [result])
  const nGot = result.shopping_list.filter((r) => got[r.food_id]).length
  return (
    <div className="grid lg:grid-cols-[1fr_1.4fr] gap-4 items-start" data-testid="shop">
      <div className="card rounded-3xl p-6">
        <h3 className="font-display font-bold text-lg mb-4">{t('moneyGoes')}</h3>
        <div className="flex items-center gap-5">
          <div className="relative shrink-0">
            <Donut parts={groups} />
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <div className="font-display text-xl font-bold">₹{Math.round(result.cost)}</div>
              <div className="font-mono text-[10px] text-neutral-500">{t('perWeek')}</div>
            </div>
          </div>
          <ul className="space-y-2 text-sm flex-1 min-w-0">
            {groups.map((g) => (
              <li key={g.id} className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: g.color }} />
                <span className="flex-1 text-neutral-300 truncate">{t('g_' + g.id)}</span>
                <span className="font-mono text-white">{Math.round((100 * g.value) / (result.cost || 1))}%</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="flex gap-2 mt-6">
          <button onClick={share} className={`${BTN} flex-1 py-2.5 text-sm`}>{t('share')}</button>
          <button onClick={() => window.print()} className={`${BTN_GHOST} flex-1 py-2.5 text-sm`}>{t('print')}</button>
        </div>
      </div>

      <div className="card rounded-3xl p-6">
        <div className="flex items-baseline justify-between mb-1">
          <h3 className="font-display font-bold text-lg">{t('tabShop')}</h3>
          <span className="font-mono text-xs text-neutral-500">{nGot}/{result.shopping_list.length} {t('bought')}</span>
        </div>
        <p className="text-xs text-neutral-500 mb-4">{t('tickHint')}</p>
        {groups.map((g) => (
          <div key={g.id} className="mb-4">
            <div className="font-mono text-[11px] uppercase tracking-[0.15em] text-neutral-500 mb-1 flex items-center gap-2">
              <span className="w-2 h-2 rounded-full" style={{ background: g.color }} />{t('g_' + g.id)}</div>
            <ul className="divide-y divide-white/5">
              {g.rows.map((r) => (
                <li key={r.food_id}>
                  <label className="flex items-center gap-3 py-2.5 cursor-pointer">
                    <input type="checkbox" checked={!!got[r.food_id]} onChange={() => toggle(r.food_id)} className="w-4 h-4 accent-white" />
                    <span className={`flex-1 ${got[r.food_id] ? 'line-through text-neutral-600' : 'text-neutral-200'}`}>
                      {lang === 'hi' ? r.name_hi : r.name_en}
                      {r.pds_kg > 0 && <span className="ml-1.5 font-mono text-[10px] border border-white/20 text-neutral-300 rounded-full px-2 py-0.5">+{r.pds_kg} kg {t('freePds')}</span>}
                    </span>
                    <span className="font-mono text-xs text-neutral-500 w-20 text-right">{r.quantity > 0 ? fmtQty(r, lang) : '—'}</span>
                    <span className="font-mono text-sm w-14 text-right">₹{Math.round(r.cost)}</span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <div className="flex justify-between items-center border-t border-white/15 pt-4 mt-2">
          <span className="font-medium">{t('total')}</span>
          <span className="font-display text-2xl font-bold">₹{Math.round(result.cost)}</span>
        </div>
      </div>
    </div>
  )
}

// ================================================================ counsellor
function Counsellor({ t, lang, onOpen, regionLabel }) {
  const [list, setList] = useState(null)
  const load = () => api('/api/households').then(setList).catch(() => setList([]))
  useEffect(() => { load() }, [])
  const open = async (id) => onOpen(await api(`/api/households/${id}`))
  const del = async (id) => { await api(`/api/households/${id}`, { method: 'DELETE' }); load() }
  return (
    <section className="card rounded-3xl p-6 sm:p-8">
      <div className="font-mono text-xs text-neutral-500 mb-2">{t('counsellor')}</div>
      <h2 className="font-display font-bold text-3xl tracking-tight mb-6">{t('households')}</h2>
      {list === null ? <p className="text-neutral-500">…</p> : list.length === 0 ? (
        <div className="text-center py-12 text-neutral-500"><div className="text-4xl mb-3">🏠</div>{t('noHouseholds')}</div>
      ) : (
        <ul className="grid sm:grid-cols-2 gap-3" data-testid="households">
          {list.map((h) => (
            <li key={h.id} className="rounded-2xl border border-white/10 p-4 flex items-center gap-3 hover:border-white/25 transition">
              <div className="w-11 h-11 rounded-2xl bg-white/5 border border-white/10 flex items-center justify-center text-xl">🏡</div>
              <div className="flex-1 min-w-0">
                <div className="font-medium truncate">{h.label}</div>
                <div className="font-mono text-[11px] text-neutral-500">{h.n_members} {t('members')} · ₹{h.weekly_budget} · {t(h.diet)} · {regionLabel(h.region_id)}</div>
              </div>
              <button onClick={() => open(h.id)} className={`${BTN} text-sm px-4 py-1.5`}>{t('open')}</button>
              <button onClick={() => del(h.id)} className="text-sm w-8 h-8 rounded-full text-neutral-500 hover:bg-white/10 hover:text-white" aria-label={t('del')}>✕</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
