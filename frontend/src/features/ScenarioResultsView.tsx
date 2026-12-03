import React, { useEffect, useState } from 'react';
import {
  User,
  ValidationScenarioResults,
  TrafficScenarioResults,
  GovernanceScenarioResults,
  ScenarioBadge,
  ScenarioProvenance
} from '../types';
import { api, ApiHttpError } from '../api';
import { ValidationTab } from './scenario-results/ValidationTab';
import { TrafficScenariosTab } from './scenario-results/TrafficScenariosTab';
import { GovernanceTab } from './scenario-results/GovernanceTab';
import { ShieldAlert, Lock, GitCommit, Calendar, Hash, Info, FlaskConical, Database, Car, Briefcase } from 'lucide-react';

interface ScenarioResultsViewProps {
  currentUser: User | null;
  onLoginClick: () => void;
}

type ScenarioSubTab = 'validation' | 'traffic' | 'governance';

const BadgePill: React.FC<{ badge: ScenarioBadge }> = ({ badge }) => {
  const palette =
    badge.kind === 'real_public_data'
      ? { bg: 'rgba(16, 185, 129, 0.16)', fg: '#34d399', border: 'rgba(16, 185, 129, 0.4)', Icon: Database }
      : badge.kind === 'simulated'
      ? { bg: 'rgba(56, 189, 248, 0.16)', fg: '#38bdf8', border: 'rgba(56, 189, 248, 0.4)', Icon: FlaskConical }
      : { bg: 'rgba(245, 158, 11, 0.16)', fg: '#fbbf24', border: 'rgba(245, 158, 11, 0.4)', Icon: Info };

  const Icon = palette.Icon;
  return (
    <span
      title={badge.description}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        padding: '4px 10px',
        borderRadius: '999px',
        fontSize: '0.72rem',
        fontWeight: 700,
        background: palette.bg,
        color: palette.fg,
        border: `1px solid ${palette.border}`
      }}
    >
      <Icon size={13} />
      <span>{badge.label}</span>
    </span>
  );
};

const ProvenanceAndAssumptions: React.FC<{
  provenance: ScenarioProvenance;
  badge: ScenarioBadge;
  assumptions: string[];
}> = ({ provenance, badge, assumptions }) => {
  const shortCommit = provenance.git_commit ? provenance.git_commit.slice(0, 8) : 'Not recorded in frozen artifact';
  const recomputeCommit = provenance.recompute_git_commit ? provenance.recompute_git_commit.slice(0, 8) : null;

  return (
    <div className="glass-panel" style={{ padding: '16px 20px', marginBottom: '20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <BadgePill badge={badge} />
        <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
            <GitCommit size={13} color="#38bdf8" />
            Commit: <code style={{ color: '#f8fafc' }}>{shortCommit}</code>
            {recomputeCommit && (
              <span>(recompute: <code style={{ color: '#f8fafc' }}>{recomputeCommit}</code>)</span>
            )}
            {provenance.git_dirty !== null && provenance.git_dirty !== undefined && (
              <span>&bull; dirty: <strong>{String(provenance.git_dirty)}</strong></span>
            )}
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
            <Hash size={13} color="#34d399" />
            Seeds: <strong style={{ color: '#f8fafc' }}>
              {provenance.seed_count !== null && provenance.seed_count !== undefined
                ? `${provenance.seed_count} (${provenance.seeds.join(', ')})`
                : 'Deterministic / Offline'}
            </strong>
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
            <Calendar size={13} color="#f59e0b" />
            Run Date: <strong style={{ color: '#f8fafc' }}>{provenance.run_date || 'N/A'}</strong>
          </span>
        </div>
      </div>

      <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
        <div style={{ fontWeight: 700, color: '#cbd5e1', marginBottom: '4px' }}>
          Key Modeling Assumptions &amp; Source (<code>{provenance.source_file}</code>):
        </div>
        <ul style={{ margin: 0, paddingLeft: '18px', display: 'flex', flexDirection: 'column', gap: '3px' }}>
          {assumptions.map((item, idx) => (
            <li key={idx}>{item}</li>
          ))}
        </ul>
      </div>
    </div>
  );
};

export const ScenarioResultsView: React.FC<ScenarioResultsViewProps> = ({ currentUser, onLoginClick }) => {
  const [subTab, setSubTab] = useState<ScenarioSubTab>('validation');
  const [loading, setLoading] = useState(false);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [validationData, setValidationData] = useState<ValidationScenarioResults | null>(null);
  const [trafficData, setTrafficData] = useState<TrafficScenarioResults | null>(null);
  const [governanceData, setGovernanceData] = useState<GovernanceScenarioResults | null>(null);

  const loadActiveTab = async (tab: ScenarioSubTab) => {
    setLoading(true);
    setErrorMsg(null);
    setErrorStatus(null);
    try {
      if (tab === 'validation') {
        const res = await api.getValidationResults();
        setValidationData(res);
      } else if (tab === 'traffic') {
        const res = await api.getTrafficScenarioResults();
        setTrafficData(res);
      } else {
        const res = await api.getGovernanceScenarioResults();
        setGovernanceData(res);
      }
    } catch (err: any) {
      if (err instanceof ApiHttpError) {
        setErrorStatus(err.status);
        setErrorMsg(err.message);
      } else {
        setErrorMsg(err?.message || 'Unable to load scenario results.');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadActiveTab(subTab);
  }, [subTab, currentUser?.id, currentUser?.role]);

  const activeEnvelope =
    subTab === 'validation' ? validationData : subTab === 'traffic' ? trafficData : governanceData;

  return (
    <div style={{ maxWidth: '1320px', margin: '0 auto', padding: '24px' }}>
      {/* Page Title & Read-Only Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '14px', marginBottom: '20px' }}>
        <div>
          <h2 style={{ fontSize: '1.5rem', color: '#f8fafc', marginBottom: '4px' }}>
            Scenario Results (Read-Only Evaluation Archive)
          </h2>
          <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
            Serves frozen offline S1–S4 JSON results directly. No live simulations are executed here.
          </p>
        </div>

        {/* Sub-Tabs */}
        <div style={{
          display: 'flex',
          gap: '6px',
          background: 'rgba(255, 255, 255, 0.03)',
          padding: '4px',
          borderRadius: '12px',
          border: '1px solid var(--border-subtle)'
        }}>
          <button
            className={`btn btn-sm ${subTab === 'validation' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setSubTab('validation')}
          >
            <Database size={14} /> 1. Validation
          </button>
          <button
            className={`btn btn-sm ${subTab === 'traffic' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setSubTab('traffic')}
          >
            <Car size={14} /> 2. Traffic Scenarios
          </button>
          <button
            className={`btn btn-sm ${subTab === 'governance' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setSubTab('governance')}
          >
            <Briefcase size={14} /> 3. Governance
          </button>
        </div>
      </div>

      {/* Explicit 401 / 403 / Error States */}
      {errorMsg && (
        <div
          className="glass-panel"
          style={{
            padding: '28px',
            borderColor: errorStatus === 403 || errorStatus === 401 ? 'rgba(244, 63, 94, 0.45)' : 'rgba(245, 158, 11, 0.45)',
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
            alignItems: 'flex-start'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: '#fb7185', fontWeight: 700, fontSize: '1.05rem' }}>
            {errorStatus === 403 || errorStatus === 401 ? <Lock size={20} /> : <ShieldAlert size={20} />}
            <span>
              {errorStatus === 403
                ? 'Access Denied (403) — Role required: zone_head or admin'
                : errorStatus === 401
                ? 'Sign-In Required (401) — Role required: zone_head or admin'
                : `Scenario Results Error${errorStatus ? ` (${errorStatus})` : ''}`}
            </span>
          </div>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', margin: 0 }}>
            {errorStatus === 403
              ? `Signed in as ${currentUser?.email || 'current user'} (${currentUser?.role || 'unknown'}). Viewing S1-S4 scenario results requires role: zone_head or admin.`
              : errorMsg}
          </p>
          {!currentUser && (
            <button className="btn btn-primary btn-sm" onClick={onLoginClick}>
              Sign In as Zone Head or Admin
            </button>
          )}
        </div>
      )}

      {loading && !errorMsg && (
        <div className="glass-panel" style={{ padding: '28px', color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
          Loading frozen {subTab} scenario results...
        </div>
      )}

      {!loading && !errorMsg && activeEnvelope && (
        <>
          <ProvenanceAndAssumptions
            provenance={activeEnvelope.provenance}
            badge={activeEnvelope.badge}
            assumptions={activeEnvelope.assumptions}
          />
          {subTab === 'validation' && validationData && <ValidationTab data={validationData} />}
          {subTab === 'traffic' && trafficData && <TrafficScenariosTab data={trafficData} />}
          {subTab === 'governance' && governanceData && <GovernanceTab data={governanceData} />}
        </>
      )}
    </div>
  );
};
