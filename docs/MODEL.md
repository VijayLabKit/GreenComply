# The GreenComply calculation model

This document describes exactly how every number in the product is produced.
It is written to be checked: each formula here exists in
[`backend/app/carbon.py`](../backend/app/carbon.py), and each endpoint that
serves it is listed at the end.

The rule the product is built around: **no displayed figure is typed in per
screen.** Emissions come from activity data multiplied by a published emission
factor. BRSR completeness comes from the evidence actually linked to the
company. CBAM cost comes from the regulation's phase-down schedule. Every
calculation returns a SHA-256 hash of its canonical inputs and outputs, so a
filed report can be re-derived and compared.

---

## 1. Emission factors

Factors ship as defaults **with provenance** — source, reference year and
uncertainty. An operator can override any factor; overrides are recorded in
the audit trail and reduce the line's uncertainty to ±2%.

| Activity | Factor | Scope | Source |
|---|---|---|---|
| Purchased electricity (India grid, location-based) | 0.79 kgCO₂e/kWh | 2 | CEA CO₂ Baseline Database |
| Diesel (generators, furnaces, fleet) | 2.68 kgCO₂e/L | 1 | DESNZ / DEFRA conversion factors |
| Coal (industrial bituminous) | 2.42 kgCO₂e/kg | 1 | IPCC 2006 Guidelines, Vol. 2 |
| Natural gas | 2.02 kgCO₂e/m³ | 1 | IPCC 2006 Guidelines, Vol. 2 |
| LPG | 2.94 kgCO₂e/kg | 1 | DESNZ / DEFRA |
| Furnace oil | 3.11 kgCO₂e/L | 1 | IPCC 2006 Guidelines, Vol. 2 |
| Refrigerant R-410A leakage | 2,088 kgCO₂e/kg | 1 | IPCC AR4 GWP-100 |
| Road freight (diesel HGV) | 0.12 kgCO₂e/tonne-km | 3 | DESNZ / DEFRA freight |
| Purchased steel (cradle-to-gate) | 1,850 kgCO₂e/tonne | 3 | Worldsteel LCI average |
| Waste to landfill | 0.45 kgCO₂e/kg | 3 | DESNZ / DEFRA waste |
| Water supply and treatment | 0.34 kgCO₂e/m³ | 3 | DESNZ / DEFRA water |

Grid and fuel factors are *defaults*: gas, coal and diesel factors depend on
the actual fuel specification, and the grid factor moves as the Indian grid
decarbonises. That is why every factor is editable and carries an
uncertainty, rather than being presented as truth.

**Global warming potentials** (IPCC AR6, 100-year): CO₂ = 1, CH₄ = 29.8,
N₂O = 273. CH₄ and N₂O are folded into the factors above, which is why the
diesel factor (2.68) is higher than the CO₂-only combustion value.

---

## 2. Emissions per line

```
emissions (kgCO₂e) = quantity × factor
emissions (tCO₂e)  = quantity × factor ÷ 1000
```

Scope assignment follows the GHG Protocol:

- **Scope 1** — fuel combusted in equipment the company owns or controls
  (furnaces, generators, fleet), plus fugitive refrigerant leakage.
- **Scope 2** — purchased electricity, reported **twice**: location-based
  (grid average) and market-based (contractual instruments). The second figure
  only appears once a market-based factor is supplied.
- **Scope 3** — purchased goods, upstream transport, waste disposal and water.

Totals are summed unrounded and rounded once at the edge.

---

## 3. Data quality

Each line gets a quality score from two inputs:

```
line quality = 0.6 × factor confidence + 0.4 × activity data quality
factor confidence: published 100, supplier-specific 80, override 90, default 60
activity data:     measured 100, invoiced 85, estimated 50
```

The company score is **emission-weighted**: a 100,000 t line dominates a 10 t
line. Grades: ≥ 90 **A** (audit-grade), ≥ 80 **B**, ≥ 65 **C**, otherwise
**D**. The share of emissions resting on *estimated* quantities is reported
separately, and a warning appears above 15%.

This matters because scope 3 is where most MSME disclosures fail: the factor
is an industry average, not a supplier measurement. The product says so rather
than hiding it.

---

## 4. Uncertainty

Independent factor and activity uncertainties propagate in quadrature:

```
relative uncertainty = √( Σ (emissionsᵢ × uncertaintyᵢ)² ) ÷ Σ emissionsᵢ
```

with per-line uncertainty = factor uncertainty + activity data penalty
(0% measured, +3% invoiced, +15% estimated). The band reported is
`total × (1 ± u)`. Replacing an invoice with a meter reading shrinks it —
which is the honest commercial argument for better data capture.

---

## 5. CBAM certificate obligation

CBAM (Regulation (EU) 2023/956) is not a tax on all embedded emissions from
day one: the free allocation given to EU producers is phased down, and the
declarant pays certificates for that growing share.

```
certificate share (year) = free-allocation phase-down percentage
chargeable emissions     = embedded (tCO₂e/t) × tonnes × share ÷ 100
certificate cost         = chargeable emissions × EU ETS price
```

Phase-down schedule (Directive (EU) 2023/959):

| Year | 2025 | 2026 | 2027 | 2028 | 2029 | 2030 | 2031 | 2032 | 2033 | 2034 |
|---|---|---|---|---|---|---|---|---|---|---|
| Share payable | 0% | 2.5% | 5% | 10% | 22.5% | 48.5% | 61% | 73.5% | 86% | 100% |

2025 is the end of the transitional period: reporting only, no certificates.
The UI shows both the obligation for the selected year **and** the cost at
full phase-in, because that gap is the commercial risk: on the demo ledger the
2026 obligation is ~€5.9k against ~€236k at full phase.

Benchmarks (tCO₂e per tonne, used for comparison, editable) are shipped as
reference values and labelled as such — confirm them against the current
implementing regulation before filing.

---

## 6. BRSR completeness

BRSR is not scored by a survey. Each of the nine NGRBC principles declares
the evidence artefacts that satisfy it and the operational data categories
behind it:

```
principle completeness = 40% × evidence coverage + 60% × data coverage
evidence coverage      = required artefacts present in the vault ÷ required
data coverage          = mean completeness of the linked data categories
category score         = mean of its principles
report completeness    = mean of the nine principles
```

Every principle therefore returns *which* artefacts matched, which are
missing, and the data completeness used. Upload the missing policy and the
score moves on the next request — the demo's BRSR report and dashboard donut
both read this one calculation, so they cannot disagree.

Operational data is weighted higher than paperwork deliberately: an artefact
alone does not make a disclosure truthful.

---

## 7. Supplier risk

```
risk index = 100 − Σ weight × component score
weights: data coverage 30%, sustainability 35%, logistics 15%, certification 20%
```

Components are scored 0–100 where 100 is best: data coverage is 0 if no
emissions data has ever been received and decays with days since last
submission; logistics decays with distance (nearby suppliers are easier to
audit); certification is 100 with a verified certificate, 45 without.
Tiers: ≥ 65 Critical, ≥ 50 High, ≥ 35 Medium, otherwise Low.

Each supplier returns its component scores, the contribution of each
component to the index, and the drivers — so a procurement decision can be
defended rather than asserted.

---

## 8. Compliance score and risk flags

The dashboard headline is composed, not stored:

```
compliance = 50% BRSR completeness + 30% supplier data coverage + 20% filing timeliness
risk flags = flagged suppliers + overdue CBAM declarations + data sources under 70%
```

---

## 9. Audit hash

Every calculation returns:

```json
{ "sha256": "<hash>", "generated_at": "<ISO timestamp>", "engine": "greencomply-carbon/1.0.0" }
```

The hash is SHA-256 over the canonical JSON (`sort_keys`, compact
separators) of the *inputs and computed outputs*. Identical inputs produce an
identical hash; any edit to the activity data or the price produces a
different one. It appears in the PDF report, the CSV exports and the API
response, so a filed report can be re-derived and checked.

---

## 10. Demo dataset provenance

The seeded company is fictional: **Himalayan Steel Works Pvt. Ltd.**
(Siliguri, West Bengal). Its ledger is 168 monthly activity records across
five facilities and twelve months — electricity, coal, diesel, natural gas,
purchased steel, freight and waste — with deliberately mixed data quality.

| Seed figure | Value |
|---|---|
| Annual emissions (scope 1+2+3) | ~99,900 tCO₂e |
| Emission intensity | ~1.94 tCO₂e per tonne of output |
| Data quality | grade A / ~92 |
| Uncertainty | ~±2.7% |
| CBAM shipments | 1,505 t, 1.90 tCO₂e/t effective, 1 overdue |
| BRSR completeness | ~66% — three principles below 50% |

Intensity (~1.94) and the CBAM declared embedded emissions (~1.90) agree to
within 3%, because both are computed from the same activity data. That
consistency is the point: the BRSR report and the EU declaration cannot drift
apart.

The demo data is also deliberately imperfect — a supplier with no data at all,
one overdue declaration, transport data at 58% — so the risk flags and the
compliance score are visibly justified by the underlying records.

---

## 11. Limitations

- Emission factors are **defaults**, not measurements. Gas and coal factors
  vary by fuel specification; the Indian grid factor changes yearly.
- CBAM benchmarks and the ETS price are user-editable references; the
  certificate calculation assumes a single ETS price for the period.
- CBAM embedded emissions depend on the production route and on precursor
  allocation, which a reporting tool cannot infer — the shipment's embedded
  emissions are supplied (or taken from the ledger) rather than modelled per
  installation.
- Scope 3 coverage is limited to purchased goods, upstream transport, waste
  and water. Business travel, commuting and downstream use are not modelled.
- BRSR evidence matching is keyword-based over document names. It is
  transparent and explainable, not semantic — a badly named file will not
  count.
- The demo database is in-memory unless Supabase is configured; writes reset
  when the backend restarts.

---

## 12. Verification

```bash
# factor library with provenance
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/engine/catalogue

# activity data in, emissions out
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"entries":[{"facility":"X","factor":"coal_bituminous","quantity":1000,"quality":"measured"}],"outputTonnes":10}' \
  http://localhost:8000/api/engine/calculate

# CBAM obligation for one shipment of 100 t at 2.0 tCO2e/t, €80/t, 2026
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"shipments":[{"id":"T1","product":"Steel","tonnes":100,"embedded":2.0,"benchmark":"steel_crude"}],"etsPrice":80,"year":2026}' \
  http://localhost:8000/api/engine/cbam
```

The CBAM example returns `chargeableTonnes: 5.0` and `cost: 400.0` —
100 t × 2.0 tCO₂e/t × 2.5% × €80 = €400.
