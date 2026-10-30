import React, { useState, useEffect } from 'react';
import { ZoneComparisonResponse, ZoneComparisonItem } from '../types';
import { api } from '../api';
import {
  Info, ArrowUpDown, ArrowUp, ArrowDown, Shield, AlertTriangle,
  CheckCircle2, RotateCcw, Clock, Star, Activity, HelpCircle,
  Layers, BarChart2, Check, Radio
} from 'lucide-react';

type SortKey =
  | 'zone_name'
  | 'n_issues'
  | 'verified_fix_rate'
  | 'reopen_rate'
  | 'sla_compliance'
  | 'median_ack_hours'
  | 'median_resolve_overall'
  | 'mean_rating'
  | 'backlog_total';

type RateType = 'verified_fix' | 'reopen' | 'sla';

export const ZoneComparisonView: React.FC = () => {
  const [data, setData] = useState<ZoneComparisonResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Sorting state
  const [sortKey, setSortKey] = useState<SortKey>('zone_name');
  const [sortAsc, setSortAsc] = useState<boolean>(true);

  // Active Funnel Plot tab
  const [activeFunnelRate, setActiveFunnelRate] = useState<RateType>('sla');
  const [hoveredZone, setHoveredZone] = useState<ZoneComparisonItem | null>(null);

  // Tooltip helper state
  const [activeTooltip, setActiveTooltip] = useState<string | null>(null);

  useEffect(() => {
    loadData();
  }, []);

  const loadData = async () => {
    try {
      setLoading(true);
      const res = await api.getZoneComparison();
      setData(res);
      setError(null);
    } catch (err: any) {
      console.error('Failed to load zone comparison', err);
      setError(err.message || 'Failed to load comparative analytics');
    } finally {
      setLoading(false);
    }
  };

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(true);
    }
  };

  const getSortValue = (item: ZoneComparisonItem, key: SortKey): any => {
    switch (key) {
      case 'zone_name':
        return item.zone_name;
      case 'n_issues':
        return item.n_issues;
      case 'verified_fix_rate':
        return item.verified_fix_rate;
      case 'reopen_rate':
        return item.reopen_rate;
      case 'sla_compliance':
        return item.sla_compliance;
      case 'median_ack_hours':
        return item.median_ack_hours ?? 999999;
      case 'median_resolve_overall':
        return item.median_resolve_hours.overall ?? 999999;
      case 'mean_rating':
        return item.mean_rating ?? -1;
      case 'backlog_total':
        return (
          item.backlog_by_age_band.under_24h +
          item.backlog_by_age_band['24h_to_72h'] +
          item.backlog_by_age_band.over_72h
        );
      default:
        return 0;
    }
  };

  const sortedZones = data
    ? [...data.zones].sort((a, b) => {
        const valA = getSortValue(a, sortKey);
        const valB = getSortValue(b, sortKey);
        if (typeof valA === 'string') {
          return sortAsc ? valA.localeCompare(valB) : valB.localeCompare(valA);
        }
        return sortAsc ? valA - valB : valB - valA;
      })
    : [];

  const getFunnelBadge = (flag: 'above_band' | 'within_band' | 'below_band', rateName: string) => {
    if (flag === 'within_band') {
      return (
        <span
          style={{
            fontSize: '0.66rem',
            padding: '2px 6px',
            borderRadius: '4px',
            background: 'rgba(16, 185, 129, 0.15)',
            color: '#34d399',
            border: '1px solid rgba(16, 185, 129, 0.3)',
            fontWeight: 700
          }}
          title="Within 95% expected binomial control limits"
        >
          Within Band
        </span>
      );
    }
    if (flag === 'above_band') {
      const isGood = rateName !== 'reopen';
      return (
        <span
          style={{
            fontSize: '0.66rem',
            padding: '2px 6px',
            borderRadius: '4px',
            background: isGood ? 'rgba(56, 189, 248, 0.15)' : 'rgba(244, 63, 94, 0.15)',
            color: isGood ? '#38bdf8' : '#fda4af',
            border: `1px solid ${isGood ? 'rgba(56, 189, 248, 0.4)' : 'rgba(244, 63, 94, 0.4)'}`,
            fontWeight: 700
          }}
          title="Above 95% expected binomial control limits"
        >
          Above Band
        </span>
      );
    }
    const isBad = rateName !== 'reopen';
    return (
      <span
        style={{
          fontSize: '0.66rem',
          padding: '2px 6px',
          borderRadius: '4px',
          background: isBad ? 'rgba(244, 63, 94, 0.15)' : 'rgba(56, 189, 248, 0.15)',
          color: isBad ? '#fda4af' : '#38bdf8',
          border: `1px solid ${isBad ? 'rgba(244, 63, 94, 0.4)' : 'rgba(56, 189, 248, 0.4)'}`,
          fontWeight: 700
        }}
        title="Below 95% expected binomial control limits"
      >
        Below Band
      </span>
    );
  };

  // Funnel Plot SVG Renderer
  const renderFunnelPlot = (rateType: RateType) => {
    if (!data) return null;

    let cityAvg = 0;
    let label = '';
    let getRate = (z: ZoneComparisonItem) => 0;
    let getSampleN = (z: ZoneComparisonItem) => 1;
    let getCi = (z: ZoneComparisonItem): [number, number] => [0, 0];
    let getFunnel = (z: ZoneComparisonItem) => 'within_band';

    if (rateType === 'verified_fix') {
      cityAvg = data.city_averages.verified_fix_rate;
      label = 'Citizen Verified Fix Rate';
      getRate = (z) => z.verified_fix_rate;
      getSampleN = (z) => Math.max(1, z.n_resolved > 0 ? z.n_resolved : z.n_issues);
      getCi = (z) => z.verified_fix_ci;
      getFunnel = (z) => z.verified_fix_funnel;
    } else if (rateType === 'reopen') {
      cityAvg = data.city_averages.reopen_rate;
      label = 'Citizen Reopen / Dispute Rate';
      getRate = (z) => z.reopen_rate;
      getSampleN = (z) => Math.max(1, z.n_issues);
      getCi = (z) => z.reopen_ci;
      getFunnel = (z) => z.reopen_funnel;
    } else {
      cityAvg = data.city_averages.sla_compliance;
      label = 'Statutory SLA Compliance Rate';
      getRate = (z) => z.sla_compliance;
      getSampleN = (z) => Math.max(1, z.n_resolved > 0 ? z.n_resolved : z.n_issues);
      getCi = (z) => z.sla_compliance_ci;
      getFunnel = (z) => z.sla_compliance_funnel;
    }

    // Chart dimensions
    const svgWidth = 720;
    const svgHeight = 320;
    const padLeft = 60;
    const padRight = 40;
    const padTop = 30;
    const padBottom = 45;
    const plotWidth = svgWidth - padLeft - padRight;
    const plotHeight = svgHeight - padTop - padBottom;

    // X-axis: n from 1 to maxN (at least 30)
    const maxDataN = Math.max(...data.zones.map(getSampleN), 10);
    const xMax = Math.max(30, maxDataN + 5);

    const scaleX = (nVal: number) => padLeft + (Math.min(nVal, xMax) / xMax) * plotWidth;
    const scaleY = (rateVal: number) => padTop + (1.0 - Math.max(0, Math.min(100, rateVal)) / 100.0) * plotHeight;

    // Generate Funnel Control Band curve points
    const p0 = cityAvg / 100.0;
    const zCrit = 1.95996;
    const upperPoints: Array<[number, number]> = [];
    const lowerPoints: Array<[number, number]> = [];

    const stepCount = 50;
    for (let i = 1; i <= stepCount; i++) {
      const nStep = Math.max(1, (i / stepCount) * xMax);
      let upperPct = 100.0;
      let lowerPct = 0.0;
      if (p0 > 0 && p0 < 1) {
        const se = Math.sqrt((p0 * (1 - p0)) / nStep);
        lowerPct = Math.max(0.0, (p0 - zCrit * se) * 100.0);
        upperPct = Math.min(100.0, (p0 + zCrit * se) * 100.0);
      } else if (p0 >= 1.0) {
        lowerPct = 100.0;
        upperPct = 100.0;
      } else {
        lowerPct = 0.0;
        upperPct = 0.0;
      }
      upperPoints.push([scaleX(nStep), scaleY(upperPct)]);
      lowerPoints.push([scaleX(nStep), scaleY(lowerPct)]);
    }

    const bandPathD =
      `M ${upperPoints[0][0]} ${upperPoints[0][1]} ` +
      upperPoints.map((pt) => `L ${pt[0]} ${pt[1]}`).join(' ') +
      lowerPoints
        .slice()
        .reverse()
        .map((pt) => ` L ${pt[0]} ${pt[1]}`)
        .join(' ') +
      ' Z';

    const cityAvgY = scaleY(cityAvg);

    return (
      <div style={{ position: 'relative' }}>
        <svg
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          style={{ width: '100%', height: 'auto', background: 'rgba(7, 10, 18, 0.65)', borderRadius: '14px', border: '1px solid rgba(255, 255, 255, 0.08)' }}
        >
          {/* Grid lines */}
          {[0, 25, 50, 75, 100].map((gridVal) => {
            const y = scaleY(gridVal);
            return (
              <g key={gridVal}>
                <line x1={padLeft} y1={y} x2={padLeft + plotWidth} y2={y} stroke="rgba(255, 255, 255, 0.07)" strokeDasharray="3 3" />
                <text x={padLeft - 10} y={y + 4} fill="#64748b" fontSize="11" textAnchor="end" fontFamily="sans-serif">
                  {gridVal}%
                </text>
              </g>
            );
          })}

          {/* X-axis ticks */}
          {[5, 10, 15, 20, 25, 30].filter((nVal) => nVal <= xMax).map((nVal) => {
            const x = scaleX(nVal);
            return (
              <g key={nVal}>
                <line x1={x} y1={padTop + plotHeight} x2={x} y2={padTop + plotHeight + 6} stroke="rgba(255, 255, 255, 0.2)" />
                <text x={x} y={padTop + plotHeight + 20} fill="#64748b" fontSize="11" textAnchor="middle" fontFamily="sans-serif">
                  {nVal}
                </text>
              </g>
            );
          })}

          {/* Insufficient data vertical threshold line at n = 20 */}
          {20 <= xMax && (
            <g>
              <line
                x1={scaleX(20)}
                y1={padTop}
                x2={scaleX(20)}
                y2={padTop + plotHeight}
                stroke="rgba(234, 179, 8, 0.45)"
                strokeDasharray="4 4"
                strokeWidth="1.5"
              />
              <text x={scaleX(20) + 4} y={padTop + 14} fill="#facc15" fontSize="10" fontWeight="bold">
                n = 20 Threshold
              </text>
            </g>
          )}

          {/* Shaded 95% Binomial Control Band */}
          <path d={bandPathD} fill="rgba(56, 189, 248, 0.07)" stroke="rgba(56, 189, 248, 0.35)" strokeDasharray="4 3" strokeWidth="1.2" />

          {/* City Average horizontal center line */}
          <line
            x1={padLeft}
            y1={cityAvgY}
            x2={padLeft + plotWidth}
            y2={cityAvgY}
            stroke="#38bdf8"
            strokeWidth="2"
            strokeDasharray="6 4"
          />
          <text x={padLeft + plotWidth - 8} y={cityAvgY - 8} fill="#38bdf8" fontSize="11" textAnchor="end" fontWeight="bold">
            City Average: {cityAvg}%
          </text>

          {/* X Axis Label */}
          <text x={padLeft + plotWidth / 2} y={svgHeight - 8} fill="#94a3b8" fontSize="12" textAnchor="middle" fontWeight="600">
            Zone Sample Size (n observations)
          </text>

          {/* Y Axis Label */}
          <text
            x={-padTop - plotHeight / 2}
            y={18}
            fill="#94a3b8"
            fontSize="12"
            textAnchor="middle"
            fontWeight="600"
            transform="rotate(-90)"
          >
            {label} (%)
          </text>

          {/* Data Points for each Zone */}
          {data.zones.map((zone) => {
            const zn = getSampleN(zone);
            const zRate = getRate(zone);
            const cx = scaleX(zn);
            const cy = scaleY(zRate);
            const funnel = getFunnel(zone);

            let ptColor = '#10b981'; // within
            if (funnel === 'above_band') ptColor = rateType === 'reopen' ? '#f43f5e' : '#38bdf8';
            if (funnel === 'below_band') ptColor = rateType === 'reopen' ? '#38bdf8' : '#f43f5e';

            const isHovered = hoveredZone?.zone_id === zone.zone_id;

            return (
              <g
                key={zone.zone_id}
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setHoveredZone(zone)}
                onMouseLeave={() => setHoveredZone(null)}
              >
                {isHovered && (
                  <circle cx={cx} cy={cy} r={14} fill={ptColor} opacity="0.25" className="pulse-dot" />
                )}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isHovered ? 8 : 6}
                  fill={ptColor}
                  stroke="#ffffff"
                  strokeWidth={isHovered ? 2.5 : 1.5}
                />
                <text
                  x={cx}
                  y={cy - 10}
                  fill="#f8fafc"
                  fontSize="10"
                  textAnchor="middle"
                  fontWeight="bold"
                  style={{ pointerEvents: 'none', textShadow: '0 1px 3px rgba(0,0,0,0.8)' }}
                >
                  {zone.zone_name.split(' ')[0]}
                </text>
              </g>
            );
          })}
        </svg>

        {/* Hover Tooltip Overlay */}
        {hoveredZone && (
          <div
            style={{
              position: 'absolute',
              top: '16px',
              right: '20px',
              background: 'rgba(15, 23, 42, 0.95)',
              border: '1px solid rgba(56, 189, 248, 0.4)',
              borderRadius: '10px',
              padding: '12px 16px',
              boxShadow: '0 10px 25px rgba(0,0,0,0.6)',
              fontSize: '0.8rem',
              color: '#f8fafc',
              pointerEvents: 'none',
              maxWidth: '260px',
              zIndex: 10
            }}
          >
            <div style={{ fontWeight: 800, color: '#38bdf8', marginBottom: '4px' }}>
              {hoveredZone.zone_name}
            </div>
            <div style={{ color: '#cbd5e1', marginBottom: '2px' }}>
              Sample: <b>n = {getSampleN(hoveredZone)}</b> {hoveredZone.insufficient_data && <span style={{ color: '#fbbf24' }}>(n &lt; 20)</span>}
            </div>
            <div style={{ color: '#cbd5e1', marginBottom: '2px' }}>
              Observed Rate: <b>{getRate(hoveredZone)}%</b>
            </div>
            <div style={{ color: '#94a3b8', marginBottom: '4px' }}>
              95% Wilson CI: [{getCi(hoveredZone)[0]}% – {getCi(hoveredZone)[1]}%]
            </div>
            <div>
              Funnel Position: {getFunnelBadge(getFunnel(hoveredZone) as any, rateType)}
            </div>
          </div>
        )}
      </div>
    );
  };

  if (loading) {
    return (
      <div style={{ padding: '60px 20px', textAlign: 'center' }}>
        <div className="spinner" style={{ margin: '0 auto 16px auto', width: '36px', height: '36px' }} />
        <p style={{ color: 'var(--text-muted)' }}>Calculating Wilson score intervals and 95% binomial funnel bands...</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div style={{ padding: '60px 20px', textAlign: 'center' }}>
        <AlertTriangle size={36} color="#f43f5e" style={{ margin: '0 auto 12px auto' }} />
        <h3 style={{ color: '#f8fafc', marginBottom: '8px' }}>Failed to Load Comparative Analytics</h3>
        <p style={{ color: '#fda4af', marginBottom: '18px' }}>{error}</p>
        <button className="btn btn-secondary btn-sm" onClick={loadData}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: '1280px', margin: '0 auto', padding: '28px 20px' }} className="animate-fade-in">
      {/* Header */}
      <div style={{ marginBottom: '20px' }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', color: '#00f0ff', fontSize: '0.8rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '8px' }}>
          <Layers size={16} /> Stage 12 Municipal Comparative Intelligence
        </div>
        <h1 style={{ fontSize: '2.1rem', color: '#f8fafc', marginBottom: '8px' }}>
          Cross-Sector Operational Comparison
        </h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.98rem', maxWidth: '960px' }}>
          Empirical comparison of municipal response capabilities across pilot sectors. Enforces Wilson 95% confidence intervals, binomial funnel control limits, and explicit small-sample suppression ($n &lt; 20$) to guarantee statistical validity without composite gamification.
        </p>
      </div>

      {/* 1. Mandatory Synthetic / Demo Data Banner */}
      <div style={{
        padding: '14px 18px',
        borderRadius: '12px',
        background: 'rgba(120, 53, 15, 0.4)',
        border: '1px solid rgba(245, 158, 11, 0.5)',
        color: '#fef08a',
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        marginBottom: '16px',
        fontSize: '0.85rem'
      }}>
        <Radio size={18} color="#fde047" className="spin" style={{ animationDuration: '4s', flexShrink: 0 }} />
        <span>
          <b>Academic Evaluation Notice:</b> All municipal defect timelines, citizen verification records, and SLA durations displayed on this page are <b>synthetic or demo evaluation scenarios</b>. Boundaries represent approximate study sectors, not official GBA statutory wards.
        </span>
      </div>

      {/* 2. Mandatory Comparative Sorting Caveat Banner */}
      <div style={{
        padding: '14px 18px',
        borderRadius: '12px',
        background: 'rgba(99, 102, 241, 0.12)',
        border: '1px solid rgba(99, 102, 241, 0.4)',
        color: '#c7d2fe',
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        marginBottom: '24px',
        fontSize: '0.85rem'
      }}>
        <AlertTriangle size={18} color="#818cf8" style={{ flexShrink: 0 }} />
        <span>
          <b>Scientific Governance Caveat:</b> Sorting by any single operational metric isolates one dimension of field response without adjusting for road hierarchy, defect complexity, or ward population density. <b>No overall ranking, composite score, or officer names are computed</b>, in strict adherence to Stage 12 guidelines.
        </span>
      </div>

      {/* Citywide Benchmark Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '16px', marginBottom: '28px' }}>
        <div className="glass-panel" style={{ padding: '18px 20px' }}>
          <div style={{ fontSize: '0.78rem', color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '4px' }}>
            City Benchmark: Verified Fix Rate
          </div>
          <div style={{ fontSize: '1.8rem', fontWeight: 800, color: '#34d399' }}>
            {data.city_averages.verified_fix_rate}%
          </div>
          <div style={{ fontSize: '0.74rem', color: '#94a3b8', marginTop: '4px' }}>
            Proportion of closed repairs verified satisfactory on the ground by citizens.
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '18px 20px' }}>
          <div style={{ fontSize: '0.78rem', color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '4px' }}>
            City Benchmark: Citizen Reopen Rate
          </div>
          <div style={{ fontSize: '1.8rem', fontWeight: 800, color: data.city_averages.reopen_rate > 10 ? '#fb7185' : '#38bdf8' }}>
            {data.city_averages.reopen_rate}%
          </div>
          <div style={{ fontSize: '0.74rem', color: '#94a3b8', marginTop: '4px' }}>
            Rate of repair disputed by reporting citizens due to recurrence or substandard execution.
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '18px 20px' }}>
          <div style={{ fontSize: '0.78rem', color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '4px' }}>
            City Benchmark: Statutory SLA Compliance
          </div>
          <div style={{ fontSize: '1.8rem', fontWeight: 800, color: '#38bdf8' }}>
            {data.city_averages.sla_compliance}%
          </div>
          <div style={{ fontSize: '0.74rem', color: '#94a3b8', marginTop: '4px' }}>
            Resolved before category deadline (24h–120h).
          </div>
        </div>
      </div>

      {/* Funnel Plot Section */}
      <div className="glass-panel" style={{ padding: '24px', marginBottom: '32px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '14px', marginBottom: '18px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <BarChart2 size={20} color="#38bdf8" />
              <h2 style={{ fontSize: '1.35rem', color: '#f8fafc' }}>
                Statistical Funnel Plot (Spiegelhalter Control Limits)
              </h2>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.86rem', marginTop: '4px' }}>
              Visualizes observed rates against sample size ($n$). The shaded corridor represents the <b>95% binomial control band</b>. Points inside the band exhibit expected random variation from the city baseline; points outside represent genuine statistical outliers ($p &lt; 0.05$).
            </p>
          </div>

          {/* Rate Selector Tabs */}
          <div style={{ display: 'flex', gap: '6px', background: 'rgba(255, 255, 255, 0.04)', padding: '4px', borderRadius: '10px' }}>
            <button
              className={`btn btn-sm ${activeFunnelRate === 'sla' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setActiveFunnelRate('sla')}
            >
              SLA Compliance
            </button>
            <button
              className={`btn btn-sm ${activeFunnelRate === 'verified_fix' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setActiveFunnelRate('verified_fix')}
            >
              Verified Fix Rate
            </button>
            <button
              className={`btn btn-sm ${activeFunnelRate === 'reopen' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setActiveFunnelRate('reopen')}
            >
              Citizen Reopen Rate
            </button>
          </div>
        </div>

        {renderFunnelPlot(activeFunnelRate)}

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '12px', fontSize: '0.74rem', color: '#94a3b8', flexWrap: 'wrap', gap: '8px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#10b981', display: 'inline-block' }} /> Within 95% Band
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#38bdf8', display: 'inline-block' }} /> Above 95% Band
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#f43f5e', display: 'inline-block' }} /> Below 95% Band
            </span>
          </div>
          <div>
            Dotted line = City Average &bull; Shaded corridor = 95% binomial limits ($z = 1.96$)
          </div>
        </div>
      </div>

      {/* Side-by-Side Comparison Table */}
      <div className="glass-panel" style={{ padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <h2 style={{ fontSize: '1.35rem', color: '#f8fafc' }}>
              Sector Operational Response Matrix
            </h2>
            <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
              Click any column header to sort. Hover over (<HelpCircle size={12} style={{ display: 'inline', verticalAlign: 'middle' }} />) for metric definitions.
            </div>
          </div>

          <div style={{ fontSize: '0.78rem', color: '#38bdf8', background: 'rgba(56, 189, 248, 0.1)', padding: '6px 12px', borderRadius: '8px', border: '1px solid rgba(56, 189, 248, 0.25)' }}>
            Currently sorted by: <b>{sortKey.replace(/_/g, ' ')}</b> ({sortAsc ? 'Ascending' : 'Descending'})
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(255, 255, 255, 0.12)', color: '#94a3b8' }}>
                {/* Zone */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('zone_name')}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Pilot Sector</span>
                    <ArrowUpDown size={12} />
                  </div>
                </th>

                {/* Sample Size */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('n_issues')}
                  title="Total canonical defects tracked in sector"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Sample (n)</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Verified Fix Rate */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('verified_fix_rate')}
                  title="Proportion of closed defects verified by citizens (Wilson 95% CI)"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Verified Fix %</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Reopen Rate */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('reopen_rate')}
                  title="Proportion of repairs disputed by citizens (Wilson 95% CI)"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Reopen %</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* SLA Compliance */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('sla_compliance')}
                  title="Proportion resolved within statutory category deadline"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>SLA Compliance</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Median Ack Hours */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('median_ack_hours')}
                  title="Median hours from citizen report to municipal intake"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Median Ack</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Median Resolve Hours (Stratified) */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('median_resolve_overall')}
                  title="Median hours to complete repair on ground, stratified by defect hazard level"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Median Resolve (Stratified)</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Citizen Rating */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('mean_rating')}
                  title="Average star rating (1-5) and response rate"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Rating (Mean)</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>

                {/* Backlog By Age Band */}
                <th
                  style={{ padding: '12px 10px', cursor: 'pointer', whiteSpace: 'nowrap' }}
                  onClick={() => handleSort('backlog_total')}
                  title="Active unresolved tickets stratified by age (<24h, 24-72h, >72h)"
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>Backlog by Age</span>
                    <ArrowUpDown size={12} />
                    <HelpCircle size={12} color="#64748b" />
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              {sortedZones.map((zone) => {
                const totalBacklog =
                  zone.backlog_by_age_band.under_24h +
                  zone.backlog_by_age_band['24h_to_72h'] +
                  zone.backlog_by_age_band.over_72h;

                return (
                  <tr
                    key={zone.zone_id}
                    style={{
                      borderBottom: '1px solid rgba(255, 255, 255, 0.06)',
                      background: hoveredZone?.zone_id === zone.zone_id ? 'rgba(56, 189, 248, 0.05)' : 'transparent',
                      transition: 'background 0.15s ease'
                    }}
                    onMouseEnter={() => setHoveredZone(zone)}
                    onMouseLeave={() => setHoveredZone(null)}
                  >
                    {/* Zone Name */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#f8fafc' }}>{zone.zone_name}</div>
                      <div style={{ fontSize: '0.72rem', color: '#64748b' }}>{zone.corporation}</div>
                    </td>

                    {/* Sample Size n */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#cbd5e1' }}>n = {zone.n_issues}</div>
                      <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                        {zone.n_resolved} resolved
                      </div>
                      {zone.insufficient_data && (
                        <div style={{
                          marginTop: '4px',
                          display: 'inline-block',
                          fontSize: '0.64rem',
                          background: 'rgba(234, 179, 8, 0.15)',
                          color: '#fbbf24',
                          padding: '1px 5px',
                          borderRadius: '4px',
                          fontWeight: 700,
                          border: '1px solid rgba(234, 179, 8, 0.3)'
                        }}>
                          insufficient data (n &lt; 20)
                        </div>
                      )}
                    </td>

                    {/* Verified Fix Rate */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#34d399', fontSize: '0.88rem' }}>
                        {zone.verified_fix_rate}%
                      </div>
                      <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                        95% CI: [{zone.verified_fix_ci[0]}% – {zone.verified_fix_ci[1]}%]
                      </div>
                      <div style={{ marginTop: '3px' }}>
                        {getFunnelBadge(zone.verified_fix_funnel, 'verified_fix')}
                      </div>
                    </td>

                    {/* Reopen Rate */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: zone.reopen_rate > 0 ? '#fb7185' : '#34d399', fontSize: '0.88rem' }}>
                        {zone.reopen_rate}%
                      </div>
                      <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                        95% CI: [{zone.reopen_ci[0]}% – {zone.reopen_ci[1]}%]
                      </div>
                      <div style={{ marginTop: '3px' }}>
                        {getFunnelBadge(zone.reopen_funnel, 'reopen')}
                      </div>
                    </td>

                    {/* SLA Compliance */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#38bdf8', fontSize: '0.88rem' }}>
                        {zone.sla_compliance}%
                      </div>
                      <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                        95% CI: [{zone.sla_compliance_ci[0]}% – {zone.sla_compliance_ci[1]}%]
                      </div>
                      <div style={{ marginTop: '3px' }}>
                        {getFunnelBadge(zone.sla_compliance_funnel, 'sla')}
                      </div>
                    </td>

                    {/* Median Ack Hours */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 600, color: '#f8fafc' }}>
                        {zone.median_ack_hours !== null ? `${zone.median_ack_hours}h` : 'N/A'}
                      </div>
                    </td>

                    {/* Median Resolve Hours (Stratified) */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#f8fafc', marginBottom: '4px' }}>
                        Overall: {zone.median_resolve_hours.overall !== null ? `${zone.median_resolve_hours.overall}h` : 'N/A'}
                      </div>
                      <div style={{ display: 'flex', gap: '4px', fontSize: '0.68rem', color: '#94a3b8' }}>
                        <span style={{ padding: '1px 4px', background: 'rgba(255,255,255,0.05)', borderRadius: '3px' }} title="Low Severity (<0.4)">
                          Low: {zone.median_resolve_hours.low !== null ? `${zone.median_resolve_hours.low}h` : '-'}
                        </span>
                        <span style={{ padding: '1px 4px', background: 'rgba(255,255,255,0.05)', borderRadius: '3px' }} title="Medium Severity (0.4-0.7)">
                          Med: {zone.median_resolve_hours.medium !== null ? `${zone.median_resolve_hours.medium}h` : '-'}
                        </span>
                        <span style={{ padding: '1px 4px', background: 'rgba(255,255,255,0.05)', borderRadius: '3px' }} title="High Severity (>=0.7)">
                          High: {zone.median_resolve_hours.high !== null ? `${zone.median_resolve_hours.high}h` : '-'}
                        </span>
                      </div>
                    </td>

                    {/* Mean Rating */}
                    <td style={{ padding: '14px 10px' }}>
                      {zone.mean_rating !== null ? (
                        <div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '3px', fontWeight: 700, color: '#fbbf24' }}>
                            <Star size={13} fill="#fbbf24" color="#fbbf24" />
                            <span>{zone.mean_rating} / 5.0</span>
                          </div>
                          <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>
                            {zone.n_ratings} ratings ({zone.feedback_response_rate}% response)
                          </div>
                        </div>
                      ) : (
                        <span style={{ color: '#64748b', fontStyle: 'italic', fontSize: '0.76rem' }}>
                          No ratings yet
                        </span>
                      )}
                    </td>

                    {/* Backlog By Age */}
                    <td style={{ padding: '14px 10px' }}>
                      <div style={{ fontWeight: 700, color: totalBacklog > 0 ? '#fda4af' : '#34d399' }}>
                        {totalBacklog} open
                      </div>
                      <div style={{ display: 'flex', gap: '3px', fontSize: '0.68rem', color: '#94a3b8', marginTop: '2px' }}>
                        <span title="Under 24 hours" style={{ color: '#38bdf8' }}>&lt;24h: {zone.backlog_by_age_band.under_24h}</span> &bull;
                        <span title="24 to 72 hours" style={{ color: '#fbbf24' }}>24-72h: {zone.backlog_by_age_band['24h_to_72h']}</span> &bull;
                        <span title="Over 72 hours" style={{ color: '#f43f5e' }}>&gt;72h: {zone.backlog_by_age_band.over_72h}</span>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
