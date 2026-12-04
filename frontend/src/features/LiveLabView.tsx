import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Info,
  Lock,
  Pause,
  Play,
  QrCode,
  Radio,
  RotateCcw,
  Send,
  ShieldAlert,
  Smartphone,
  StepForward,
  Zap,
} from 'lucide-react';
import { API_BASE, ApiHttpError, api, getAuthToken } from '../api';
import {
  Category,
  LiveLabKpis,
  LiveLabNetworkInfo,
  LiveLabProcessingEntry,
  LiveLabQueueItem,
  LiveLabSampleSentence,
  LiveLabState,
  User,
} from '../types';
import { generateQrMatrix } from '../utils/qrSvg';

interface LiveLabViewProps {
  currentUser: User | null;
  categories: Category[];
  onLoginClick: () => void;
}

const CATEGORY_COLORS: Record<string, string> = {
  'cat-pothole': '#f43f5e',
  'cat-garbage': '#f59e0b',
  'cat-drainage': '#38bdf8',
  'cat-streetlight': '#facc15',
  'cat-footpath': '#a855f7',
  'cat-excavation': '#fb923c',
};

const PIPELINE_STAGES = [
  { key: 'report_received', label: '1. Received' },
  { key: 'report_classified', label: '2. Classified' },
  { key: 'issue_linked_or_created', label: '3. Linked / Created' },
  { key: 'priority_scored', label: '4. Priority (S/E/C/R/A)' },
  { key: 'queue_reordered', label: '5. Queue Updated' },
];

const QrSvgCode: React.FC<{ value: string; size?: number }> = ({ value, size = 136 }) => {
  const matrix = useMemo(() => generateQrMatrix(value), [value]);
  const n = matrix.length;
  const quiet = 2;
  const vb = n + quiet * 2;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${vb} ${vb}`}
      style={{ background: '#ffffff', borderRadius: '8px', padding: '4px', display: 'block' }}
      aria-label={`QR code for ${value}`}
    >
      <rect width={vb} height={vb} fill="#ffffff" />
      {matrix.map((row, r) =>
        row.map((on, c) =>
          on ? <rect key={`${r}-${c}`} x={c + quiet} y={r + quiet} width={1} height={1} fill="#0f172a" /> : null
        )
      )}
    </svg>
  );
};

export const LiveLabView: React.FC<LiveLabViewProps> = ({ currentUser, categories, onLoginClick }) => {
  const isAuthorizedRole = currentUser?.role === 'zone_head' || currentUser?.role === 'admin';
  const tabIdRef = useRef<string>(
    typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `tab-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  );

  const [state, setState] = useState<LiveLabState | null>(null);
  const [queue, setQueue] = useState<LiveLabQueueItem[]>([]);
  const [logEntries, setLogEntries] = useState<LiveLabProcessingEntry[]>([]);
  const [incomingFeed, setIncomingFeed] = useState<any[]>([]);
  const [kpis, setKpis] = useState<LiveLabKpis>({
    open_issues: 0,
    merged_reports: 0,
    total_reports: 0,
    median_priority: null,
  });

  const [activeStage, setActiveStage] = useState<string | null>(null);
  const [eventsEmitted, setEventsEmitted] = useState<number>(0);
  const [eventCap, setEventCap] = useState<number>(200);
  const [running, setRunning] = useState<boolean>(false);
  const [speed, setSpeed] = useState<number>(1.0);
  const [exposureEnabled, setExposureEnabled] = useState<boolean>(false);
  const [activeSubscribers, setActiveSubscribers] = useState<number>(0);
  const [sseConnected, setSseConnected] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState<boolean>(false);

  // Manual phone/laptop map-tap form state
  const [tapLat, setTapLat] = useState<number>(12.986444);
  const [tapLon, setTapLon] = useState<number>(77.744861);
  const [manualDesc, setManualDesc] = useState<string>('');
  const [manualCat, setManualCat] = useState<string>('cat-pothole');
  const [manualSubmitting, setManualSubmitting] = useState<boolean>(false);
  const [manualResultNote, setManualResultNote] = useState<string | null>(null);

  // Phone LAN & QR state
  const [showPhoneCard, setShowPhoneCard] = useState<boolean>(false);
  const [networkInfo, setNetworkInfo] = useState<LiveLabNetworkInfo | null>(null);
  const [lanHostInput, setLanHostInput] = useState<string>(
    typeof window !== 'undefined' ? window.location.hostname : '127.0.0.1'
  );

  // Leaflet refs
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const tapMarkerRef = useRef<L.CircleMarker | null>(null);
  const [tilesOffline, setTilesOffline] = useState<boolean>(false);

  const loadInitialState = useCallback(async () => {
    try {
      const s = await api.getLiveLabState();
      setState(s);
      setQueue(s.queue);
      setLogEntries(s.processing_log);
      setKpis(s.kpis);
      setRunning(s.running);
      setSpeed(s.speed);
      setExposureEnabled(s.traffic_exposure_enabled);
      setEventsEmitted(s.events_emitted);
      setEventCap(s.event_cap);
      setActiveSubscribers(s.active_subscribers);
      setErrorMsg(null);
    } catch (err: any) {
      if (err instanceof ApiHttpError) setErrorMsg(`HTTP ${err.status}: ${err.message}`);
      else setErrorMsg(err?.message || 'Failed to load Live Lab state');
    }
  }, []);

  useEffect(() => {
    if (!isAuthorizedRole) return;
    loadInitialState();
    api
      .getLiveLabNetworkInfo()
      .then((info) => {
        setNetworkInfo(info);
        if (typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname) && info.detected_ips.length > 0) {
          setLanHostInput(info.detected_ips[0]);
        }
      })
      .catch(() => {});
  }, [isAuthorizedRole, loadInitialState]);

  // Initialize Leaflet Map with S7a offline plain-grid fallback + click-to-tap coordinates
  useEffect(() => {
    if (!isAuthorizedRole || !mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [12.9866, 77.7420],
      zoom: 13,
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

    markersLayerRef.current = L.layerGroup().addTo(map);

    map.on('click', (e: L.LeafletMouseEvent) => {
      setTapLat(Number(e.latlng.lat.toFixed(6)));
      setTapLon(Number(e.latlng.lng.toFixed(6)));
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markersLayerRef.current = null;
      tapMarkerRef.current = null;
    };
  }, [isAuthorizedRole]);

  // Update map tap marker
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (tapMarkerRef.current) {
      tapMarkerRef.current.setLatLng([tapLat, tapLon]);
    } else {
      tapMarkerRef.current = L.circleMarker([tapLat, tapLon], {
        radius: 9,
        color: '#00f0ff',
        fillColor: '#0f172a',
        fillOpacity: 0.9,
        weight: 2.5,
        dashArray: '4,3',
      })
        .bindTooltip('Manual report tap point', { direction: 'top' })
        .addTo(map);
    }
  }, [tapLat, tapLon]);

  // Update Live Lab issues on map (size reflects corroboration merges)
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    queue.forEach((iss) => {
      const col = CATEGORY_COLORS[iss.category_id] || '#38bdf8';
      const radius = Math.min(18, 6 + (iss.report_count - 1) * 3);
      const marker = L.circleMarker([iss.latitude, iss.longitude], {
        radius,
        color: iss.report_count > 1 ? '#ffffff' : col,
        fillColor: col,
        fillOpacity: 0.85,
        weight: iss.report_count > 1 ? 2.5 : 1.5,
      });
      marker.bindTooltip(
        `${iss.category_id} • score ${iss.priority_score.toFixed(1)} • reports: ${iss.report_count} • E=${iss.exposure.toFixed(2)} (${iss.exposure_source})`,
        { direction: 'top' }
      );
      layer.addLayer(marker);
    });
  }, [queue]);

  // Subscribe to SSE via fetch() + ReadableStream (Bearer header supported; closing tab notifies backend)
  useEffect(() => {
    if (!isAuthorizedRole) return;
    const token = getAuthToken();
    if (!token) return;

    const controller = new AbortController();
    const tabId = tabIdRef.current;
    let active = true;

    const notifyClose = () => {
      const url = `${API_BASE}/live-lab/stream/tab-closed?tab_id=${encodeURIComponent(tabId)}`;
      fetch(url, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        keepalive: true,
      }).catch(() => {});
    };

    window.addEventListener('beforeunload', notifyClose);
    window.addEventListener('pagehide', notifyClose);

    const handleSseEvent = (evtName: string, rawData: string) => {
      let data: any = {};
      try {
        data = JSON.parse(rawData);
      } catch {
        return;
      }

      if (evtName === 'stream_status') {
        if (typeof data.running === 'boolean') setRunning(data.running);
        if (typeof data.speed === 'number') setSpeed(data.speed);
        if (typeof data.traffic_exposure_enabled === 'boolean') setExposureEnabled(data.traffic_exposure_enabled);
        if (typeof data.events_emitted === 'number') setEventsEmitted(data.events_emitted);
        if (typeof data.event_cap === 'number') setEventCap(data.event_cap);
        if (typeof data.active_subscribers === 'number') setActiveSubscribers(data.active_subscribers);
        return;
      }

      if (evtName === 'lab_reset') {
        setRunning(false);
        setEventsEmitted(0);
        setActiveStage(null);
        setIncomingFeed([]);
        setLogEntries([]);
        setQueue([]);
        setKpis({ open_issues: 0, merged_reports: 0, total_reports: 0, median_priority: null });
        return;
      }

      setActiveStage(evtName);
      setEventsEmitted((c) => c + 1);

      if (evtName === 'report_received') {
        setIncomingFeed((prev) => [data, ...prev].slice(0, 25));
      } else if (evtName === 'priority_scored') {
        setLogEntries((prev) => {
          const withoutSameSeq = prev.filter((p) => p.seq !== data.seq);
          return [data as LiveLabProcessingEntry, ...withoutSameSeq].slice(0, 100);
        });
      } else if (evtName === 'queue_reordered') {
        if (Array.isArray(data.queue)) setQueue(data.queue);
        if (data.kpis) setKpis(data.kpis);
      }
    };

    (async () => {
      try {
        const res = await fetch(`${API_BASE}/live-lab/events?tab_id=${encodeURIComponent(tabId)}`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });
        if (!res.ok || !res.body) {
          setSseConnected(false);
          return;
        }
        setSseConnected(true);
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (active) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split('\n\n');
          buffer = frames.pop() || '';
          for (const frame of frames) {
            if (!frame.trim() || frame.startsWith(':')) continue;
            let evtName = 'message';
            let dataLine = '';
            for (const line of frame.split('\n')) {
              if (line.startsWith('event:')) evtName = line.slice(6).trim();
              else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
            }
            if (dataLine) handleSseEvent(evtName, dataLine);
          }
        }
      } catch {
        // Ignore abort on unmount
      } finally {
        if (active) setSseConnected(false);
      }
    })();

    return () => {
      active = false;
      window.removeEventListener('beforeunload', notifyClose);
      window.removeEventListener('pagehide', notifyClose);
      controller.abort();
      notifyClose();
    };
  }, [isAuthorizedRole]);

  const formatApiError = (err: any, fallback: string) =>
    err instanceof ApiHttpError ? `HTTP ${err.status}: ${err.message}` : err?.message || fallback;

  const handleToggleExposure = async () => {
    const next = !exposureEnabled;
    try {
      await api.updateLiveLabConfig({ traffic_exposure_enabled: next });
      setExposureEnabled(next);
    } catch (err: any) {
      setErrorMsg(formatApiError(err, 'Failed to update traffic exposure toggle'));
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (manualDesc.trim().length < 5) {
      setErrorMsg('Please enter at least 5 characters for manual report description.');
      return;
    }
    setManualSubmitting(true);
    setErrorMsg(null);
    setManualResultNote(null);
    try {
      const entry = await api.submitLiveLabReport({
        description: manualDesc.trim(),
        category_id: manualCat,
        latitude: tapLat,
        longitude: tapLon,
      });
      setManualResultNote(
        `Processed (${entry.action.toUpperCase()}, corroboration=${entry.corroboration_count}): ` +
          `classifier=${entry.classification_label}, score=${entry.total_score.toFixed(1)}, E=${entry.exposure.toFixed(2)} (${entry.exposure_source})`
      );
      setManualDesc('');
    } catch (err: any) {
      setErrorMsg(formatApiError(err, 'Manual report submission failed'));
    } finally {
      setManualSubmitting(false);
    }
  };

  if (!currentUser) {
    return (
      <div className="container" style={{ paddingTop: '48px', maxWidth: '720px' }}>
        <div className="glass-panel" style={{ padding: '32px', textAlign: 'center', display: 'flex', flexDirection: 'column', gap: '16px', alignItems: 'center' }}>
          <Lock size={38} color="#38bdf8" />
          <h2 style={{ margin: 0, fontFamily: 'var(--font-heading)', color: '#f8fafc' }}>Live Lab &mdash; Sign In Required</h2>
          <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.5 }}>
            Interactive pipeline controls, synthetic BBMP 2024 replay streaming, and mobile tap ingestion are restricted to <strong>Zone Head</strong> and <strong>Admin</strong> accounts.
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

  const phoneUrl = `http://${lanHostInput.trim() || '127.0.0.1'}:${networkInfo?.recommended_port || 5173}/?tab=live_lab`;

  return (
    <div className="container" style={{ paddingTop: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Top Honesty & Controls Header */}
      <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <Radio size={20} color={sseConnected ? '#34d399' : '#94a3b8'} />
              <h1 style={{ margin: 0, fontSize: '1.4rem', fontFamily: 'var(--font-heading)', color: '#f8fafc' }}>
                Live Lab &mdash; Real-Time Pipeline Evaluator
              </h1>
              <span style={{ padding: '3px 9px', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 700, background: 'rgba(16,185,129,0.16)', color: '#34d399', border: '1px solid rgba(16,185,129,0.38)' }}>
                Real Backend (isolated schema: live_lab)
              </span>
              <span style={{ padding: '3px 9px', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 700, background: 'rgba(56,189,248,0.16)', color: '#38bdf8', border: '1px solid rgba(56,189,248,0.38)' }}>
                <FlaskConical size={11} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                simulated stream, volumes from BBMP 2024
              </span>
            </div>
            <p style={{ margin: '6px 0 0', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              {state?.honesty_notice ||
                'Simulated stream uses daily volumes & category shares from cached BBMP 2024 data; merge frequency and corridor location mix are chosen for demonstration, not measured. Strictly excludes officer or ward rankings.'}
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <button className="btn btn-sm btn-secondary" onClick={() => setShowPhoneCard((p) => !p)}>
              <Smartphone size={14} /> Phone Access &amp; QR
            </button>
            <span style={{ fontSize: '0.74rem', color: sseConnected ? '#34d399' : '#fca5a5' }}>
              SSE: {sseConnected ? `connected (${activeSubscribers} tab)` : 'connecting...'}
            </span>
          </div>
        </div>

        {/* Stream & Step Controls */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', borderTop: '1px solid var(--border-subtle)', paddingTop: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            {!running ? (
              <button
                className="btn btn-sm btn-primary"
                onClick={() => api.startLiveLabStream(2024, speed).catch((e) => setErrorMsg(formatApiError(e, 'Failed to start stream')))}
              >
                <Play size={14} /> Start Stream
              </button>
            ) : (
              <button
                className="btn btn-sm btn-secondary"
                onClick={() => api.pauseLiveLabStream().catch((e) => setErrorMsg(formatApiError(e, 'Failed to pause stream')))}
              >
                <Pause size={14} /> Pause Stream
              </button>
            )}

            <button
              className="btn btn-sm btn-secondary"
              disabled={running}
              onClick={() => {
                setErrorMsg(null);
                api.stepLiveLabPipeline().catch((e) => setErrorMsg(formatApiError(e, 'Failed to step pipeline')));
              }}
              title="Advance exactly one pipeline event stage (received -> classified -> linked -> priority -> queue)"
            >
              <StepForward size={14} /> Step Mode
            </button>

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginLeft: '4px' }}>
              <span style={{ fontSize: '0.76rem', color: '#cbd5e1' }}>Speed:</span>
              {[
                { val: 0.5, label: '0.5x (4s)' },
                { val: 1.0, label: '1x (2s)' },
                { val: 2.0, label: '2x (1s)' },
                { val: 4.0, label: '4x (0.5s)' },
              ].map((sp) => (
                <button
                  key={sp.val}
                  className={`btn btn-sm ${speed === sp.val ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => {
                    setSpeed(sp.val);
                    api.updateLiveLabConfig({ speed: sp.val }).catch((e) => setErrorMsg(formatApiError(e, 'Failed to update speed')));
                  }}
                >
                  {sp.label}
                </button>
              ))}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.76rem', color: '#cbd5e1' }}>
              Events: <strong>{eventsEmitted}</strong> / {eventCap}
            </span>
            {!confirmReset ? (
              <button className="btn btn-sm btn-secondary" onClick={() => setConfirmReset(true)}>
                <RotateCcw size={14} /> Reset Lab
              </button>
            ) : (
              <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                <button
                  className="btn btn-sm"
                  style={{ background: '#dc2626', color: '#fff', border: '1px solid #ef4444' }}
                  onClick={async () => {
                    setConfirmReset(false);
                    try {
                      await api.resetLiveLab();
                    } catch (e: any) {
                      setErrorMsg(formatApiError(e, 'Failed to reset Live Lab'));
                    }
                  }}
                >
                  Confirm Reset?
                </button>
                <button className="btn btn-sm btn-secondary" onClick={() => setConfirmReset(false)}>
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Demo-Scoped ENABLE_TRAFFIC_EXPOSURE Toggle + Pipeline Stage Strip */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', background: 'rgba(255,255,255,0.03)', padding: '10px 14px', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <button
              className={`btn btn-sm ${exposureEnabled ? 'btn-primary' : 'btn-secondary'}`}
              onClick={handleToggleExposure}
              aria-pressed={exposureEnabled}
            >
              <Zap size={14} /> ENABLE_TRAFFIC_EXPOSURE (Demo): {exposureEnabled ? 'ON' : 'OFF'}
            </button>
            <span style={{ fontSize: '0.76rem', color: '#cbd5e1' }}>
              Demo-scoped (never changes production defaults): when <strong>ON</strong>, reports within 150 m of the 4 S3 corridor edges use S3 grid-derived <code>E</code> (with noise label); others fall back to <code>0.5</code>.
            </span>
          </div>

          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
            {PIPELINE_STAGES.map((st) => {
              const isCurrent = activeStage === st.key;
              return (
                <span
                  key={st.key}
                  style={{
                    fontSize: '0.7rem',
                    padding: '3px 8px',
                    borderRadius: '6px',
                    fontWeight: isCurrent ? 700 : 500,
                    background: isCurrent ? 'rgba(56,189,248,0.22)' : 'rgba(255,255,255,0.04)',
                    color: isCurrent ? '#38bdf8' : '#94a3b8',
                    border: `1px solid ${isCurrent ? 'rgba(56,189,248,0.6)' : 'var(--border-subtle)'}`,
                  }}
                >
                  {st.label}
                </span>
              );
            })}
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="glass-panel" style={{ padding: '12px 16px', borderColor: 'rgba(239,68,68,0.45)', color: '#fca5a5', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <AlertTriangle size={16} />
          <span style={{ fontSize: '0.84rem' }}>{errorMsg}</span>
        </div>
      )}

      {/* Optional Phone LAN Access & QR Code Card */}
      {showPhoneCard && (
        <div className="glass-panel" style={{ padding: '16px 20px', display: 'flex', flexWrap: 'wrap', gap: '20px', alignItems: 'center' }}>
          <QrSvgCode value={phoneUrl} size={144} />
          <div style={{ flex: 1, minWidth: '250px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, color: '#f8fafc' }}>
              <QrCode size={17} color="#38bdf8" />
              <span>Open Live Lab on a Phone (Same Wi-Fi)</span>
            </div>
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <label style={{ fontSize: '0.78rem', color: '#cbd5e1' }}>Laptop Wi-Fi IP:</label>
              <input
                type="text"
                value={lanHostInput}
                onChange={(e) => setLanHostInput(e.target.value)}
                style={{ padding: '4px 8px', borderRadius: '6px', border: '1px solid var(--border-subtle)', background: 'rgba(15,23,42,0.8)', color: '#f8fafc', fontSize: '0.8rem', width: '150px' }}
              />
              {networkInfo?.detected_ips.map((ip) => (
                <button key={ip} className="btn btn-sm btn-secondary" onClick={() => setLanHostInput(ip)}>
                  {ip}
                </button>
              ))}
            </div>
            <div style={{ fontSize: '0.8rem', color: '#38bdf8', wordBreak: 'break-all' }}>
              <code>{phoneUrl}</code>
            </div>
            <div style={{ fontSize: '0.75rem', color: '#fde68a', lineHeight: 1.4 }}>
              <strong>Note (No HTTPS GPS on LAN):</strong> {networkInfo?.https_gps_note || 'Browser GPS requires HTTPS; tap the map directly on the phone to pick coordinates.'}
            </div>
            <div style={{ fontSize: '0.72rem', color: '#94a3b8' }}>
              Windows Firewall (PowerShell Admin):{' '}
              <code>{networkInfo?.firewall_command || 'New-NetFirewallRule -DisplayName "CivicIntel Vite 5173" -Direction Inbound -Protocol TCP -LocalPort 5173 -Action Allow'}</code>
            </div>
          </div>
        </div>
      )}

      {/* KPI Row */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '12px' }}>
        <div className="glass-panel" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Open Issues (live_lab)</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, color: '#f8fafc' }}>{kpis.open_issues}</div>
        </div>
        <div className="glass-panel" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Merged Reports (deduplicated)</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, color: '#34d399' }}>{kpis.merged_reports}</div>
        </div>
        <div className="glass-panel" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Total Processed Reports</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, color: '#38bdf8' }}>{kpis.total_reports}</div>
        </div>
        <div className="glass-panel" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Median Priority Score</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, color: '#fbbf24' }}>
            {kpis.median_priority !== null && kpis.median_priority !== undefined ? kpis.median_priority.toFixed(1) : '—'}
          </div>
        </div>
      </div>

      {/* Main Split: Live Map + Manual Tap Input (works cleanly on mobile/phone too) */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '16px' }}>
        {/* Live Map Panel */}
        <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
            <div>
              <h3 style={{ margin: 0, fontSize: '0.95rem', color: '#f8fafc' }}>Live Issue Map (Tap Anywhere to Set Pin)</h3>
              <span style={{ fontSize: '0.7rem', color: '#94a3b8' }}>Source: real backend PostGIS spatial linking (live_lab schema)</span>
            </div>
            <span style={{ fontSize: '0.72rem', color: '#38bdf8' }}>
              Tap pin: ({tapLat.toFixed(4)}, {tapLon.toFixed(4)})
            </span>
          </div>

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
            <div ref={mapContainerRef} style={{ width: '100%', height: '100%', background: tilesOffline ? 'transparent' : undefined }} />
            {tilesOffline && (
              <div style={{ position: 'absolute', bottom: '8px', left: '8px', zIndex: 600, background: 'rgba(15,23,42,0.88)', padding: '3px 8px', borderRadius: '6px', fontSize: '0.68rem', color: '#cbd5e1', border: '1px solid rgba(148,163,184,0.35)' }}>
                Offline map background (tap anywhere; issues &amp; merges rendered directly)
              </div>
            )}
          </div>
        </div>

        {/* Manual Map-Tap Input + Sample Sentences */}
        <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
            <h3 style={{ margin: 0, fontSize: '0.95rem', color: '#f8fafc' }}>Manual Input (Map Tap &rarr; Real Backend)</h3>
            <span style={{ fontSize: '0.68rem', color: '#34d399', border: '1px solid rgba(16,185,129,0.4)', borderRadius: '999px', padding: '2px 8px' }}>
              manual input
            </span>
          </div>

          <form onSubmit={handleManualSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
              <div>
                <label style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Tapped Lat</label>
                <input
                  type="number"
                  step="0.000001"
                  value={tapLat}
                  onChange={(e) => setTapLat(Number(e.target.value))}
                  style={{ width: '100%', padding: '6px 8px', borderRadius: '6px', border: '1px solid var(--border-subtle)', background: 'rgba(15,23,42,0.75)', color: '#f8fafc', fontSize: '0.82rem' }}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Tapped Lon</label>
                <input
                  type="number"
                  step="0.000001"
                  value={tapLon}
                  onChange={(e) => setTapLon(Number(e.target.value))}
                  style={{ width: '100%', padding: '6px 8px', borderRadius: '6px', border: '1px solid var(--border-subtle)', background: 'rgba(15,23,42,0.75)', color: '#f8fafc', fontSize: '0.82rem' }}
                />
              </div>
            </div>

            <div>
              <label style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Category</label>
              <select
                value={manualCat}
                onChange={(e) => setManualCat(e.target.value)}
                style={{ width: '100%', padding: '7px 8px', borderRadius: '6px', border: '1px solid var(--border-subtle)', background: 'rgba(15,23,42,0.9)', color: '#f8fafc', fontSize: '0.82rem' }}
              >
                {(categories.length > 0
                  ? categories
                  : [
                      { id: 'cat-pothole', name: 'Pothole & Road Damage' },
                      { id: 'cat-garbage', name: 'Garbage & Dumping' },
                      { id: 'cat-drainage', name: 'Drainage & Waterlogging' },
                      { id: 'cat-streetlight', name: 'Streetlight Outage' },
                      { id: 'cat-footpath', name: 'Damaged Footpath' },
                      { id: 'cat-excavation', name: 'Unsafe Excavation' },
                    ]
                ).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.id})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Description (real classifier runs on submit)</label>
              <textarea
                rows={3}
                placeholder="Tap a sample below or type a civic issue description..."
                value={manualDesc}
                onChange={(e) => setManualDesc(e.target.value)}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid var(--border-subtle)', background: 'rgba(15,23,42,0.75)', color: '#f8fafc', fontSize: '0.84rem', resize: 'vertical' }}
              />
            </div>

            <button className="btn btn-primary" type="submit" disabled={manualSubmitting}>
              <Send size={14} /> {manualSubmitting ? 'Processing...' : 'Submit via Real Pipeline'}
            </button>
          </form>

          {manualResultNote && (
            <div style={{ fontSize: '0.76rem', color: '#34d399', background: 'rgba(16,185,129,0.1)', padding: '8px 10px', borderRadius: '6px', border: '1px solid rgba(16,185,129,0.35)', display: 'flex', gap: '6px', alignItems: 'flex-start' }}>
              <CheckCircle2 size={15} style={{ flexShrink: 0, marginTop: '2px' }} />
              <span>{manualResultNote}</span>
            </div>
          )}

          {/* Safe Sample Sentences */}
          <div style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: '8px' }}>
            <div style={{ fontSize: '0.74rem', fontWeight: 600, color: '#cbd5e1', marginBottom: '6px' }}>
              Safe sample sentences to try live (click to autofill):
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
              {(state?.sample_sentences || ([] as LiveLabSampleSentence[])).map((ss) => (
                <button
                  key={ss.id}
                  type="button"
                  className="btn btn-sm btn-secondary"
                  style={{ justifyContent: 'flex-start', textAlign: 'left', fontSize: '0.73rem', padding: '5px 8px' }}
                  onClick={() => {
                    setManualDesc(ss.description);
                    setManualCat(ss.category_id);
                  }}
                  title={ss.expected_behavior}
                >
                  <strong>{ss.label}:</strong>&nbsp;<span style={{ opacity: 0.85 }}>{ss.description}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Processing Log + Live Priority Queue + Incoming Feed */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '16px' }}>
        {/* Processing Log */}
        <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px', maxHeight: '420px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 style={{ margin: 0, fontSize: '0.95rem', color: '#f8fafc' }}>Processing Log</h3>
            <span style={{ fontSize: '0.7rem', color: '#38bdf8' }}>Source: real backend code (classifier + linking + priority)</span>
          </div>
          <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {logEntries.length === 0 ? (
              <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', padding: '12px 0' }}>
                No reports processed yet. Click Start Stream, Step Mode, or submit a manual map-tap report.
              </div>
            ) : (
              logEntries.map((row) => (
                <div
                  key={`${row.seq}-${row.report_id}`}
                  style={{
                    background: 'rgba(255,255,255,0.03)',
                    border: '1px solid var(--border-subtle)',
                    borderRadius: '8px',
                    padding: '9px 11px',
                    fontSize: '0.76rem',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '4px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px' }}>
                    <span>
                      <strong>#{row.seq}</strong> &bull;{' '}
                      <span style={{ color: row.action === 'merged' ? '#34d399' : '#38bdf8', fontWeight: 700 }}>
                        {row.action.toUpperCase()}
                      </span>{' '}
                      (corr={row.corroboration_count})
                      {row.merge_distance_m !== null && row.merge_distance_m !== undefined ? ` @ ${row.merge_distance_m} m` : ''}
                    </span>
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>{row.source_label}</span>
                  </div>

                  <div style={{ color: '#e2e8f0' }}>{row.description}</div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', color: '#cbd5e1' }}>
                    <span>
                      Classifier:{' '}
                      <strong style={{ color: row.abstained ? '#fbbf24' : '#38bdf8' }}>
                        {row.abstained ? `no suggestion (conf=${row.confidence.toFixed(2)} < 0.50)` : `${row.predicted_category} (${row.confidence.toFixed(2)})`}
                      </strong>
                    </span>
                    <span>
                      Score: <strong style={{ color: '#f8fafc' }}>{row.total_score.toFixed(1)}</strong>{' '}
                      <code>
                        [S={row.severity.toFixed(2)} E={row.exposure.toFixed(2)} C={row.corroboration.toFixed(2)} R={row.recurrence.toFixed(2)} A={row.age_vs_sla.toFixed(2)}]
                      </code>
                    </span>
                  </div>

                  <div style={{ fontSize: '0.71rem', color: row.exposure_source === 'sumo_traffic_grid' ? '#34d399' : '#94a3b8' }}>
                    E source: <code>{row.exposure_source}</code>
                    {row.noise_label ? ` (${row.noise_label})` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Live Priority Queue + Incoming Feed */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '260px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, fontSize: '0.95rem', color: '#f8fafc' }}>Live Priority Queue (No Ward/Officer Rankings)</h3>
              <span style={{ fontSize: '0.7rem', color: '#38bdf8' }}>real compute_priority_score</span>
            </div>
            <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {queue.length === 0 ? (
                <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>Queue is empty.</div>
              ) : (
                queue.slice(0, 15).map((q, idx) => (
                  <div
                    key={q.issue_id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      padding: '6px 9px',
                      borderRadius: '7px',
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid var(--border-subtle)',
                      fontSize: '0.76rem',
                    }}
                  >
                    <div>
                      <strong style={{ color: '#38bdf8' }}>#{idx + 1}</strong> <code>{q.category_id}</code> ({q.zone_id}) &bull; reports:{' '}
                      <strong>{q.report_count}</strong>
                      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                        E={q.exposure.toFixed(2)} (<code>{q.exposure_source}</code>{q.noise_label ? `, ${q.noise_label}` : ''})
                      </div>
                    </div>
                    <div style={{ fontSize: '0.95rem', fontWeight: 700, color: '#fbbf24' }}>{q.priority_score.toFixed(1)}</div>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="glass-panel" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '145px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, fontSize: '0.9rem', color: '#f8fafc' }}>Incoming Feed (Raw Arrivals)</h3>
              <span style={{ fontSize: '0.68rem', color: '#94a3b8' }}>
                <Info size={11} style={{ verticalAlign: 'middle' }} /> simulated stream / manual tap
              </span>
            </div>
            <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '0.74rem' }}>
              {incomingFeed.length === 0 ? (
                <span style={{ color: 'var(--text-muted)' }}>Waiting for live arrival events...</span>
              ) : (
                incomingFeed.map((item) => (
                  <div key={item.seq} style={{ color: '#cbd5e1' }}>
                    <strong>#{item.seq}</strong> [{item.zone_id}] {item.description}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
