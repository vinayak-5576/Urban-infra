import React from 'react';
import { ValidationScenarioResults, FunnelBandCounts } from '../../types';
import { AlertTriangle, CheckCircle2, Database, FlaskConical } from 'lucide-react';

interface ValidationTabProps {
  data: ValidationScenarioResults;
}

const fmtNum = (val?: number | null, digits = 0): string => {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return digits === 0 ? val.toLocaleString() : val.toFixed(digits);
};

const renderBandCounts = (counts?: FunnelBandCounts | null) => {
  if (!counts) return <span style={{ color: 'var(--text-muted)' }}>N/A</span>;
  return (
    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', fontSize: '0.78rem' }}>
      <span style={{ color: '#38bdf8' }}>Above: <strong>{counts.above_band ?? 'N/A'}</strong></span>
      <span style={{ color: '#34d399' }}>Within: <strong>{counts.within_band ?? 'N/A'}</strong></span>
      <span style={{ color: '#fb7185' }}>Below: <strong>{counts.below_band ?? 'N/A'}</strong></span>
    </div>
  );
};

export const ValidationTab: React.FC<ValidationTabProps> = ({ data }) => {
  const { funnel, dedup, priority_ablation } = data;
  const cohort = priority_ablation.cohort_filtering || {};

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* 1. BBMP Funnel Counts (Counts Only) */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <Database size={18} color="#10b981" />
              <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
                BBMP 2024 Ward Funnel Counts (Standard vs Overdispersion-Adjusted)
              </h3>
              <span style={{
                fontSize: '0.68rem',
                fontWeight: 700,
                padding: '2px 8px',
                borderRadius: '999px',
                background: 'rgba(16, 185, 129, 0.16)',
                color: '#34d399',
                border: '1px solid rgba(16, 185, 129, 0.35)'
              }}>
                REAL PUBLIC DATA
              </span>
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '4px' }}>
              {funnel.counts_only_notice}
            </p>
          </div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', textAlign: 'right' }}>
            <div>Records loaded: <strong style={{ color: '#f8fafc' }}>{fmtNum(funnel.total_records_loaded)}</strong> (evaluated: <strong style={{ color: '#f8fafc' }}>{fmtNum(funnel.evaluated_records)}</strong>)</div>
            <div>Distinct wards: <strong style={{ color: '#f8fafc' }}>{fmtNum(funnel.total_distinct_wards)}</strong> &bull; Citywide closure: <strong style={{ color: '#f8fafc' }}>{fmtNum(funnel.citywide_closure_rate_pct, 2)}%</strong> &bull; Reopen: <strong style={{ color: '#f8fafc' }}>{fmtNum(funnel.citywide_reopen_rate_pct, 2)}%</strong></div>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '10px' }}>Metric</th>
                <th style={{ padding: '10px' }}>Control Band Method</th>
                <th style={{ padding: '10px' }}>Dispersion Factor (&phi;)</th>
                <th style={{ padding: '10px' }}>Ward Counts by Control Band</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                <td style={{ padding: '10px', fontWeight: 600 }}>Administrative Closure Rate</td>
                <td style={{ padding: '10px' }}>Standard Binomial (95% CI)</td>
                <td style={{ padding: '10px' }}>1.00 (unadjusted)</td>
                <td style={{ padding: '10px' }}>{renderBandCounts(funnel.standard_binomial_closure)}</td>
              </tr>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                <td style={{ padding: '10px', fontWeight: 600 }}>Administrative Closure Rate</td>
                <td style={{ padding: '10px' }}>Overdispersion-Adjusted (Spiegelhalter)</td>
                <td style={{ padding: '10px' }}>{fmtNum(funnel.closure_phi_dispersion_factor, 2)}</td>
                <td style={{ padding: '10px' }}>{renderBandCounts(funnel.overdispersion_adjusted_closure)}</td>
              </tr>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                <td style={{ padding: '10px', fontWeight: 600 }}>Snapshot ReOpen Rate</td>
                <td style={{ padding: '10px' }}>Standard Binomial (95% CI)</td>
                <td style={{ padding: '10px' }}>1.00 (unadjusted)</td>
                <td style={{ padding: '10px' }}>{renderBandCounts(funnel.standard_binomial_reopen)}</td>
              </tr>
              <tr>
                <td style={{ padding: '10px', fontWeight: 600 }}>Snapshot ReOpen Rate</td>
                <td style={{ padding: '10px' }}>Overdispersion-Adjusted (Spiegelhalter)</td>
                <td style={{ padding: '10px' }}>{fmtNum(funnel.reopen_phi_dispersion_factor, 2)}</td>
                <td style={{ padding: '10px' }}>{renderBandCounts(funnel.overdispersion_adjusted_reopen)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* 2. Spatial Deduplication Radius Sweep */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <FlaskConical size={18} color="#f59e0b" />
            <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
              Spatial Deduplication Radius Sweep &mdash; Logic Check on Planted Data
            </h3>
            <span style={{
              fontSize: '0.68rem',
              fontWeight: 700,
              padding: '2px 8px',
              borderRadius: '999px',
              background: 'rgba(245, 158, 11, 0.16)',
              color: '#fbbf24',
              border: '1px solid rgba(245, 158, 11, 0.38)'
            }}>
              LOGIC CHECK ON PLANTED DATA ({dedup.label || 'planted pairs'})
            </span>
          </div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
            Total pairs: <strong style={{ color: '#f8fafc' }}>{fmtNum(dedup.total_test_pairs)}</strong> &bull; Positives: <strong style={{ color: '#f8fafc' }}>{fmtNum(dedup.planted_positives)}</strong>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '8px 10px' }}>Radius Threshold</th>
                <th style={{ padding: '8px 10px' }}>Precision</th>
                <th style={{ padding: '8px 10px' }}>Recall</th>
                <th style={{ padding: '8px 10px' }}>F1 Score</th>
                <th style={{ padding: '8px 10px' }}>TP / FP / TN / FN</th>
              </tr>
            </thead>
            <tbody>
              {dedup.radius_sweep.map((row) => (
                <tr
                  key={row.radius_label}
                  style={{
                    borderBottom: '1px solid var(--border-subtle)',
                    background: row.radius_label === '25m' ? 'rgba(56, 189, 248, 0.08)' : 'transparent'
                  }}
                >
                  <td style={{ padding: '8px 10px', fontWeight: 600 }}>
                    {row.radius_label} {row.radius_label === '25m' && <span style={{ fontSize: '0.7rem', color: '#38bdf8' }}>(Production Default)</span>}
                  </td>
                  <td style={{ padding: '8px 10px' }}>{fmtNum(row.precision, 4)}</td>
                  <td style={{ padding: '8px 10px' }}>{fmtNum(row.recall, 4)}</td>
                  <td style={{ padding: '8px 10px', fontWeight: 600 }}>{fmtNum(row.f1, 4)}</td>
                  <td style={{ padding: '8px 10px', color: 'var(--text-secondary)' }}>
                    {row.tp ?? '-'} / {row.fp ?? '-'} / {row.tn ?? '-'} / {row.fn ?? '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 3. Priority Ablation Table */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '10px', marginBottom: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <CheckCircle2 size={18} color="#38bdf8" />
              <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
                Priority Formula Ablation (NYC 311 Historical Cohort)
              </h3>
              <span style={{
                fontSize: '0.68rem',
                fontWeight: 700,
                padding: '2px 8px',
                borderRadius: '999px',
                background: 'rgba(16, 185, 129, 0.16)',
                color: '#34d399',
                border: '1px solid rgba(16, 185, 129, 0.35)'
              }}>
                REAL PUBLIC DATA
              </span>
            </div>
            <div style={{
              marginTop: '8px',
              padding: '8px 12px',
              borderRadius: '10px',
              background: 'rgba(245, 158, 11, 0.1)',
              border: '1px solid rgba(245, 158, 11, 0.3)',
              color: '#fcd34d',
              fontSize: '0.8rem',
              display: 'flex',
              alignItems: 'center',
              gap: '8px'
            }}>
              <AlertTriangle size={15} />
              <span><strong>Interpretation Notice:</strong> Agreement with historical agency behaviour, not correctness. {priority_ablation.notice}</span>
            </div>
          </div>
          <div style={{ fontSize: '0.76rem', color: 'var(--text-secondary)', textAlign: 'right' }}>
            <div>Window: <strong style={{ color: '#f8fafc' }}>{priority_ablation.dataset_window || 'N/A'}</strong></div>
            <div>Scored 24h cohort: <strong style={{ color: '#f8fafc' }}>{fmtNum(cohort.scored_cohort_still_open_at_24h)}</strong> / {fmtNum(cohort.total_tickets_in_window)} (censored: {fmtNum(cohort.censoring_share_pct, 2)}%)</div>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '8px 10px' }}>Scoring Variant</th>
                <th style={{ padding: '8px 10px' }}>Spearman &rho; (Speed Agreement)</th>
                <th style={{ padding: '8px 10px' }}>Precision@Top 10%</th>
                <th style={{ padding: '8px 10px' }}>Harrell&apos;s C-Index</th>
                <th style={{ padding: '8px 10px' }}>Tie Count at Top / Cutoff</th>
              </tr>
            </thead>
            <tbody>
              {priority_ablation.ablations.map((row) => (
                <tr key={row.key} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 10px' }}>
                    <div style={{ fontWeight: 600, color: '#f8fafc', display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                      <span>{row.label}</span>
                      {row.is_degenerate_baseline && (
                        <span style={{
                          fontSize: '0.66rem',
                          fontWeight: 700,
                          padding: '1px 6px',
                          borderRadius: '4px',
                          background: 'rgba(244, 63, 94, 0.16)',
                          color: '#fda4af',
                          border: '1px solid rgba(244, 63, 94, 0.35)'
                        }}>
                          DEGENERATE BASELINE (24h CONSTANT AGE)
                        </span>
                      )}
                    </div>
                    {row.description && (
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '2px' }}>{row.description}</div>
                    )}
                  </td>
                  <td style={{ padding: '8px 10px', fontWeight: 600 }}>{fmtNum(row.spearman_rank_correlation, 4)}</td>
                  <td style={{ padding: '8px 10px' }}>{fmtNum(row.precision_at_top_10pct, 4)}</td>
                  <td style={{ padding: '8px 10px' }}>{fmtNum(row.harrells_c_index, 4)}</td>
                  <td style={{ padding: '8px 10px', color: 'var(--text-secondary)' }}>
                    {fmtNum(row.tickets_sharing_top_score)} / {fmtNum(row.tickets_sharing_cutoff_score)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {priority_ablation.honest_takeaway && (
          <p style={{ marginTop: '12px', fontSize: '0.8rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
            <strong style={{ color: '#f8fafc' }}>Takeaway:</strong> {priority_ablation.honest_takeaway}
          </p>
        )}
      </section>
    </div>
  );
};
