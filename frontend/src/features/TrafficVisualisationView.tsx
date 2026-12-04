import React, { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Activity,
  AlertTriangle,
  FlaskConical,
  Info,
  Lock,
  Pause,
  Play,
  RotateCcw,
  ShieldAlert,
  Terminal,
} from 'lucide-react';
import { api, ApiHttpError } from '../api';
import {
  TrafficVizBundle,
  TrafficVizCorridor,
  TrafficVizSeedRun,
  TrafficVizSideSeries,
  TrafficVizVariant,
  User,
} from '../types';

interface TrafficVisualisationViewProps {
  currentUser: User | null;
  onLoginClick: () => void;
}

function formatSimClock(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${mins}:${secs.toString().padStart(2, '0')} min`;
}

function speedToColor(speedKmh: number | null, freeFlowKmh: number): string {
  if (speedKmh === null || speedKmh === undefined) return '#64748b';
  const ratio = freeFlowKmh > 0 ? speedKmh / freeFlowKmh : 1;
  if (ratio >= 0.7) return '#10b981';
  if (ratio >= 0.4) return '#f59e0b';
  return '#ef4444';
}

interface CorridorMapPaneProps {
  paneId: string;
  corridor: TrafficVizCorridor;
  series: TrafficVizSideSeries;
  pairId: 'pair_a' | 'pair_b';
  binIdx: number;
  highlightClosedEdge?: boolean;
  onViewportSync?: (center: L.LatLng, zoom: number, sourcePane: string) => void;
  externalViewport?: { center: L.LatLng; zoom: number; sourcePane: string } | null;
}

const CorridorMapPane: React.FC<CorridorMapPaneProps> = ({
  paneId,
  corridor,
  series,
  pairId,
  binIdx,
  highlightClosedEdge = false,
  onViewportSync,
  externalViewport,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const polylinesRef = useRef<Map<string, L.Polyline>>(new Map());
  const landmarksLayerRef = useRef<L.LayerGroup | null>(null);
  const syncingRef = useRef(false);
  const [tilesOffline, setTilesOffline] = useState(false);

  // Initialize Leaflet map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [12.987, 77.736],
      zoom: 14,
      zoomControl: true,
    });

    const tileLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    });

    let errCount = 0;
    tileLayer.on('tileerror', () => {
      errCount += 1;
      if (errCount >= 1) {
        tileLayer.setOpacity(0);
        setTilesOffline(true);
      }
    });
    tileLayer.on('tileload', () => {
      errCount = 0;
      tileLayer.setOpacity(1);
      setTilesOffline(false);
    });
    tileLayer.addTo(map);

    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      tileLayer.setOpacity(0);
      setTilesOffline(true);
    }

    // Draw 39 static edge polylines
    const polyMap = new Map<string, L.Polyline>();
    const allLatLngs: L.LatLngExpression[] = [];
    corridor.edge_ids.forEach((eid) => {
      const geom = corridor.edges[eid];
      if (!geom || !geom.coords.length) return;
      geom.coords.forEach((pt) => allLatLngs.push(pt));
      const isClosedEdge = highlightClosedEdge && eid === '139266402#0';
      const line = L.polyline(geom.coords, {
        color: '#64748b',
        weight: isClosedEdge ? 6 : 4,
        opacity: 0.92,
      });
      line.bindTooltip(`${eid} (free-flow ${geom.free_flow_kmh} km/h, ${geom.lanes} lanes)`, {
        sticky: true,
      });
      line.addTo(map);
      polyMap.set(eid, line);
    });
    polylinesRef.current = polyMap;

    if (allLatLngs.length > 0) {
      map.fitBounds(L.latLngBounds(allLatLngs).pad(0.08));
    }

    landmarksLayerRef.current = L.layerGroup().addTo(map);
    map.on('moveend zoomend', () => {
      if (syncingRef.current || !onViewportSync) return;
      onViewportSync(map.getCenter(), map.getZoom(), paneId);
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      polylinesRef.current.clear();
      landmarksLayerRef.current = null;
    };
  }, [corridor.edge_ids.length]);

  // Update landmarks whenever pair or closure highlight changes
  useEffect(() => {
    const layer = landmarksLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    corridor.landmarks
      .filter((lm) => lm.pairs.includes(pairId))
      .forEach((lm) => {
        const isClosed = lm.id === 'closed_lane';
        if (isClosed && !highlightClosedEdge) return;
        const marker = L.circleMarker([lm.lat, lm.lon], {
          radius: isClosed ? 7 : 5,
          color: isClosed ? '#ef4444' : '#38bdf8',
          fillColor: isClosed ? '#ef4444' : '#0f172a',
          fillOpacity: 0.95,
          weight: 2,
        });
        marker.bindTooltip(lm.label, {
          permanent: true,
          direction: 'top',
          offset: [0, -6],
          className: 'viz-landmark-tooltip',
        });
        layer.addLayer(marker);
      });
  }, [corridor.landmarks, pairId, highlightClosedEdge]);

  // Update edge colours in place when binIdx / scenario changes
  useEffect(() => {
    const row = series.edge_speeds_kmh[binIdx] || [];
    corridor.edge_ids.forEach((eid, idx) => {
      const poly = polylinesRef.current.get(eid);
      const geom = corridor.edges[eid];
      if (!poly || !geom) return;
      const spd = idx < row.length ? row[idx] : null;
      const color = speedToColor(spd, geom.free_flow_kmh);
      const isClosedEdge = highlightClosedEdge && eid === '139266402#0';
      poly.setStyle({
        color,
        weight: isClosedEdge ? 6 : 4,
        dashArray: isClosedEdge ? '6, 4' : undefined,
      });
      poly.setTooltipContent(
        `${eid}: ${spd !== null ? `${spd.toFixed(1)} km/h` : 'no vehicles in bin'} (free-flow ${geom.free_flow_kmh} km/h)`
      );
    });
  }, [corridor, series, binIdx, highlightClosedEdge]);

  // Synchronise pan/zoom from peer pane
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !externalViewport || externalViewport.sourcePane === paneId) return;
    syncingRef.current = true;
    map.setView(externalViewport.center, externalViewport.zoom, { animate: false });
    window.setTimeout(() => {
      syncingRef.current = false;
    }, 50);
  }, [externalViewport, paneId]);

  const delayVal = series.cum_delay_veh_h[binIdx] ?? 0;
  const speedVal = series.mean_speed_kmh[binIdx];
  const queueVal = series.longest_queue_m[binIdx] ?? 0;

  return (
    <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#f8fafc' }}>{series.title}</h3>
        <span style={{ fontSize: '0.72rem', color: '#94a3b8' }}>
          meas_window total: <strong style={{ color: '#e2e8f0' }}>{series.replay_meas_window_veh_h.toFixed(2)} veh-h</strong>
        </span>
      </div>

      {/* Map canvas with guaranteed offline plain fallback background */}
      <div
        style={{
          position: 'relative',
          height: '330px',
          borderRadius: '10px',
          overflow: 'hidden',
          border: '1px solid var(--border-subtle)',
          backgroundColor: '#0c1322',
          backgroundImage:
            'linear-gradient(rgba(148, 163, 184, 0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(148, 163, 184, 0.08) 1px, transparent 1px)',
          backgroundSize: '28px 28px',
        }}
      >
        <div
          ref={containerRef}
          style={{
            width: '100%',
            height: '100%',
            background: tilesOffline ? 'transparent' : undefined,
          }}
        />
        {tilesOffline && (
          <div
            style={{
              position: 'absolute',
              bottom: '8px',
              left: '8px',
              zIndex: 600,
              background: 'rgba(15, 23, 42, 0.88)',
              border: '1px solid rgba(148, 163, 184, 0.35)',
              color: '#cbd5e1',
              fontSize: '0.68rem',
              padding: '3px 8px',
              borderRadius: '6px',
            }}
          >
            Offline background (OSM tiles unavailable; corridor geometry &amp; speeds rendered directly)
          </div>
        )}
      </div>

      {/* Slider-driven counters */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: '8px' }}>
        <div style={{ background: 'rgba(255,255,255,0.03)', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Corridor delay so far</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#38bdf8' }}>{delayVal.toFixed(2)} veh-h</div>
        </div>
        <div style={{ background: 'rgba(255,255,255,0.03)', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Mean corridor speed</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#e2e8f0' }}>
            {speedVal !== null && speedVal !== undefined ? `${speedVal.toFixed(1)} km/h` : '—'}
          </div>
        </div>
        <div
          style={{ background: 'rgba(255,255,255,0.03)', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}
          title="Simulated 30s-bin peak edge queue length in meters (differs from stored vehicle-count estimates)"
        >
          <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Longest queue (m)</div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: '#fbbf24' }}>{queueVal.toFixed(1)} m</div>
        </div>
      </div>
    </div>
  );
};

interface DelayLineChartProps {
  seedRun: TrafficVizSeedRun;
  binIdx: number;
}

const DelayLineChart: React.FC<DelayLineChartProps> = ({ seedRun, binIdx }) => {
  const width = 760;
  const height = 210;
  const padL = 52;
  const padR = 20;
  const padT = 18;
  const padB = 34;

  const times = seedRun.bins_end_s;
  const leftVals = seedRun.left.cum_delay_veh_h;
  const rightVals = seedRun.right.cum_delay_veh_h;
  const maxVal = Math.max(1, ...leftVals, ...rightVals) * 1.08;
  const minT = times[0] ?? 930;
  const maxT = times[times.length - 1] ?? 4500;
  const spanT = Math.max(1, maxT - minT);

  const xOf = (t: number) => padL + ((t - minT) / spanT) * (width - padL - padR);
  const yOf = (v: number) => height - padB - (v / maxVal) * (height - padT - padB);

  const buildPath = (vals: number[]) =>
    vals
      .map((v, i) => `${i === 0 ? 'M' : 'L'}${xOf(times[i]).toFixed(1)},${yOf(v).toFixed(1)}`)
      .join(' ');

  const curT = times[binIdx] ?? minT;
  const curX = xOf(curT);
  const showMeasMarker = maxT > seedRun.meas_window_end_s;
  const measX = xOf(seedRun.meas_window_end_s);

  return (
    <div className="glass-panel" style={{ padding: '16px 20px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
        <div style={{ fontWeight: 700, fontSize: '0.92rem', color: '#f8fafc' }}>
          Cumulative Corridor Delay Over Simulated Time (veh-h)
        </div>
        <div style={{ display: 'flex', gap: '16px', fontSize: '0.76rem', color: '#cbd5e1' }}>
          <span><span style={{ color: '#94a3b8' }}>---</span> {seedRun.left.title}</span>
          <span><span style={{ color: '#38bdf8' }}>───</span> {seedRun.right.title}</span>
        </div>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto', display: 'block' }}>
        {/* Horizontal grid lines */}
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const val = maxVal * frac;
          const y = yOf(val);
          return (
            <g key={frac}>
              <line x1={padL} x2={width - padR} y1={y} y2={y} stroke="rgba(148,163,184,0.16)" strokeWidth="1" />
              <text x={padL - 6} y={y + 4} textAnchor="end" fontSize="10" fill="#94a3b8">
                {val.toFixed(1)}
              </text>
            </g>
          );
        })}

        {/* Optional meas_window end line (for S5a 90-min runs with 15-min drain tail) */}
        {showMeasMarker && (
          <g>
            <line
              x1={measX}
              x2={measX}
              y1={padT}
              y2={height - padB}
              stroke="rgba(245, 158, 11, 0.45)"
              strokeDasharray="4,4"
              strokeWidth="1.5"
            />
            <text x={measX + 4} y={padT + 11} fontSize="10" fill="#fbbf24">
              meas_window end (75m)
            </text>
          </g>
        )}

        {/* Paths */}
        <path d={buildPath(leftVals)} fill="none" stroke="#94a3b8" strokeWidth="2.2" strokeDasharray="6,4" />
        <path d={buildPath(rightVals)} fill="none" stroke="#38bdf8" strokeWidth="2.6" />

        {/* Current time cursor */}
        <line x1={curX} x2={curX} y1={padT} y2={height - padB} stroke="#f8fafc" strokeWidth="1.4" opacity="0.7" />
        <circle cx={curX} cy={yOf(leftVals[binIdx] ?? 0)} r="4" fill="#94a3b8" />
        <circle cx={curX} cy={yOf(rightVals[binIdx] ?? 0)} r="4.5" fill="#38bdf8" />

        {/* X axis ticks */}
        {[minT, minT + spanT * 0.5, maxT].map((tk, i) => (
          <text key={i} x={xOf(tk)} y={height - 10} textAnchor="middle" fontSize="10" fill="#94a3b8">
            {formatSimClock(tk)}
          </text>
        ))}
      </svg>
    </div>
  );
};

export const TrafficVisualisationView: React.FC<TrafficVisualisationViewProps> = ({
  currentUser,
  onLoginClick,
}) => {
  const isAuthorizedRole = currentUser?.role === 'zone_head' || currentUser?.role === 'admin';

  const [pairKey, setPairKey] = useState<'pair_a' | 'pair_b'>('pair_a');
  const [bundles, setBundles] = useState<Partial<Record<'pair_a' | 'pair_b', TrafficVizBundle>>>({});
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [selectedVariantId, setSelectedVariantId] = useState<string>('m0.8');
  const [selectedSeed, setSelectedSeed] = useState<number>(44);
  const [binIdx, setBinIdx] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [viewport, setViewport] = useState<{ center: L.LatLng; zoom: number; sourcePane: string } | null>(null);

  useEffect(() => {
    if (!isAuthorizedRole) {
      setErrorMsg(null);
      return;
    }
    if (bundles[pairKey]) {
      const b = bundles[pairKey]!;
      const firstVar = b.variants[0];
      setSelectedVariantId(firstVar.variant_id);
      setSelectedSeed(firstVar.default_seed);
      setBinIdx(0);
      setIsPlaying(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setErrorMsg(null);
    api
      .getTrafficVizBundle(pairKey)
      .then((res) => {
        if (cancelled) return;
        setBundles((prev) => ({ ...prev, [pairKey]: res }));
        const firstVar = res.variants[0];
        setSelectedVariantId(firstVar.variant_id);
        setSelectedSeed(firstVar.default_seed);
        setBinIdx(0);
        setIsPlaying(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiHttpError) {
          setErrorMsg(`HTTP ${err.status}: ${err.message}`);
        } else {
          setErrorMsg(err?.message || 'Failed to load traffic visualisation data.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [pairKey, isAuthorizedRole]);

  const activeBundle = bundles[pairKey] || null;
  const activeVariant: TrafficVizVariant | null = useMemo(() => {
    if (!activeBundle) return null;
    return activeBundle.variants.find((v) => v.variant_id === selectedVariantId) || activeBundle.variants[0] || null;
  }, [activeBundle, selectedVariantId]);

  const activeSeedRun: TrafficVizSeedRun | null = useMemo(() => {
    if (!activeVariant) return null;
    return activeVariant.seeds[String(selectedSeed)] || activeVariant.seeds[String(activeVariant.default_seed)] || null;
  }, [activeVariant, selectedSeed]);

  const maxBinIdx = activeSeedRun ? Math.max(0, activeSeedRun.bins_end_s.length - 1) : 0;

  // Playback loop
  useEffect(() => {
    if (!isPlaying || maxBinIdx === 0) return;
    const id = window.setInterval(() => {
      setBinIdx((prev) => {
        if (prev >= maxBinIdx) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 240);
    return () => window.clearInterval(id);
  }, [isPlaying, maxBinIdx]);

  if (!currentUser) {
    return (
      <div className="container" style={{ paddingTop: '48px', maxWidth: '720px' }}>
        <div className="glass-panel" style={{ padding: '32px', textAlign: 'center', display: 'flex', flexDirection: 'column', gap: '16px', alignItems: 'center' }}>
          <Lock size={38} color="#38bdf8" />
          <h2 style={{ margin: 0, fontFamily: 'var(--font-heading)', color: '#f8fafc' }}>Traffic Visualisation — Sign In Required</h2>
          <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.5 }}>
            Corridor simulation playback and scenario diagnostics are restricted to <strong>Zone Head</strong> and <strong>Admin</strong> accounts.
          </p>
          <button className="btn btn-primary" onClick={onLoginClick}>
            Sign In via Account / Persona Hub
          </button>
        </div>
      </div>
    );
  }

  if (!isAuthorizedRole) {
    return (
      <div className="container" style={{ paddingTop: '48px', maxWidth: '720px' }}>
        <div className="glass-panel" style={{ padding: '32px', textAlign: 'center', display: 'flex', flexDirection: 'column', gap: '14px', alignItems: 'center', borderColor: 'rgba(239, 68, 68, 0.35)' }}>
          <ShieldAlert size={38} color="#f87171" />
          <h2 style={{ margin: 0, fontFamily: 'var(--font-heading)', color: '#f8fafc' }}>403 &mdash; Restricted to Zone Head &amp; Admin</h2>
          <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            Signed in as <strong>{currentUser.full_name}</strong> (role: <code>{currentUser.role}</code>).
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="container" style={{ paddingTop: '24px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
      {/* Top Header & Honesty Labels */}
      <div className="glass-panel" style={{ padding: '18px 22px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <Activity size={22} color="#38bdf8" />
              <h1 style={{ margin: 0, fontSize: '1.45rem', fontFamily: 'var(--font-heading)', color: '#f8fafc' }}>
                Traffic Visualisation (Simulated SUMO Replay)
              </h1>
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '3px 10px',
                  borderRadius: '999px',
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  background: 'rgba(56, 189, 248, 0.16)',
                  color: '#38bdf8',
                  border: '1px solid rgba(56, 189, 248, 0.4)',
                }}
              >
                <FlaskConical size={13} />
                simulated (SUMO)
              </span>
            </div>
            <p style={{ margin: '6px 0 0', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
              {activeBundle
                ? `Recording of one simulated run (seed ${selectedSeed}, median-delay rule), not live. Selected run: ${activeSeedRun?.frequency_label || ''}`
                : 'Pre-exported 30-second-binned corridor speeds, delays, and queues across 39 Whitefield corridor links.'}
            </p>
          </div>

          {/* Scenario Pair Switcher */}
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <button
              className={`btn btn-sm ${pairKey === 'pair_a' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setPairKey('pair_a')}
            >
              Pair A: S3 Lane Closure (0.8x)
            </button>
            <button
              className={`btn btn-sm ${pairKey === 'pair_b' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setPairKey('pair_b')}
            >
              Pair B: S5a.2 Stagger (c=20 &amp; c=40)
            </button>
          </div>
        </div>

        {/* Speed Legend & Seed Rule */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', fontSize: '0.76rem', color: '#cbd5e1', borderTop: '1px solid var(--border-subtle)', paddingTop: '10px' }}>
          <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap', alignItems: 'center' }}>
            <span>Speed vs link free-flow:</span>
            <span><span style={{ color: '#10b981', fontWeight: 700 }}>■</span> &ge; 70%</span>
            <span><span style={{ color: '#f59e0b', fontWeight: 700 }}>■</span> 40–70%</span>
            <span><span style={{ color: '#ef4444', fontWeight: 700 }}>■</span> &lt; 40%</span>
            <span><span style={{ color: '#64748b', fontWeight: 700 }}>■</span> empty in bin</span>
          </div>
          {activeBundle && (
            <div style={{ color: 'var(--text-muted)' }}>
              <strong>Seed rule:</strong> {activeBundle.metadata.seed_rule}
            </div>
          )}
        </div>
      </div>

      {loading && (
        <div className="glass-panel" style={{ padding: '28px', textAlign: 'center', color: 'var(--text-secondary)' }}>
          Loading pre-exported SUMO visualisation bundle...
        </div>
      )}

      {errorMsg && (
        <div className="glass-panel" style={{ padding: '20px', borderColor: 'rgba(239, 68, 68, 0.4)', color: '#fca5a5', display: 'flex', gap: '10px', alignItems: 'center' }}>
          <AlertTriangle size={18} />
          <span>{errorMsg}</span>
        </div>
      )}

      {!loading && !errorMsg && activeBundle && activeVariant && activeSeedRun && (
        <>
          {/* Variant (c switch for Pair B) + Seed selector + Mandatory c=40 S5 Conclusion */}
          <div className="glass-panel" style={{ padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '14px' }}>
              {activeBundle.variants.length > 1 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: '0.8rem', fontWeight: 600, color: '#cbd5e1' }}>Gate capacity switch:</span>
                  {activeBundle.variants.map((v) => (
                    <button
                      key={v.variant_id}
                      className={`btn btn-sm ${v.variant_id === activeVariant.variant_id ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => {
                        setSelectedVariantId(v.variant_id);
                        setSelectedSeed(v.default_seed);
                        setBinIdx(0);
                        setIsPlaying(false);
                      }}
                    >
                      {v.label}
                    </button>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: '0.84rem', fontWeight: 600, color: '#e2e8f0' }}>{activeVariant.label}</div>
              )}

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '0.8rem', fontWeight: 600, color: '#cbd5e1' }}>Seed:</span>
                {activeVariant.seed_options.map((opt) => (
                  <button
                    key={opt.seed}
                    className={`btn btn-sm ${opt.seed === selectedSeed ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => {
                      setSelectedSeed(opt.seed);
                      setBinIdx(0);
                      setIsPlaying(false);
                    }}
                    title={opt.frequency_label}
                  >
                    seed {opt.seed} ({opt.tag})
                  </button>
                ))}
              </div>
            </div>

            {/* Enforce S5 conclusion alongside c=40 badge whenever c_40 is displayed */}
            {activeVariant.variant_id === 'c_40' && (
              <div
                style={{
                  background: 'rgba(245, 158, 11, 0.12)',
                  border: '1px solid rgba(245, 158, 11, 0.45)',
                  borderRadius: '10px',
                  padding: '12px 14px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '6px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <span
                    style={{
                      background: 'rgba(245, 158, 11, 0.25)',
                      color: '#fbbf24',
                      border: '1px solid rgba(245, 158, 11, 0.5)',
                      padding: '2px 8px',
                      borderRadius: '6px',
                      fontSize: '0.74rem',
                      fontWeight: 700,
                    }}
                  >
                    {activeVariant.caveat_badge || 'includes SUMO insertion bottleneck on the 110 m gate edge (see S5 conclusion)'}
                  </span>
                </div>
                <div style={{ fontSize: '0.8rem', color: '#fde68a', lineHeight: 1.45 }}>
                  {activeVariant.s5_conclusion_note}
                </div>
              </div>
            )}
          </div>

          {/* Time Slider & Playback Bar */}
          <div className="glass-panel" style={{ padding: '12px 18px', display: 'flex', alignItems: 'center', gap: '14px', flexWrap: 'wrap' }}>
            <button className="btn btn-sm btn-primary" onClick={() => setIsPlaying((p) => !p)}>
              {isPlaying ? <Pause size={14} /> : <Play size={14} />}
              {isPlaying ? 'Pause' : 'Play'}
            </button>
            <button
              className="btn btn-sm btn-secondary"
              onClick={() => {
                setIsPlaying(false);
                setBinIdx(0);
              }}
            >
              <RotateCcw size={14} /> Reset
            </button>
            <input
              type="range"
              min={0}
              max={maxBinIdx}
              value={binIdx}
              onChange={(e) => {
                setIsPlaying(false);
                setBinIdx(Number(e.target.value));
              }}
              style={{ flex: 1, minWidth: '200px', accentColor: '#38bdf8' }}
              aria-label="Simulation 30-second time bin slider"
            />
            <div style={{ fontSize: '0.84rem', fontWeight: 700, color: '#f8fafc', minWidth: '140px', textAlign: 'right' }}>
              t = {formatSimClock(activeSeedRun.bins_end_s[binIdx] ?? 930)} (bin {binIdx + 1}/{maxBinIdx + 1})
            </div>
          </div>

          {/* Side-by-side Leaflet Maps */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '16px' }}>
            <CorridorMapPane
              paneId={`${pairKey}-left`}
              corridor={activeBundle.corridor}
              series={activeSeedRun.left}
              pairId={pairKey}
              binIdx={binIdx}
              highlightClosedEdge={false}
              onViewportSync={(center, zoom, sourcePane) => setViewport({ center, zoom, sourcePane })}
              externalViewport={viewport}
            />
            <CorridorMapPane
              paneId={`${pairKey}-right`}
              corridor={activeBundle.corridor}
              series={activeSeedRun.right}
              pairId={pairKey}
              binIdx={binIdx}
              highlightClosedEdge={pairKey === 'pair_a'}
              onViewportSync={(center, zoom, sourcePane) => setViewport({ center, zoom, sourcePane })}
              externalViewport={viewport}
            />
          </div>

          {/* Single Delay-Over-Time Line Chart */}
          <DelayLineChart seedRun={activeSeedRun} binIdx={binIdx} />

          {/* 10-Seed Summary Panel (read from stored results) */}
          <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, color: '#f8fafc', fontSize: '0.92rem' }}>
                <Info size={16} color="#38bdf8" />
                <span>10-Seed Summary ({activeVariant.label})</span>
              </div>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Source: <code>{activeVariant.ten_seed_summary.source_file}</code>
              </span>
            </div>

            <div style={{ fontSize: '0.8rem', color: '#cbd5e1' }}>{activeVariant.ten_seed_summary.metric_label}</div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '10px' }}>
              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Median paired delta</div>
                <div style={{ fontSize: '1.02rem', fontWeight: 700, color: '#f8fafc' }}>
                  {activeVariant.ten_seed_summary.median_delta_veh_h >= 0 ? '+' : ''}
                  {activeVariant.ten_seed_summary.median_delta_veh_h.toFixed(2)} veh-h
                </div>
              </div>
              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Mean paired delta [95% CI]</div>
                <div style={{ fontSize: '1.02rem', fontWeight: 700, color: '#38bdf8' }}>
                  {activeVariant.ten_seed_summary.mean_delta_veh_h >= 0 ? '+' : ''}
                  {activeVariant.ten_seed_summary.mean_delta_veh_h.toFixed(2)} [{activeVariant.ten_seed_summary.ci_95[0].toFixed(2)}, {activeVariant.ten_seed_summary.ci_95[1].toFixed(2)}]
                </div>
              </div>
              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Positive-delta seeds</div>
                <div style={{ fontSize: '1.02rem', fontWeight: 700, color: '#e2e8f0' }}>
                  {activeVariant.ten_seed_summary.positive_seed_count} / {activeVariant.ten_seed_summary.n_seeds} seeds
                  <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginLeft: '6px' }}>
                    (Wilcoxon p={activeVariant.ten_seed_summary.wilcoxon_p.toFixed(4)})
                  </span>
                </div>
              </div>
              {activeVariant.ten_seed_summary.w025_mean_delta_veh_h !== null && activeVariant.ten_seed_summary.w025_mean_delta_veh_h !== undefined && (
                <div style={{ background: 'rgba(255,255,255,0.03)', padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>System Time Index (w=0.25)</div>
                  <div style={{ fontSize: '0.96rem', fontWeight: 700, color: activeVariant.ten_seed_summary.w025_mean_delta_veh_h < 0 ? '#34d399' : '#fbbf24' }}>
                    {activeVariant.ten_seed_summary.w025_mean_delta_veh_h >= 0 ? '+' : ''}
                    {activeVariant.ten_seed_summary.w025_mean_delta_veh_h.toFixed(2)} [{activeVariant.ten_seed_summary.w025_ci_95?.[0].toFixed(2)}, {activeVariant.ten_seed_summary.w025_ci_95?.[1].toFixed(2)}]
                    {' '}({activeVariant.ten_seed_summary.w025_positive_seed_count}/10 &gt; 0, w*={activeVariant.ten_seed_summary.w025_breakeven_w?.toFixed(3)})
                  </div>
                </div>
              )}
            </div>

            <div style={{ fontSize: '0.76rem', color: 'var(--text-secondary)', lineHeight: 1.45 }}>
              <div>{activeVariant.ten_seed_summary.distribution_note}</div>
              <div style={{ marginTop: '4px', color: 'var(--text-muted)' }}>
                <strong>Queue note:</strong> {activeVariant.ten_seed_summary.queue_note}
              </div>
            </div>
          </div>

          {/* Local Simulator Commands Card */}
          <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, color: '#f8fafc', fontSize: '0.92rem' }}>
              <Terminal size={16} color="#38bdf8" />
              <span>Run the Real Simulator Locally (Laptop Instructions)</span>
            </div>
            <p style={{ margin: 0, fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
              On a fresh clone, <code>.net.xml</code> and <code>.rou.xml</code> files are gitignored; regenerate them and run headless SUMO or <code>sumo-gui</code> with:
            </p>
            <pre
              style={{
                margin: 0,
                padding: '12px',
                borderRadius: '8px',
                background: 'rgba(7, 10, 18, 0.9)',
                border: '1px solid var(--border-subtle)',
                color: '#cbd5e1',
                fontSize: '0.76rem',
                overflowX: 'auto',
                lineHeight: 1.5,
              }}
            >
{`# 1. Fresh clone only: build gitignored .net.xml corridor network from cached OSM (requires osm_downloader.py if OSM XML is missing):
venv\\Scripts\\python.exe simulation/traffic/networks/build_network.py

# 2. Regenerate gitignored Pair A route file (median seed 44, 0.8x demand):
venv\\Scripts\\python.exe -c "from simulation.traffic.scenarios.demand_generator import generate_demand; generate_demand('simulation/traffic/config/default_corridor_whitefield.yaml', 'simulation/traffic/scenarios/sweep_m0.8_seed_44.rou.xml', seed=44, od_variant='rebalanced', multiplier=0.8)"

# 3. Run real headless SUMO simulation directly on Pair A baseline (seed 44):
venv\\Scripts\\sumo.exe -n simulation/traffic/networks/whitefield_corridor.net.xml -r simulation/traffic/scenarios/sweep_m0.8_seed_44.rou.xml --step-length 1.0 --lateral-resolution 0.8 --begin 0 --end 5400 --no-step-log true

# 4. Open Pair A baseline visually in desktop sumo-gui (requires local desktop display):
venv\\Scripts\\sumo-gui.exe -n simulation/traffic/networks/whitefield_corridor.net.xml -r simulation/traffic/scenarios/sweep_m0.8_seed_44.rou.xml --step-length 1.0 --lateral-resolution 0.8 --delay 50

# 5. Re-run the additive S7a replay & JSON export (writes simulation/viz/results/*.json):
venv\\Scripts\\python.exe simulation/viz/export_viz_data.py`}
            </pre>
          </div>
        </>
      )}
    </div>
  );
};
