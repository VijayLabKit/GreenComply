import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus, Trash2, RotateCcw, Loader2, ShieldCheck, AlertTriangle, Calculator, Info } from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import { SectionCard, Button, Skeleton, ErrorState } from '../components/ui'
import api from '../lib/api'

const QUALITIES = ['measured', 'invoiced', 'estimated']
const QUALITY_RANK = { measured: 0, invoiced: 1, estimated: 2 }

/** Collapse the monthly ledger into one editable line per facility + activity. */
function aggregate(ledgerEntries) {
  const map = new Map()
  for (const e of ledgerEntries) {
    const key = `${e.facility}||${e.factor}||${e.category}`
    const cur = map.get(key)
    if (cur) {
      cur.quantity += Number(e.quantity) || 0
      if (QUALITY_RANK[e.quality] > QUALITY_RANK[cur.quality]) cur.quality = e.quality
    } else {
      map.set(key, {
        facility: e.facility,
        factor: e.factor,
        category: e.category,
        quantity: Number(e.quantity) || 0,
        quality: e.quality,
      })
    }
  }
  return [...map.values()]
}

function ScopeBar({ label, value, total, color }) {
  const pct = total ? Math.round((value / total) * 100) : 0
  return (
    <div>
      <div className="flex items-center justify-between text-xs mb-1.5">
        <span className="text-ink-soft">{label}</span>
        <span className="font-medium text-ink">
          {Number(value).toLocaleString()} t · {pct}%
        </span>
      </div>
      <div className="progress-track">
        <div className="h-full rounded-full" style={{ width: `${pct}%`, background: color }} />
      </div>
    </div>
  )
}

function Stat({ label, value, note, tone = '' }) {
  return (
    <div className="rounded-xl px-3.5 py-3" style={{ background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.07)' }}>
      <p className="text-xs text-ink-soft">{label}</p>
      <p className={`text-lg font-semibold mt-0.5 ${tone || 'text-ink'}`}>{value}</p>
      {note && <p className="text-xs text-ink-soft mt-0.5 leading-snug">{note}</p>}
    </div>
  )
}

export default function CarbonEngine() {
  const [catalogue, setCatalogue] = useState(null)
  const [entries, setEntries] = useState(null)
  const [outputTonnes, setOutputTonnes] = useState('')
  const [marketFactor, setMarketFactor] = useState('')
  const [seed, setSeed] = useState(null)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [calculating, setCalculating] = useState(false)
  const [calcError, setCalcError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [ledger, cat] = await Promise.all([
        api.get('/api/engine/ledger'),
        api.get('/api/engine/catalogue'),
      ])
      const lines = aggregate(ledger.data.entries ?? [])
      setCatalogue(cat.data)
      setSeed({ entries: lines, outputTonnes: ledger.data.outputTonnes ?? '' })
      setEntries(lines)
      setOutputTonnes(String(ledger.data.outputTonnes ?? ''))
      setResult(ledger.data.result ?? null)
    } catch (e) {
      setLoadError(e?.response?.data?.detail || e?.message || 'Could not reach the calculation engine')
    }
    setLoading(false)
  }, [])

  useEffect(() => { load() }, [load])

  const run = useCallback(async () => {
    if (!entries) return
    setCalculating(true)
    setCalcError(null)
    try {
      const payload = {
        entries: entries.map((e) => ({
          facility: e.facility,
          factor: e.factor,
          category: e.category,
          quantity: Number(e.quantity) || 0,
          quality: e.quality,
        })),
        outputTonnes: Number(outputTonnes) || null,
        marketBasedGridFactor: Number(marketFactor) || null,
      }
      const { data } = await api.post('/api/engine/calculate', payload)
      setResult(data)
    } catch (e) {
      setCalcError(e?.response?.data?.detail || e?.message || 'Calculation failed')
    }
    setCalculating(false)
  }, [entries, outputTonnes, marketFactor])

  // Recompute as the ledger is edited (debounced so typing a number doesn't
  // fire a request per keystroke).
  useEffect(() => {
    if (!entries) return
    const timer = setTimeout(() => { run() }, 450)
    return () => clearTimeout(timer)
  }, [entries, outputTonnes, marketFactor, run])

  const factorById = useMemo(
    () => Object.fromEntries((catalogue?.factors ?? []).map((f) => [f.id, f])),
    [catalogue],
  )

  const usedFactors = useMemo(() => {
    const ids = new Set((entries ?? []).map((e) => e.factor))
    return (catalogue?.factors ?? []).filter((f) => ids.has(f.id))
  }, [entries, catalogue])

  const update = (index, patch) =>
    setEntries((prev) => prev.map((e, i) => (i === index ? { ...e, ...patch } : e)))

  const addLine = () => {
    const first = catalogue?.factors?.[0]
    setEntries((prev) => [
      ...(prev ?? []),
      {
        facility: prev?.[0]?.facility ?? 'Siliguri Plant A',
        factor: first?.id ?? 'grid_india',
        category: first?.label ?? 'Purchased electricity',
        quantity: 0,
        quality: 'invoiced',
      },
    ])
  }

  const reset = () => {
    if (!seed) return
    setEntries(seed.entries)
    setOutputTonnes(String(seed.outputTonnes ?? ''))
    setMarketFactor('')
  }

  const totals = result?.totals ?? null
  const quality = result?.dataQuality
  const uncertainty = result?.uncertainty

  if (loading) {
    return (
      <DashboardLayout title="Carbon Engine" subtitle="Activity data → audited scope 1, 2 and 3 emissions">
        <div className="grid lg:grid-cols-5 gap-6">
          <div className="card p-5 space-y-3 lg:col-span-3">
            <Skeleton className="h-3 w-40" />
            {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}
          </div>
          <div className="card p-5 space-y-3 lg:col-span-2">
            <Skeleton className="h-3 w-32" />
            <Skeleton className="h-10 w-40" />
            <Skeleton className="h-24 w-full" />
          </div>
        </div>
      </DashboardLayout>
    )
  }

  if (loadError) {
    return (
      <DashboardLayout title="Carbon Engine" subtitle="Activity data → audited scope 1, 2 and 3 emissions">
        <ErrorState message={loadError} onRetry={load} />
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout
      title="Carbon Engine"
      subtitle="Every figure is activity data × a published emission factor — edit a quantity and watch it recompute"
    >
      <div className="grid lg:grid-cols-5 gap-6">
        {/* ── Ledger editor ─────────────────────────────────────────── */}
        <SectionCard
          title="Activity ledger"
          subtitle={`${entries?.length ?? 0} lines · 12 months of operational data`}
          className="lg:col-span-3"
          action={
            <div className="flex items-center gap-2">
              <Button variant="ghost" onClick={reset}>
                <RotateCcw size={14} /> Reset
              </Button>
              <Button variant="secondary" onClick={run} disabled={calculating}>
                {calculating ? <Loader2 size={14} className="animate-spin" /> : <Calculator size={14} />}
                {calculating ? 'Calculating…' : 'Recalculate'}
              </Button>
            </div>
          }
        >
          <div className="overflow-x-auto -mx-5">
            <table className="w-full text-sm min-w-[660px]">
              <thead className="text-xs text-ink-soft" style={{ borderBottom: '1px solid rgba(255,255,255,0.07)' }}>
                <tr>
                  <th className="font-medium text-left px-5 py-2.5">Facility</th>
                  <th className="font-medium text-left px-2 py-2.5">Activity / factor</th>
                  <th className="font-medium text-right px-2 py-2.5">Quantity</th>
                  <th className="font-medium text-left px-2 py-2.5">Data</th>
                  <th className="px-5 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {(entries ?? []).map((line, i) => {
                  const factor = factorById[line.factor]
                  return (
                    <tr key={`${line.facility}-${line.factor}-${i}`} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                      <td className="px-5 py-2">
                        <input
                          value={line.facility}
                          onChange={(e) => update(i, { facility: e.target.value })}
                          className="input-dark !py-1.5 !px-2 text-xs"
                          aria-label="Facility"
                        />
                      </td>
                      <td className="px-2 py-2">
                        <select
                          value={line.factor}
                          onChange={(e) => {
                            const next = factorById[e.target.value]
                            update(i, { factor: e.target.value, category: next?.label ?? line.category })
                          }}
                          className="input-dark !py-1.5 !px-2 text-xs"
                          aria-label="Emission factor"
                        >
                          {(catalogue?.factors ?? []).map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-2 py-2 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          <input
                            type="number"
                            min="0"
                            step="any"
                            value={line.quantity}
                            onChange={(e) => update(i, { quantity: e.target.value })}
                            className="input-dark !py-1.5 !px-2 text-xs text-right w-28"
                            aria-label="Quantity"
                          />
                          <span className="text-xs text-ink-soft w-14 text-left">{factor?.unit ?? ''}</span>
                        </div>
                      </td>
                      <td className="px-2 py-2">
                        <select
                          value={line.quality}
                          onChange={(e) => update(i, { quality: e.target.value })}
                          className="input-dark !py-1.5 !px-2 text-xs"
                          aria-label="Data quality"
                        >
                          {QUALITIES.map((q) => <option key={q} value={q}>{q}</option>)}
                        </select>
                      </td>
                      <td className="px-5 py-2 text-right">
                        <button
                          onClick={() => setEntries((prev) => prev.filter((_, idx) => idx !== i))}
                          className="text-ink-soft hover:text-danger transition-colors p-1"
                          title="Remove line"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center gap-3 mt-4">
            <Button variant="secondary" onClick={addLine}>
              <Plus size={14} /> Add line
            </Button>
            <div className="flex items-end gap-3 ml-auto">
              <div>
                <label className="text-xs font-medium text-ink-soft block mb-1">Output (tonnes)</label>
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={outputTonnes}
                  onChange={(e) => setOutputTonnes(e.target.value)}
                  className="input-dark !py-1.5 text-xs w-28"
                  placeholder="4200"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-ink-soft block mb-1">Market-based grid (kgCO₂e/kWh)</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={marketFactor}
                  onChange={(e) => setMarketFactor(e.target.value)}
                  className="input-dark !py-1.5 text-xs w-28"
                  placeholder="e.g. 0.35"
                />
              </div>
            </div>
          </div>
          {calcError && (
            <p className="mt-3 text-sm text-danger px-3 py-2 rounded-lg" style={{ background: 'rgba(239,83,80,0.08)', border: '1px solid rgba(239,83,80,0.25)' }}>
              {calcError}
            </p>
          )}
        </SectionCard>

        {/* ── Computed result ───────────────────────────────────────── */}
        <div className="lg:col-span-2 space-y-6">
          <SectionCard
            title="Computed footprint"
            subtitle={result ? `scope 1 + 2 + 3 · ${result.facts?.engine ?? ''}` : 'Waiting for the engine'}
          >
            {!totals ? (
              <p className="text-sm text-ink-soft">No emissions calculated yet — add a line with a quantity.</p>
            ) : (
              <>
                <div className="flex items-end gap-2">
                  <p className="text-3xl font-semibold text-ink">{Number(totals.total).toLocaleString()}</p>
                  <p className="text-sm text-ink-soft mb-1">tCO₂e</p>
                  {calculating && <Loader2 size={14} className="animate-spin text-ink-soft mb-2" />}
                </div>
                <p className="text-xs text-ink-soft mt-1">
                  {uncertainty ? `± ${uncertainty.pct}% (${Number(uncertainty.low).toLocaleString()}–${Number(uncertainty.high).toLocaleString()} t)` : ''}
                </p>

                <div className="space-y-3 mt-4">
                  <ScopeBar label="Scope 1 — direct" value={totals.scope1} total={totals.total} color="#4CAF50" />
                  <ScopeBar label="Scope 2 — purchased energy" value={totals.scope2} total={totals.total} color="#66BB6A" />
                  <ScopeBar label="Scope 3 — value chain" value={totals.scope3} total={totals.total} color="#A5D6A7" />
                </div>

                <div className="grid grid-cols-2 gap-2.5 mt-4">
                  <Stat
                    label="Emissions intensity"
                    value={result.intensity?.tco2ePerTonne != null ? `${result.intensity.tco2ePerTonne} t/t` : '—'}
                    note={result.intensity?.outputTonnes ? `on ${Number(result.intensity.outputTonnes).toLocaleString()} t output` : 'set an output volume'}
                  />
                  <Stat
                    label="Data quality"
                    value={quality ? `${quality.grade} · ${quality.score}` : '—'}
                    note={quality?.label}
                    tone={quality?.grade === 'A' ? 'text-forest-500' : quality?.grade === 'B' ? 'text-amber' : 'text-danger'}
                  />
                  <Stat
                    label="Scope 2 (market-based)"
                    value={`${Number(totals.totalMarketBased).toLocaleString()} t`}
                    note={totals.scope2MarketBased ? `location ${Number(totals.scope2).toLocaleString()} t · market ${Number(totals.scope2MarketBased).toLocaleString()} t` : 'enter a market-based grid factor for dual reporting'}
                  />
                  <Stat
                    label="Estimated data"
                    value={`${quality?.estimatedSharePct ?? 0}%`}
                    note="share of emissions resting on estimated quantities"
                    tone={(quality?.estimatedSharePct ?? 0) > 15 ? 'text-danger' : ''}
                  />
                </div>

                {(result.warnings ?? []).length > 0 && (
                  <div className="mt-4 space-y-2">
                    {result.warnings.map((w) => (
                      <p key={w} className="flex items-start gap-2 text-xs text-amber leading-snug">
                        <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {w}
                      </p>
                    ))}
                  </div>
                )}

                {result.audit && (
                  <div className="mt-4 rounded-xl px-3.5 py-3" style={{ background: 'rgba(76,175,80,0.06)', border: '1px solid rgba(76,175,80,0.18)' }}>
                    <p className="flex items-center gap-1.5 text-xs font-medium text-forest-500">
                      <ShieldCheck size={13} /> Tamper-evident audit hash
                    </p>
                    <p className="text-[11px] text-ink-soft mt-1 break-all font-mono">{result.audit.sha256}</p>
                    <p className="text-[11px] text-ink-soft mt-1">{result.audit.generated_at} · {result.audit.engine}</p>
                  </div>
                )}
              </>
            )}
          </SectionCard>

          <SectionCard title="Facility split" subtitle="tCO₂e by site, current selection">
            {!result?.facilities?.length ? (
              <p className="text-sm text-ink-soft">No facility data.</p>
            ) : (
              <div className="space-y-2.5">
                {result.facilities.map((f) => (
                  <div key={f.facility} className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-ink-soft truncate">{f.facility}</span>
                    <span className="font-medium text-ink shrink-0">{Number(f.total).toLocaleString()} t</span>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      </div>

      {/* ── Factor provenance ─────────────────────────────────────── */}
      <SectionCard title="Emission factor provenance" subtitle="What each line was multiplied by, and where that factor comes from">
        <div className="overflow-x-auto -mx-5">
          <table className="w-full text-sm min-w-[720px]">
            <thead className="text-xs text-ink-soft" style={{ borderBottom: '1px solid rgba(255,255,255,0.07)' }}>
              <tr>
                <th className="font-medium text-left px-5 py-2.5">Activity</th>
                <th className="font-medium text-right px-3 py-2.5">Factor</th>
                <th className="font-medium text-left px-3 py-2.5">Scope</th>
                <th className="font-medium text-right px-3 py-2.5">Uncertainty</th>
                <th className="font-medium text-left px-5 py-2.5">Source</th>
              </tr>
            </thead>
            <tbody>
              {usedFactors.map((f) => (
                <tr key={f.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                  <td className="px-5 py-2.5 text-ink">{f.label}</td>
                  <td className="px-3 py-2.5 text-right text-ink-soft">{f.factor} kgCO₂e / {f.unit}</td>
                  <td className="px-3 py-2.5 text-ink-soft">{f.scope}</td>
                  <td className="px-3 py-2.5 text-right text-ink-soft">± {f.uncertainty_pct}%</td>
                  <td className="px-5 py-2.5 text-xs text-ink-soft">{f.source} · {f.reference_year}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      <SectionCard title="How the numbers are made" subtitle="Method, standards and limits — stated, not implied">
        <div className="grid sm:grid-cols-2 gap-4 text-sm text-ink-soft leading-relaxed">
          <div className="space-y-2">
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              Emissions = quantity × emission factor ÷ 1000, classified into scope 1 (direct combustion), scope 2 (purchased energy) and scope 3 (value chain) per the GHG Protocol Corporate Standard.
            </p>
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              CH₄ and N₂O are normalised with IPCC AR6 100-year global warming potentials (CH₄ {catalogue?.gwp100?.ch4}, N₂O {catalogue?.gwp100?.n2o}).
            </p>
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              Uncertainty is propagated as the quadrature sum of each line's factor and activity-data uncertainty, so it shrinks as you replace estimates with metered readings.
            </p>
          </div>
          <div className="space-y-2">
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              Data quality is emission-weighted: 60% factor provenance confidence plus 40% activity data quality (measured &gt; invoiced &gt; estimated).
            </p>
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              Scope 2 is reported twice — location-based and market-based — as GHG Protocol requires once contractual instruments are used.
            </p>
            <p className="flex items-start gap-2">
              <Info size={14} className="mt-0.5 text-forest-500 shrink-0" />
              The audit hash is SHA-256 over the canonical inputs and outputs, so a filed report can be re-derived and checked for edits.
            </p>
          </div>
        </div>
      </SectionCard>
    </DashboardLayout>
  )
}
