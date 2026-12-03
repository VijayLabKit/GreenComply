import { useEffect, useMemo, useState } from 'react'
import { FileDown, RefreshCw, Loader2, ShieldCheck, Info } from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import { SectionCard, StatusBadge, Button, Skeleton, ErrorState, FallbackBanner } from '../components/ui'
import { useToast } from '../components/Toast'
import { cbamShipments as mockShipments } from '../data/mockData'
import { useApi, downloadFile } from '../hooks/useApi'
import api from '../lib/api'

const defaultEtsPrice = 82.4

function csvEscape(value) {
  const text = value == null ? '' : String(value)
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export default function CBAMReport() {
  const toast = useToast()
  const { data, loading, error, usingFallback, retry } = useApi('/api/reports/cbam', { fallback: mockShipments })
  const [generating, setGenerating] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [etsPrice, setEtsPrice] = useState(String(defaultEtsPrice))
  const [year, setYear] = useState(2026)
  const [declaration, setDeclaration] = useState(null)
  const [declaring, setDeclaring] = useState(false)

  const shipments = useMemo(() => (data ?? []).map((s) => ({
    id:                s.id ?? s.shipment_ref,
    product:           s.product,
    tonnes:            s.tonnes,
    emissionsPerTonne: s.emissionsPerTonne ?? s.emissions_per_tonne,
    benchmark:         s.benchmark ?? 'steel_crude',
    carbonCost:        s.certificateCost ?? s.carbonCost ?? s.carbon_cost ?? 0,
    fullCost:          s.costAtFullPhase ?? s.certificateCostFull ?? 0,
    status:            s.status,
    declarationDue:    s.declarationDue ?? s.declaration_due,
  })), [data])

  // The certificate obligation is recomputed by the engine whenever the price
  // or the year changes — it is never read from a stored total.
  useEffect(() => {
    let alive = true
    const price = Number(etsPrice)
    if (!Number.isFinite(price) || price < 0 || shipments.length === 0) return
    setDeclaring(true)
    const timer = setTimeout(() => {
      api.post('/api/engine/cbam', {
        shipments: shipments.map((s) => ({
          id: s.id,
          product: s.product,
          tonnes: s.tonnes,
          embedded: s.emissionsPerTonne,
          benchmark: s.benchmark,
          status: s.status,
          declarationDue: s.declarationDue,
        })),
        etsPrice: price,
        year,
      })
        .then((r) => { if (alive) setDeclaration(r.data) })
        .catch(() => { if (alive) setDeclaration(null) })
        .finally(() => { if (alive) setDeclaring(false) })
    }, 350)
    return () => { alive = false; clearTimeout(timer) }
  }, [etsPrice, year, shipments])

  const generate = async () => {
    setGenerating(true)
    try {
      await api.post('/api/reports/cbam/generate')
      toast.success('CBAM declaration regenerated from the shipment ledger.')
      retry()
    } catch {
      toast.error('Could not regenerate the declaration — please try again.')
    }
    setGenerating(false)
  }

  const exportDeclaration = async () => {
    setExporting(true)
    try {
      const filename = await downloadFile('/api/reports/cbam/export', 'CBAM_Declaration_Q3_2026.csv')
      toast.success(`Export ready — ${filename}`)
    } catch {
      toast.error('Export failed — please try again.')
    }
    setExporting(false)
  }

  const exportComputed = () => {
    if (!declaration) return
    const rows = [
      ['shipment_id', 'product', 'net_mass_tonnes', 'embedded_tco2e_per_tonne', 'benchmark',
        'certificate_share_pct', 'chargeable_tonnes', 'certificate_cost_eur', 'cost_at_full_phase_eur'],
      ...declaration.shipments.map((s) => [
        s.id, s.product, s.tonnes, s.embeddedPerTonne, s.benchmark,
        s.certificateSharePct, s.chargeableTonnes, s.cost, s.costAtFullPhase,
      ]),
      [],
      ['TOTAL', '', declaration.totals.tonnes, declaration.totals.effectivePerTonne, '',
        declaration.certificateSharePct, declaration.totals.chargeableTonnes,
        declaration.totals.cost, declaration.totals.costAtFullPhase],
      [],
      ['ets_price_eur_per_t', declaration.etsPrice],
      ['year', declaration.year],
      ['audit_hash', declaration.audit?.sha256 ?? ''],
    ]
    const csv = rows.map((r) => r.map(csvEscape).join(',')).join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `CBAM_Computed_Declaration_${declaration.year}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast.success(`Computed declaration exported for ${declaration.year}.`)
  }

  if (loading) {
    return (
      <DashboardLayout title="CBAM Report" subtitle="EU Carbon Border Adjustment Mechanism declarations">
        <div className="grid sm:grid-cols-3 gap-4">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="card p-5 space-y-3"><Skeleton className="h-3 w-28" /><Skeleton className="h-8 w-32" /></div>
          ))}
        </div>
        <div className="card p-5 space-y-2">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
        </div>
      </DashboardLayout>
    )
  }

  const totalCost    = shipments.reduce((s, r) => s + Number(r.carbonCost ?? 0), 0)
  const totalTonnes  = shipments.reduce((s, r) => s + Number(r.tonnes ?? 0), 0)
  const overdueCount = shipments.filter((s) => s.status === 'Overdue').length

  return (
    <DashboardLayout title="CBAM Report" subtitle="EU Carbon Border Adjustment Mechanism declarations">
      {usingFallback && <FallbackBanner />}
      {error && !usingFallback && <ErrorState message={error} onRetry={retry} />}

      {/* Summary KPIs */}
      <div className="grid sm:grid-cols-3 gap-4">
        {[
          ['Total product volume',   `${totalTonnes.toLocaleString()} t`],
          ['Certificate cost (2026)', `€${Math.round(totalCost).toLocaleString()}`],
          ['At full phase (2034)',   `€${Math.round(shipments.reduce((s, r) => s + Number(r.fullCost ?? 0), 0)).toLocaleString()}`],
        ].map(([label, value]) => (
          <SectionCard key={label}>
            <p className="text-sm text-ink-soft">{label}</p>
            <p className="text-2xl font-semibold text-ink mt-1">{value}</p>
          </SectionCard>
        ))}
      </div>

      {overdueCount > 0 && (
        <div
          className="flex items-center gap-2 rounded-xl px-4 py-3 text-sm animate-fade-in"
          style={{ background: 'rgba(239,83,80,0.07)', border: '1px solid rgba(239,83,80,0.25)', color: '#EF5350' }}
        >
          ⚠ {overdueCount} declaration{overdueCount > 1 ? 's are' : ' is'} past the quarterly deadline — export and submit as soon as possible to limit penalties.
        </div>
      )}

      {/* Computed certificate obligation */}
      <SectionCard
        title="Certificate obligation"
        subtitle="Computed live from embedded emissions and the free-allocation phase-down"
        action={
          <div className="flex items-end gap-2">
            <div>
              <label className="text-xs font-medium text-ink-soft block mb-1">ETS price (€/tCO₂e)</label>
              <input
                type="number"
                min="0"
                step="0.1"
                value={etsPrice}
                onChange={(e) => setEtsPrice(e.target.value)}
                className="input-dark !py-1.5 text-xs w-24"
                aria-label="EU ETS price"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-ink-soft block mb-1">Year</label>
              <select
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
                className="input-dark !py-1.5 text-xs w-24"
                aria-label="Declaration year"
              >
                {[2025, 2026, 2027, 2028, 2030, 2032, 2034].map((y) => (
                  <option key={y} value={y}>{y}</option>
                ))}
              </select>
            </div>
            <Button variant="secondary" onClick={exportComputed} disabled={!declaration}>
              <FileDown size={14} /> Export computed
            </Button>
          </div>
        }
      >
        {!declaration ? (
          <p className="text-sm text-ink-soft">
            {declaring ? 'Computing the certificate obligation…' : 'Enter an ETS price to compute the obligation.'}
          </p>
        ) : (
          <>
            <div className="grid sm:grid-cols-4 gap-3">
              {[
                ['Certificate share', `${declaration.certificateSharePct}%`, `free-allocation phase-down in ${declaration.year}`],
                ['Chargeable emissions', `${Number(declaration.totals.chargeableTonnes).toLocaleString()} t`, 'embedded emissions × certificate share'],
                ['Cost due', `€${Math.round(declaration.totals.cost).toLocaleString()}`, `${declaration.phase} period`],
                ['At full phase (2034)', `€${Math.round(declaration.totals.costAtFullPhase).toLocaleString()}`, 'if free allocation reached zero today'],
              ].map(([label, value, note]) => (
                <div key={label} className="rounded-xl px-3.5 py-3" style={{ background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.07)' }}>
                  <p className="text-xs text-ink-soft">{label}</p>
                  <p className="text-lg font-semibold text-ink mt-0.5">{value}</p>
                  <p className="text-xs text-ink-soft mt-0.5 leading-snug">{note}</p>
                </div>
              ))}
            </div>

            <div className="overflow-x-auto -mx-5 mt-4">
              <table className="w-full text-sm min-w-[760px]">
                <thead className="text-xs text-ink-soft" style={{ borderBottom: '1px solid rgba(255,255,255,0.07)' }}>
                  <tr>
                    {['Shipment', 'Tonnes', 'Embedded tCO₂e/t', 'Benchmark', 'vs benchmark', 'Chargeable t', 'Cost (€)'].map((h, i) => (
                      <th key={h} className={`font-medium px-3 py-2.5 ${i === 0 ? 'text-left px-5' : i >= 1 ? 'text-right' : 'text-left'}`}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {declaration.shipments.map((s) => (
                    <tr key={s.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                      <td className="px-5 py-2.5">
                        <p className="font-medium text-ink">{s.id}</p>
                        <p className="text-xs text-ink-soft">{s.product}</p>
                      </td>
                      <td className="px-3 py-2.5 text-right text-ink-soft">{s.tonnes}</td>
                      <td className="px-3 py-2.5 text-right text-ink">{s.embeddedPerTonne}</td>
                      <td className="px-3 py-2.5 text-right text-ink-soft">{s.benchmark}</td>
                      <td className={`px-3 py-2.5 text-right font-medium ${(s.vsBenchmarkPct ?? 0) > 0 ? 'text-danger' : 'text-forest-500'}`}>
                        {s.vsBenchmarkPct == null ? '—' : `${s.vsBenchmarkPct > 0 ? '+' : ''}${s.vsBenchmarkPct}%`}
                      </td>
                      <td className="px-3 py-2.5 text-right text-ink-soft">{s.chargeableTonnes}</td>
                      <td className="px-3 py-2.5 text-right font-medium text-ink">€{Math.round(s.cost).toLocaleString()}</td>
                    </tr>
                  ))}
                  <tr>
                    <td className="px-5 py-2.5 font-medium text-ink">Total</td>
                    <td className="px-3 py-2.5 text-right font-medium text-ink">{declaration.totals.tonnes}</td>
                    <td className="px-3 py-2.5 text-right text-ink-soft">{declaration.totals.effectivePerTonne}</td>
                    <td />
                    <td />
                    <td className="px-3 py-2.5 text-right font-medium text-ink">{declaration.totals.chargeableTonnes}</td>
                    <td className="px-3 py-2.5 text-right font-semibold text-ink">€{Math.round(declaration.totals.cost).toLocaleString()}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="grid sm:grid-cols-2 gap-4 mt-4">
              <div className="space-y-1.5">
                {(declaration.notes ?? []).map((n) => (
                  <p key={n} className="flex items-start gap-2 text-xs text-ink-soft leading-snug">
                    <Info size={12} className="mt-0.5 text-forest-500 shrink-0" /> {n}
                  </p>
                ))}
              </div>
              <div className="rounded-xl px-3.5 py-3" style={{ background: 'rgba(76,175,80,0.06)', border: '1px solid rgba(76,175,80,0.18)' }}>
                <p className="flex items-center gap-1.5 text-xs font-medium text-forest-500">
                  <ShieldCheck size={13} /> Audit hash
                </p>
                <p className="text-[11px] text-ink-soft mt-1 break-all font-mono">{declaration.audit?.sha256}</p>
                <p className="text-[11px] text-ink-soft mt-1">
                  {declaring ? 'Recomputing…' : `${declaration.audit?.generated_at} · ${declaration.audit?.engine}`}
                </p>
              </div>
            </div>

            <div className="mt-4">
              <p className="text-xs font-medium text-ink-soft mb-2">Free-allocation phase-down — the EU regulatory cliff</p>
              <div className="flex items-end gap-1.5 h-24">
                {(declaration.schedule ?? []).map((s) => (
                  <div key={s.year} className="flex-1 flex flex-col items-center justify-end gap-1">
                    <div
                      className="w-full rounded-t"
                      style={{
                        height: `${Math.max(4, s.certificateSharePct)}%`,
                        background: s.year === declaration.year ? '#4CAF50' : 'rgba(76,175,80,0.28)',
                      }}
                      title={`${s.year}: ${s.certificateSharePct}%`}
                    />
                    <span className="text-[10px] text-ink-soft">{String(s.year).slice(2)}</span>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </SectionCard>

      {/* Shipments table */}
      <SectionCard
        title="Shipment declarations"
        subtitle="Embedded emissions calculated per tonne, by product"
        action={
          <div className="flex gap-2">
            <Button variant="secondary" onClick={generate} disabled={generating}>
              {generating ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
              {generating ? 'Generating…' : 'Re-generate'}
            </Button>
            <Button onClick={exportDeclaration} disabled={exporting}>
              {exporting ? <Loader2 size={15} className="animate-spin" /> : <FileDown size={15} />}
              {exporting ? 'Exporting…' : 'Export CSV'}
            </Button>
          </div>
        }
      >
        <div className="overflow-x-auto -mx-5">
          <table className="w-full text-sm min-w-[720px]">
            <thead
              className="text-xs text-ink-soft"
              style={{ borderBottom: '1px solid rgba(255,255,255,0.07)' }}
            >
              <tr>
                {['Shipment ID', 'Product', 'Tonnes', 'tCO₂e / tonne', 'Certificate cost (€)', 'Due', 'Status'].map((h, i) => (
                  <th key={h} className={`font-medium px-5 py-3 ${i >= 2 && i <= 4 ? 'text-right' : 'text-left'} last:text-left`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shipments.map((r) => (
                <tr key={r.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                  <td className="px-5 py-3 font-medium text-ink">{r.id}</td>
                  <td className="px-5 py-3 text-ink-soft">{r.product}</td>
                  <td className="px-5 py-3 text-right text-ink">{Number(r.tonnes).toLocaleString()}</td>
                  <td className="px-5 py-3 text-right text-ink">{r.emissionsPerTonne}</td>
                  <td className="px-5 py-3 text-right font-medium text-ink">€{Math.round(Number(r.carbonCost) || 0).toLocaleString()}</td>
                  <td className="px-5 py-3 text-ink-soft text-xs">{r.declarationDue ?? '—'}</td>
                  <td className="px-5 py-3"><StatusBadge status={r.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      {/* Checklist */}
      <SectionCard title="Declaration checklist" subtitle="Required for EU customs submission">
        <ul className="space-y-2.5">
          {[
            'Installation-level emissions data verified',
            'Default emission values applied where actuals unavailable',
            'Importer EORI number linked',
            'Quarterly declaration deadline tracked — 1 shipment overdue',
            `Certificate obligation computed at €${Number(etsPrice || 0).toFixed(2)}/tCO₂e for ${year}`,
          ].map((t) => (
            <li key={t} className="flex items-center gap-2.5 text-sm text-ink-soft">
              <span className="w-1.5 h-1.5 rounded-full bg-forest-500 shrink-0" />
              {t}
            </li>
          ))}
        </ul>
      </SectionCard>
    </DashboardLayout>
  )
}
