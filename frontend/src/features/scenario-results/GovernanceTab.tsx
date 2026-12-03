import React, { useState } from 'react';
import { GovernanceScenarioResults, GovernancePolicyK5Row, PairedDiffEstimate, MetricEstimate } from '../../types';
import { AlertTriangle, ShieldAlert, TrendingUp } from 'lucide-react';

interface GovernanceTabProps {
  data: GovernanceScenarioResults;
}

const fmtEst = (est?: MetricEstimate | null, suffix = '', digits = 2): string => {
  if (!est || est.mean === null || est.mean === undefined) return 'N/A';
  return `${est.mean.toFixed(digits)}${suffix}`;
};

const fmtDiff = (diff?: PairedDiffEstimate | null, suffix = '', digits = 2): string => {
  if (!diff || diff.mean === null || diff.mean === undefined) return 'N/A';
  const sign = diff.mean >= 0 ? '+' : '';
  const ci = diff.ci_95 && diff.ci_95.length >= 2
    ? ` [${diff.ci_95[0].toFixed(digits)}, ${diff.ci_95[1].toFixed(digits)}]`
    : '';
  return `${sign}${diff.mean.toFixed(digits)}${suffix}${ci}`;
};

const POLICY_COLORS: Record<string, string> = {
  fifo: '#94a3b8',
  nearest_first: '#34d399',
  civicintel_static: '#f59e0b',
  civicintel_traffic: '#ec4899',
  greedy_priority_per_travel: '#38bdf8',
  ortools_dispatch: '#8b5cf6'
};

export const GovernanceTab: React.FC<GovernanceTabProps> = ({ data }) => {
  const [tailAxis, setTailAxis] = useState<'max_age' | 'p90'>('max_age');
  const [hoveredPolicy, setHoveredPolicy] = useState<GovernancePolicyK5Row | null>(null);

  const chartPoints = data.k5_policies.filter(
    (p) =>
      p.sla_breach_rate_pct?.mean !== undefined &&
      p.sla_breach_rate_pct?.mean !== null &&
      (tailAxis === 'max_age' ? p.max_age_h?.mean : p.p90_ttr_h?.mean) !== undefined
  );

  // Compute SVG chart bounds
  const svgWidth = 640;
  const svgHeight = 300;
  const pad = { top: 24, right: 30, bottom: 48, left: 64 };
  const plotW = svgWidth - pad.left - pad.right;
  const plotH = svgHeight - pad.top - pad.bottom;

  const xs = chartPoints.map((p) => Number(p.sla_breach_rate_pct?.mean ?? 0));
  const ys = chartPoints.map((p) => Number((tailAxis === 'max_age' ? p.max_age_h?.mean : p.p90_ttr_h?.mean) ?? 0));
  const minX = Math.max(0, Math.floor((xs.length ? Math.min(...xs) : 15) - 3));
  const maxX = Math.ceil((xs.length ? Math.max(...xs) : 40) + 3);
  const minY = Math.max(0, Math.floor((ys.length ? Math.min(...ys) : 40) - 20));
  const maxY = Math.ceil((ys.length ? Math.max(...ys) : 320) + 25);

  const toX = (x: number) => pad.left + ((x - minX) / Math.max(1e-6, maxX - minX)) * plotW;
  const toY = (y: number) => pad.top + plotH - ((y - minY) / Math.max(1e-6, maxY - minY)) * plotH;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Traffic Coverage & Priority Tail Notice */}
      <div className="glass-panel" style={{ padding: '14px 18px', borderColor: 'rgba(56, 189, 248, 0.3)', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
        <strong style={{ color: '#38bdf8' }}>Scope &amp; Mechanism Note:</strong> {data.traffic_coverage_note}
      </div>

      {/* 1. K=5 Primary Policy Table with Paired CIs and Tail Cost */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ marginBottom: '12px' }}>
          <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
            K = 5 Crew Dispatch Comparison (~90% FIFO Utilisation Regime, 20 Paired Seeds)
          </h3>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '4px' }}>
            Priority lowers SLA breaches and median wait, while raising mean, p90, and max age (tail starvation worsens under K=4 overload). Both SLA improvements and tail costs are shown below alongside paired 95% t-CIs vs FIFO.
          </p>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '8px' }}>Policy</th>
                <th style={{ padding: '8px' }}>Util.</th>
                <th style={{ padding: '8px' }}>SLA Breach (%) / Diff vs FIFO</th>
                <th style={{ padding: '8px' }}>Mean TTR (h) / Diff vs FIFO</th>
                <th style={{ padding: '8px' }}>Median TTR</th>
                <th style={{ padding: '8px' }}>Tail Cost: p90 TTR (h) / Diff</th>
                <th style={{ padding: '8px' }}>Tail Cost: Max Age (h) / Diff</th>
              </tr>
            </thead>
            <tbody>
              {data.k5_policies.map((row) => (
                <tr key={row.policy} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px', fontWeight: 700, color: POLICY_COLORS[row.policy] || '#f8fafc' }}>
                    <code>{row.policy}</code>
                  </td>
                  <td style={{ padding: '8px' }}>{fmtEst(row.crew_utilisation_pct, '%', 1)}</td>
                  <td style={{ padding: '8px' }}>
                    <div style={{ fontWeight: 600, color: '#f8fafc' }}>{fmtEst(row.sla_breach_rate_pct, '%')}</div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                      {row.is_fifo_ref ? 'Ref (0.00 pp)' : fmtDiff(row.diff_vs_fifo_sla_breach_pp, ' pp')}
                    </div>
                  </td>
                  <td style={{ padding: '8px' }}>
                    <div style={{ fontWeight: 600, color: '#f8fafc' }}>{fmtEst(row.mean_ttr_h, ' h')}</div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                      {row.is_fifo_ref ? 'Ref (0.00 h)' : fmtDiff(row.diff_vs_fifo_mean_ttr_h, ' h')}
                    </div>
                  </td>
                  <td style={{ padding: '8px' }}>{fmtEst(row.median_ttr_h, ' h')}</td>
                  <td style={{ padding: '8px' }}>
                    <div style={{ fontWeight: 600, color: '#f8fafc' }}>{fmtEst(row.p90_ttr_h, ' h')}</div>
                    <div style={{ fontSize: '0.72rem', color: (row.diff_vs_fifo_p90_ttr_h?.mean ?? 0) > 0 ? '#fb7185' : '#34d399' }}>
                      {row.is_fifo_ref ? 'Ref (0.00 h)' : fmtDiff(row.diff_vs_fifo_p90_ttr_h, ' h')}
                    </div>
                  </td>
                  <td style={{ padding: '8px' }}>
                    <div style={{ fontWeight: 600, color: '#f8fafc' }}>{fmtEst(row.max_age_h, ' h', 1)}</div>
                    <div style={{ fontSize: '0.72rem', color: (row.diff_vs_fifo_max_age_h?.mean ?? 0) > 0 ? '#fb7185' : '#34d399' }}>
                      {row.is_fifo_ref ? 'Ref (0.0 h)' : fmtDiff(row.diff_vs_fifo_max_age_h, ' h', 1)}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 2. SLA-Breach vs Max-Age (or p90) Trade-Off Chart (Inline SVG) */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <TrendingUp size={18} color="#38bdf8" />
            <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
              K = 5 Trade-Off: SLA Breach Rate vs {tailAxis === 'max_age' ? 'Max Issue Age (h)' : 'p90 TTR (h)'}
            </h3>
          </div>
          <div style={{ display: 'flex', gap: '6px' }}>
            <button
              className={`btn btn-sm ${tailAxis === 'max_age' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setTailAxis('max_age')}
            >
              Max Age (h)
            </button>
            <button
              className={`btn btn-sm ${tailAxis === 'p90' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setTailAxis('p90')}
            >
              p90 TTR (h)
            </button>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap', alignItems: 'center' }}>
          <svg viewBox={`0 0 ${svgWidth} ${svgHeight}`} style={{ width: '100%', maxWidth: '640px', background: 'rgba(15, 23, 42, 0.55)', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
            {/* Grid Lines */}
            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const yVal = minY + frac * (maxY - minY);
              const py = toY(yVal);
              const xVal = minX + frac * (maxX - minX);
              const px = toX(xVal);
              return (
                <g key={frac}>
                  <line x1={pad.left} y1={py} x2={svgWidth - pad.right} y2={py} stroke="rgba(148,163,184,0.14)" strokeDasharray="3,3" />
                  <text x={pad.left - 8} y={py + 4} textAnchor="end" fontSize="10" fill="#94a3b8">
                    {yVal.toFixed(0)}h
                  </text>
                  <line x1={px} y1={pad.top} x2={px} y2={svgHeight - pad.bottom} stroke="rgba(148,163,184,0.14)" strokeDasharray="3,3" />
                  <text x={px} y={svgHeight - pad.bottom + 16} textAnchor="middle" fontSize="10" fill="#94a3b8">
                    {xVal.toFixed(0)}%
                  </text>
                </g>
              );
            })}

            {/* Axis Labels */}
            <text x={pad.left + plotW / 2} y={svgHeight - 10} textAnchor="middle" fontSize="11" fill="#cbd5e1">
              PRIMARY: SLA Breach Rate (%) &larr; Lower is Fewer Breaches
            </text>
            <text x={16} y={pad.top + plotH / 2} textAnchor="middle" fontSize="11" fill="#cbd5e1" transform={`rotate(-90 16 ${pad.top + plotH / 2})`}>
              {tailAxis === 'max_age' ? 'Max Age (h)' : 'p90 TTR (h)'} &larr; Lower Tail Wait
            </text>

            {/* Points */}
            {chartPoints.map((pt) => {
              const xVal = Number(pt.sla_breach_rate_pct?.mean ?? 0);
              const yVal = Number((tailAxis === 'max_age' ? pt.max_age_h?.mean : pt.p90_ttr_h?.mean) ?? 0);
              const cx = toX(xVal);
              const cy = toY(yVal);
              const col = POLICY_COLORS[pt.policy] || '#38bdf8';
              const isHover = hoveredPolicy?.policy === pt.policy;
              return (
                <g
                  key={pt.policy}
                  onMouseEnter={() => setHoveredPolicy(pt)}
                  onMouseLeave={() => setHoveredPolicy(null)}
                  style={{ cursor: 'pointer' }}
                >
                  <circle cx={cx} cy={cy} r={isHover ? 9 : 7} fill={col} stroke="#070a12" strokeWidth={2} />
                  <text x={cx + 10} y={cy + 3} fontSize="10" fill="#f8fafc" fontWeight={isHover ? 700 : 500}>
                    {pt.policy}
                  </text>
                </g>
              );
            })}
          </svg>

          <div style={{ flex: 1, minWidth: '220px', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            {hoveredPolicy ? (
              <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(255, 255, 255, 0.04)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontWeight: 700, color: POLICY_COLORS[hoveredPolicy.policy] || '#f8fafc', marginBottom: '6px' }}>
                  <code>{hoveredPolicy.policy}</code>
                </div>
                <div>SLA Breach: <strong style={{ color: '#f8fafc' }}>{fmtEst(hoveredPolicy.sla_breach_rate_pct, '%')}</strong></div>
                <div>Median TTR: <strong style={{ color: '#f8fafc' }}>{fmtEst(hoveredPolicy.median_ttr_h, ' h')}</strong></div>
                <div>p90 TTR: <strong style={{ color: '#f8fafc' }}>{fmtEst(hoveredPolicy.p90_ttr_h, ' h')}</strong></div>
                <div>Max Age: <strong style={{ color: '#f8fafc' }}>{fmtEst(hoveredPolicy.max_age_h, ' h', 1)}</strong></div>
              </div>
            ) : (
              <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(255, 255, 255, 0.02)', border: '1px solid var(--border-subtle)' }}>
                <p style={{ marginBottom: '8px' }}>
                  Hover over any point to inspect exact SLA vs tail metrics.
                </p>
                <p style={{ margin: 0, color: 'var(--text-muted)' }}>
                  Notice `civicintel_static` and `civicintel_traffic` shift left (lower SLA breach) relative to `fifo`, while rising sharply on the tail axis (`p90` / `max age`). Travel-aware `nearest_first` and `greedy_priority_per_travel` move toward the lower-left corner under the assumed 20 km/h layout.
                </p>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 3. Dispute-Loop Sweep */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
          <ShieldAlert size={18} color="#f59e0b" />
          <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
            False-Closure &amp; Citizen Dispute-Loop Sweep (K = 5)
          </h3>
        </div>
        <div style={{
          marginBottom: '12px',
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
          <span>{data.dispute_loop_note}</span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '7px 8px' }}>False-Closure Share</th>
                <th style={{ padding: '7px 8px' }}>Dispute Prob.</th>
                <th style={{ padding: '7px 8px' }}>Policy</th>
                <th style={{ padding: '7px 8px' }}>Crew Util.</th>
                <th style={{ padding: '7px 8px' }}>True Res. Rate</th>
                <th style={{ padding: '7px 8px' }}>SLA Breach (%)</th>
                <th style={{ padding: '7px 8px' }}>Mean TTR (h)</th>
                <th style={{ padding: '7px 8px' }}>Caught (%) / Reopens / 1k</th>
              </tr>
            </thead>
            <tbody>
              {data.dispute_loop_sweep.flatMap((cell) =>
                ['fifo', 'civicintel_static']
                  .filter((pname) => cell.policies && cell.policies[pname])
                  .map((pname) => {
                    const m = (cell.policies[pname]?.metrics || {}) as Record<string, any>;
                    const util = m.crew_utilisation_pct?.mean;
                    const trueRes = m.true_resolution_rate_pct?.mean;
                    const sla = m.sla_breach_rate_pct?.mean;
                    const ttr = m.mean_time_to_true_resolution_h?.mean;
                    const caught = m.false_closures_caught_pct?.mean;
                    const reopens = m.reopens_per_1000_issues?.mean;
                    return (
                      <tr key={`${cell.cell_key}-${pname}`} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <td style={{ padding: '7px 8px' }}>{((cell.false_closure_share ?? 0) * 100).toFixed(0)}%</td>
                        <td style={{ padding: '7px 8px' }}>{((cell.dispute_probability ?? 0) * 100).toFixed(0)}%</td>
                        <td style={{ padding: '7px 8px' }}><code>{pname}</code></td>
                        <td style={{ padding: '7px 8px' }}>{typeof util === 'number' ? `${util.toFixed(1)}%` : 'N/A'}</td>
                        <td style={{ padding: '7px 8px' }}>{typeof trueRes === 'number' ? `${trueRes.toFixed(2)}%` : 'N/A'}</td>
                        <td style={{ padding: '7px 8px', fontWeight: 600 }}>{typeof sla === 'number' ? `${sla.toFixed(2)}%` : 'N/A'}</td>
                        <td style={{ padding: '7px 8px' }}>{typeof ttr === 'number' ? `${ttr.toFixed(2)}` : 'N/A'}</td>
                        <td style={{ padding: '7px 8px', color: 'var(--text-secondary)' }}>
                          {typeof caught === 'number' ? `${caught.toFixed(1)}%` : 'N/A'} / {typeof reopens === 'number' ? reopens.toFixed(1) : 'N/A'}
                        </td>
                      </tr>
                    );
                  })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
