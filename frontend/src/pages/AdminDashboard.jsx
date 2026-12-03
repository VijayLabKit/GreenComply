import { Building2, Users, Wind, FolderOpen, ShieldAlert } from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import { KpiCard, SectionCard, Skeleton, ErrorState } from '../components/ui'
import { useApi } from '../hooks/useApi'

const roleTone = {
  Admin: 'text-forest-500 border-forest-500/30 bg-forest-500/10',
  Editor: 'text-sky-300 border-sky-400/25 bg-sky-400/10',
  Viewer: 'text-ink-soft border-white/10 bg-white/[0.04]',
}

const inr = (n) => Number(n || 0).toLocaleString('en-IN')

function lastActive(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export default function AdminDashboard() {
  const { data, loading, error, retry } = useApi('/api/admin/overview')
  const totals = data?.totals
  const organisations = data?.organisations ?? []
  const people = organisations.flatMap((org) =>
    (org.users ?? []).map((u) => ({ ...u, organisation: org.name })),
  )

  if (loading) {
    return (
      <DashboardLayout title="Admin" subtitle="Organisations, people and compliance data across the workspace">
        <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="card p-5 space-y-3">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-8 w-20" />
            </div>
          ))}
        </div>
        <div className="card p-5 space-y-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="flex gap-3">
              <Skeleton className="h-3 flex-1" />
              <Skeleton className="h-3 w-28" />
              <Skeleton className="h-3 w-20" />
            </div>
          ))}
        </div>
      </DashboardLayout>
    )
  }

  if (error && !data) {
    return (
      <DashboardLayout title="Admin" subtitle="Organisations, people and compliance data across the workspace">
        <ErrorState message={error} onRetry={retry} />
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout
      title="Admin"
      subtitle="Every organisation in this workspace, the people with access, and how much of their compliance data is populated"
    >
      {totals && (
        <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <KpiCard label="Organisations" value={totals.organisations} icon={Building2}
                   trend={`${totals.users} people · ${totals.admins} admins`} />
          <KpiCard label="Reported emissions" value={`${inr(totals.emissions)} t`} icon={Wind}
                   trend={`weighted BRSR ${totals.brsr}%`} />
          <KpiCard label="Evidence in vault" value={totals.documents} icon={FolderOpen}
                   trend={`${totals.suppliers} suppliers tracked`} />
          <KpiCard label="Open risk flags" value={totals.riskFlags} icon={ShieldAlert} tone="amber"
                   trend="data gaps, overdue filings, missing audits" />
        </div>
      )}

      <SectionCard
        title="Organisations"
        subtitle="Each row is a separate tenant with its own ledger, evidence vault and filings"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-ink-soft">
                <th className="py-2 pr-4 font-medium">Organisation</th>
                <th className="py-2 pr-4 font-medium">Primary contact</th>
                <th className="py-2 pr-4 font-medium text-right">People</th>
                <th className="py-2 pr-4 font-medium text-right">Emissions</th>
                <th className="py-2 pr-4 font-medium text-right">Intensity</th>
                <th className="py-2 pr-4 font-medium text-right">BRSR</th>
                <th className="py-2 pr-4 font-medium text-right">Docs</th>
                <th className="py-2 font-medium text-right">Risk</th>
              </tr>
            </thead>
            <tbody>
              {organisations.map((org) => (
                <tr key={org.id} className="border-t border-white/[0.05]">
                  <td className="py-3 pr-4">
                    <p className="text-ink font-medium">{org.name}</p>
                    <p className="text-xs text-ink-soft mt-0.5">
                      {org.sector} · {org.location}
                    </p>
                    <p className="text-xs text-ink-soft">GSTIN {org.gstin}</p>
                  </td>
                  <td className="py-3 pr-4">
                    <p className="text-ink">{org.contact}</p>
                    <p className="text-xs text-ink-soft">{org.email}</p>
                  </td>
                  <td className="py-3 pr-4 text-right tabular-nums text-ink">{org.metrics.users}</td>
                  <td className="py-3 pr-4 text-right tabular-nums text-ink">
                    {inr(org.metrics.emissions)} t
                  </td>
                  <td className="py-3 pr-4 text-right tabular-nums text-ink-soft">
                    {org.metrics.intensity ? `${org.metrics.intensity} t/t` : '—'}
                  </td>
                  <td className="py-3 pr-4 text-right tabular-nums text-ink">{org.metrics.brsr}%</td>
                  <td className="py-3 pr-4 text-right tabular-nums text-ink">{org.metrics.documents}</td>
                  <td className="py-3 text-right tabular-nums text-amber-300">{org.metrics.riskFlags}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      <SectionCard
        title="People"
        subtitle={totals
          ? `${totals.users} accounts · ${totals.admins} admin, ${totals.editors} editor, ${totals.viewers} viewer`
          : 'Accounts across the workspace'}
        action={<Users size={16} className="text-forest-500" strokeWidth={1.75} />}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-ink-soft">
                <th className="py-2 pr-4 font-medium">Name</th>
                <th className="py-2 pr-4 font-medium">Email</th>
                <th className="py-2 pr-4 font-medium">Organisation</th>
                <th className="py-2 pr-4 font-medium">Role</th>
                <th className="py-2 font-medium text-right">Last active</th>
              </tr>
            </thead>
            <tbody>
              {people.map((u) => (
                <tr key={u.email} className="border-t border-white/[0.05]">
                  <td className="py-3 pr-4 text-ink">{u.name}</td>
                  <td className="py-3 pr-4 text-ink-soft">{u.email}</td>
                  <td className="py-3 pr-4 text-ink-soft">{u.organisation}</td>
                  <td className="py-3 pr-4">
                    <span className={`text-xs px-2 py-0.5 rounded-md border ${roleTone[u.role] ?? roleTone.Viewer}`}>
                      {u.role}
                    </span>
                  </td>
                  <td className="py-3 text-right text-ink-soft tabular-nums">{lastActive(u.lastActive)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>

      <div className="grid gap-4 md:grid-cols-2">
        {organisations.map((org) => (
          <div key={org.id} className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-medium text-ink">{org.name}</p>
                <p className="text-xs text-ink-soft mt-0.5">
                  {org.plan} · {org.employees} employees · ₹{org.turnoverCr} cr turnover
                </p>
              </div>
              <span className="text-[11px] text-ink-soft shrink-0">since {org.since}</span>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-3 text-center">
              {[
                [org.metrics.brsr + '%', 'BRSR'],
                [org.metrics.documents, 'Documents'],
                [org.metrics.suppliers, 'Suppliers'],
              ].map(([value, label]) => (
                <div key={label} className="rounded-lg py-2" style={{ background: 'rgba(255,255,255,0.03)' }}>
                  <p className="text-lg font-semibold text-ink tabular-nums">{value}</p>
                  <p className="text-[11px] text-ink-soft">{label}</p>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </DashboardLayout>
  )
}
