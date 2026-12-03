import React, { useState } from 'react';
import { TrafficScenarioResults } from '../../types';
import { AlertTriangle, Activity, Layers } from 'lucide-react';

interface TrafficScenariosTabProps {
  data: TrafficScenarioResults;
}

const fmtVal = (v?: number | null, digits = 2): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return 'N/A';
  return v.toFixed(digits);
};

const fmtCi = (ci?: number[] | null, digits = 2): string => {
  if (!ci || ci.length < 2) return 'N/A';
  return `[${ci[0].toFixed(digits)}, ${ci[1].toFixed(digits)}]`;
};

export const TrafficScenariosTab: React.FC<TrafficScenariosTabProps> = ({ data }) => {
  const availableMultipliers = Object.keys(data.experiment_b_by_demand || {}).sort();
  const defaultDemand = availableMultipliers.includes('0.8') ? '0.8' : (availableMultipliers[0] || '0.8');
  const [selectedDemand, setSelectedDemand] = useState<string>(defaultDemand);

  const expB = data.experiment_b_by_demand?.[selectedDemand];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Methodological Disclosure Box */}
      <div className="glass-panel" style={{ padding: '16px 20px', borderColor: 'rgba(245, 158, 11, 0.3)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#fbbf24', fontWeight: 700, fontSize: '0.88rem', marginBottom: '6px' }}>
          <AlertTriangle size={16} />
          <span>Statistical &amp; Scope Disclosures (S3.1 Paired Grid)</span>
        </div>
        <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'flex', flexDirection: 'column', gap: '4px' }}>
          {data.methodological_notes.map((note, idx) => (
            <li key={idx}>{note}</li>
          ))}
        </ul>
      </div>

      {/* 1. Full 17-Cell Disruption Grid */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Activity size={18} color="#38bdf8" />
            <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
              SUMO Corridor Disruption Grid ({data.grid_cells.length} Evaluated Cells, 0.8x Operating Point)
            </h3>
          </div>
          <span style={{ fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
            All {data.grid_cells.length} pre-specified cells shown (including non-significant / zero-E cells)
          </span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                <th style={{ padding: '8px' }}>Edge (Role / Lanes)</th>
                <th style={{ padding: '8px' }}>Scenario &amp; Severity</th>
                <th style={{ padding: '8px' }}>Baseline / Disrupted (veh-hrs)</th>
                <th style={{ padding: '8px' }}>Paired &Delta; Mean [t-95% CI]</th>
                <th style={{ padding: '8px' }}>Sign p / Wilcoxon p</th>
                <th style={{ padding: '8px' }}>Distinguishable Flag</th>
                <th style={{ padding: '8px' }}>Normalised E</th>
              </tr>
            </thead>
            <tbody>
              {data.grid_cells.map((cell) => {
                const isSig = Boolean(cell.distinguishable_from_noise);
                return (
                  <tr
                    key={`${cell.edge_id}-${cell.scenario_type}-${cell.severity}`}
                    style={{
                      borderBottom: '1px solid var(--border-subtle)',
                      background: isSig ? 'rgba(56, 189, 248, 0.05)' : 'transparent'
                    }}
                  >
                    <td style={{ padding: '8px' }}>
                      <div style={{ fontWeight: 600, color: '#f8fafc' }}>{cell.edge_id}</div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                        {cell.edge_role || 'corridor'} ({cell.lanes ?? '?'}L)
                      </div>
                    </td>
                    <td style={{ padding: '8px' }}>
                      <div>{cell.scenario_type}</div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>{cell.severity}</div>
                    </td>
                    <td style={{ padding: '8px', color: 'var(--text-secondary)' }}>
                      {fmtVal(cell.baseline_mean_veh_hrs, 2)} &rarr; {fmtVal(cell.disrupted_mean_veh_hrs, 2)}
                    </td>
                    <td style={{ padding: '8px' }}>
                      <div style={{ fontWeight: 600, color: (cell.paired_delta_mean_veh_hrs ?? 0) > 0 ? '#f8fafc' : 'var(--text-secondary)' }}>
                        {cell.paired_delta_mean_veh_hrs !== null && cell.paired_delta_mean_veh_hrs !== undefined
                          ? `${cell.paired_delta_mean_veh_hrs >= 0 ? '+' : ''}${cell.paired_delta_mean_veh_hrs.toFixed(2)}`
                          : 'N/A'}
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{fmtCi(cell.paired_ci_95, 2)}</div>
                    </td>
                    <td style={{ padding: '8px', color: 'var(--text-secondary)' }}>
                      {fmtVal(cell.sign_test_p, 4)} / {fmtVal(cell.wilcoxon_p, 4)}
                    </td>
                    <td style={{ padding: '8px' }}>
                      <span style={{
                        display: 'inline-block',
                        fontSize: '0.68rem',
                        fontWeight: 700,
                        padding: '2px 7px',
                        borderRadius: '999px',
                        background: isSig ? 'rgba(16, 185, 129, 0.16)' : 'rgba(100, 116, 139, 0.2)',
                        color: isSig ? '#34d399' : '#94a3b8',
                        border: `1px solid ${isSig ? 'rgba(16, 185, 129, 0.35)' : 'rgba(148, 163, 184, 0.25)'}`
                      }}>
                        {cell.noise_label || (isSig ? 'distinguishable from noise' : 'not distinguishable from noise')}
                      </span>
                    </td>
                    <td style={{ padding: '8px', fontWeight: 700, color: (cell.exposure_E ?? 0) > 0 ? '#38bdf8' : 'var(--text-muted)' }}>
                      {fmtVal(cell.exposure_E, 4)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* 2. Experiment B Ordering with Demand Selector */}
      <section className="glass-panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', marginBottom: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <Layers size={18} color="#8b5cf6" />
              <h3 style={{ fontSize: '1.05rem', color: '#f8fafc' }}>
                Experiment B: Illustrative Priority Re-Ordering (Placed Hypothetical Issues)
              </h3>
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '4px' }}>
              Illustrates mechanism using 8 placed hypothetical issues; issue ordering changes with demand level (e.g., <code>ISS-01</code> shifts rank across 0.7x, 0.8x, and 0.9x).
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>Demand Multiplier:</span>
            {availableMultipliers.map((mult) => (
              <button
                key={mult}
                className={`btn btn-sm ${selectedDemand === mult ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => setSelectedDemand(mult)}
              >
                {mult}x {mult === '0.8' ? '(Primary)' : ''}
              </button>
            ))}
          </div>
        </div>

        {expB ? (
          <>
            <div style={{
              display: 'flex',
              gap: '16px',
              flexWrap: 'wrap',
              fontSize: '0.8rem',
              color: 'var(--text-secondary)',
              marginBottom: '12px',
              padding: '10px 12px',
              borderRadius: '10px',
              background: 'rgba(255, 255, 255, 0.03)'
            }}>
              <span>Demand Rate: <strong style={{ color: '#f8fafc' }}>{expB.hourly_demand_rate_veh_hr ?? 'N/A'} veh/h</strong></span>
              <span>Spearman &rho; (Static vs Traffic Rank): <strong style={{ color: '#f8fafc' }}>{fmtVal(expB.spearman_rho, 4)}</strong></span>
              <span>Static Order: <code>{expB.static_ordering_ids.join(' > ')}</code></span>
              <span>Traffic Order: <code>{expB.traffic_ordering_ids.join(' > ')}</code></span>
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                    <th style={{ padding: '8px' }}>Traffic Rank</th>
                    <th style={{ padding: '8px' }}>Static Rank (Shift)</th>
                    <th style={{ padding: '8px' }}>Issue (Placed Hypothetical)</th>
                    <th style={{ padding: '8px' }}>Edge / Scenario</th>
                    <th style={{ padding: '8px' }}>Static Score (E=0.5)</th>
                    <th style={{ padding: '8px' }}>Traffic E / Score</th>
                    <th style={{ padding: '8px' }}>Noise Status</th>
                  </tr>
                </thead>
                <tbody>
                  {expB.issues_ranked_by_traffic.map((item) => (
                    <tr key={item.issue_id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td style={{ padding: '8px', fontWeight: 700, color: '#38bdf8' }}>#{item.traffic_rank ?? '-'}</td>
                      <td style={{ padding: '8px' }}>
                        #{item.static_rank ?? '-'}{' '}
                        {typeof item.rank_shift === 'number' && item.rank_shift !== 0 && (
                          <span style={{
                            fontSize: '0.72rem',
                            fontWeight: 700,
                            color: item.rank_shift > 0 ? '#34d399' : '#fb7185'
                          }}>
                            ({item.rank_shift > 0 ? `+${item.rank_shift}` : item.rank_shift})
                          </span>
                        )}
                      </td>
                      <td style={{ padding: '8px' }}>
                        <div style={{ fontWeight: 600, color: '#f8fafc' }}>{item.issue_id}</div>
                        <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>{item.title}</div>
                      </td>
                      <td style={{ padding: '8px', color: 'var(--text-secondary)' }}>
                        <div>{item.edge_id}</div>
                        <div style={{ fontSize: '0.72rem' }}>{item.scenario_type}: {item.severity_key}</div>
                      </td>
                      <td style={{ padding: '8px' }}>{fmtVal(item.static_priority_score, 1)}</td>
                      <td style={{ padding: '8px' }}>
                        <strong style={{ color: '#f8fafc' }}>{fmtVal(item.traffic_priority_score, 1)}</strong>{' '}
                        <span style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>(E={fmtVal(item.traffic_exposure_E, 4)})</span>
                      </td>
                      <td style={{ padding: '8px', fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                        {item.noise_label}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p style={{ color: 'var(--text-muted)', fontSize: '0.84rem' }}>No Experiment B data available for this multiplier.</p>
        )}
      </section>
    </div>
  );
};
