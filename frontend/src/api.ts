/// <reference types="vite/client" />
import {
  User,
  Zone,
  Category,
  Issue,
  Report,
  AnalyticsSummary,
  ZoneComparisonResponse,
  ValidationScenarioResults,
  TrafficScenarioResults,
  GovernanceScenarioResults,
  TrafficVizBundle,
  LiveLabState,
  LiveLabProcessingEntry,
  LiveLabNetworkInfo
} from './types';

export class ApiHttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const configuredApiBase = import.meta.env?.VITE_API_BASE_URL?.trim();

const isNonLocalhostOrigin =
  typeof window !== 'undefined' &&
  Boolean(window.location.hostname) &&
  !['localhost', '127.0.0.1', '::1'].includes(window.location.hostname);

export const API_BASE =
  import.meta.env?.PROD && configuredApiBase
    ? configuredApiBase.replace(/\/+$/, '')
    : isNonLocalhostOrigin
      ? '/api/v1'
      : configuredApiBase || '/api/v1';

export const getFileUrl = (storagePath?: string): string => {
  if (!storagePath) return '';
  if (storagePath.startsWith('http://') || storagePath.startsWith('https://')) {
    return storagePath;
  }
  const cleanPath = storagePath.startsWith('/') ? storagePath.slice(1) : storagePath;
  if (API_BASE.startsWith('http://') || API_BASE.startsWith('https://')) {
    const apiOrigin = API_BASE.replace(/\/api\/v1\/?$/, '');
    return `${apiOrigin}/${cleanPath}`;
  }
  if (isNonLocalhostOrigin || API_BASE.startsWith('/')) {
    return `/${cleanPath}`;
  }
  const host = typeof window !== 'undefined' && window.location.hostname ? window.location.hostname : '127.0.0.1';
  return `http://${host}:8000/${cleanPath}`;
};

export const getAuthToken = (): string | null => {
  return localStorage.getItem('urban_token');
};

export const setAuthToken = (token: string, user: User) => {
  localStorage.setItem('urban_token', token);
  localStorage.setItem('urban_user', JSON.stringify(user));
};

export const clearAuth = () => {
  localStorage.removeItem('urban_token');
  localStorage.removeItem('urban_user');
};

export const getStoredUser = (): User | null => {
  const data = localStorage.getItem('urban_user');
  if (!data) return null;
  try {
    return JSON.parse(data);
  } catch {
    return null;
  }
};

const getHeaders = (isMultipart: boolean = false) => {
  const headers: Record<string, string> = {};
  if (!isMultipart) {
    headers['Content-Type'] = 'application/json';
  }
  const token = getAuthToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
};

const parseErrorMessage = (err: any, fallback: string): string => {
  if (!err) return fallback;
  if (typeof err.detail === 'string') return err.detail;
  if (Array.isArray(err.detail)) {
    return err.detail.map((item: any) => item.msg || item.message || JSON.stringify(item)).join('. ');
  }
  if (typeof err.message === 'string') return err.message;
  return fallback;
};

export const api = {
  // Auth
  async register(email: string, password: string, fullName: string) {
    const res = await fetch(`${API_BASE}/auth/register`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ email, password, full_name: fullName })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new Error(parseErrorMessage(err, 'Registration failed. Password must be at least 6 characters.'));
    }
    return res.json();
  },

  async login(email: string, password: string) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ email, password })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new Error(parseErrorMessage(err, 'Invalid email or password.'));
    }
    return res.json();
  },

  async getMe(): Promise<User> {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Session expired');
    return res.json();
  },

  // Zones & Categories
  async getZones(): Promise<Zone[]> {
    const res = await fetch(`${API_BASE}/zones`);
    if (!res.ok) throw new Error('Failed to fetch zones');
    return res.json();
  },

  async getCategories(): Promise<Category[]> {
    const res = await fetch(`${API_BASE}/categories`);
    if (!res.ok) throw new Error('Failed to fetch categories');
    return res.json();
  },

  async lookupZone(lat: number, lon: number): Promise<Zone> {
    const res = await fetch(`${API_BASE}/lookup-zone`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ latitude: lat, longitude: lon })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Point outside pilot zones' }));
      throw new Error(err.detail || 'Point outside pilot zones');
    }
    return res.json();
  },

  // AI Suggestion
  async suggestCategory(description: string) {
    const res = await fetch(`${API_BASE}/reports/suggest-category`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ description })
    });
    if (!res.ok) return null;
    return res.json();
  },

  // Reports
  async submitReport(formData: FormData): Promise<Report> {
    const res = await fetch(`${API_BASE}/reports`, {
      method: 'POST',
      headers: getHeaders(true),
      body: formData
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to submit report' }));
      throw new Error(err.detail || 'Failed to submit report');
    }
    return res.json();
  },

  async getMyReports(): Promise<Report[]> {
    const res = await fetch(`${API_BASE}/reports/mine`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Failed to load my reports');
    return res.json();
  },

  async getAllReports(params?: { zone_id?: string; category_id?: string }): Promise<Report[]> {
    const query = new URLSearchParams(params as any).toString();
    const res = await fetch(`${API_BASE}/reports?${query}`);
    if (!res.ok) throw new Error('Failed to load reports');
    return res.json();
  },

  // Issues
  async getIssues(params?: { zone_id?: string; category_id?: string; status?: string }): Promise<Issue[]> {
    const query = new URLSearchParams(params as any).toString();
    const res = await fetch(`${API_BASE}/issues?${query}`);
    if (!res.ok) throw new Error('Failed to load tracked issues');
    return res.json();
  },

  async getIssue(id: string): Promise<Issue> {
    const res = await fetch(`${API_BASE}/issues/${id}`);
    if (!res.ok) throw new Error('Failed to load issue');
    return res.json();
  },

  async updateIssueStatus(id: string, status: string, reason?: string): Promise<Issue> {
    const res = await fetch(`${API_BASE}/issues/${id}/status`, {
      method: 'PATCH',
      headers: getHeaders(),
      body: JSON.stringify({ status, reason })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to update status' }));
      throw new Error(err.detail || 'Failed to update status');
    }
    return res.json();
  },

  async submitFeedback(id: string, verdict: 'fixed' | 'not_fixed', rating?: number, comment?: string) {
    const res = await fetch(`${API_BASE}/issues/${id}/feedback`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ verdict, rating, comment })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Feedback submission failed' }));
      throw new Error(err.detail || 'Feedback submission failed');
    }
    return res.json();
  },

  // Analytics
  async getAnalytics(): Promise<AnalyticsSummary> {
    const res = await fetch(`${API_BASE}/analytics/summary`);
    if (!res.ok) throw new Error('Failed to load analytics');
    return res.json();
  },

  async getRelativePerformance(): Promise<any[]> {
    const res = await fetch(`${API_BASE}/analytics/relative-performance`);
    if (!res.ok) throw new Error('Failed to load relative performance');
    return res.json();
  },

  async getDemoPersonas(): Promise<any[]> {
    const res = await fetch(`${API_BASE}/analytics/demo-personas`);
    if (!res.ok) throw new Error('Failed to load personas');
    return res.json();
  },

  async getZoneComparison(): Promise<ZoneComparisonResponse> {
    const res = await fetch(`${API_BASE}/analytics/zone-comparison`);
    if (!res.ok) throw new Error('Failed to load zone comparison');
    return res.json();
  },

  // Scenario Results (Stage S6 read-only, zone_head/admin only)
  async getValidationResults(): Promise<ValidationScenarioResults> {
    const res = await fetch(`${API_BASE}/scenario-results/validation`, {
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new ApiHttpError(res.status, parseErrorMessage(err, 'Failed to load validation scenario results'));
    }
    return res.json();
  },

  async getTrafficScenarioResults(): Promise<TrafficScenarioResults> {
    const res = await fetch(`${API_BASE}/scenario-results/traffic`, {
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new ApiHttpError(res.status, parseErrorMessage(err, 'Failed to load traffic scenario results'));
    }
    return res.json();
  },

  async getGovernanceScenarioResults(): Promise<GovernanceScenarioResults> {
    const res = await fetch(`${API_BASE}/scenario-results/governance`, {
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new ApiHttpError(res.status, parseErrorMessage(err, 'Failed to load governance scenario results'));
    }
    return res.json();
  },

  // Traffic Visualisation (Stage S7a read-only, zone_head/admin only)
  async getTrafficVizBundle(pairKey: 'pair_a' | 'pair_b'): Promise<TrafficVizBundle> {
    const res = await fetch(`${API_BASE}/traffic-viz/${pairKey}`, {
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      throw new ApiHttpError(res.status, parseErrorMessage(err, `Failed to load traffic visualisation (${pairKey})`));
    }
    return res.json();
  },

  // Live Lab (Stage S8 isolated pipeline, zone_head/admin only)
  async getLiveLabState(): Promise<LiveLabState> {
    const res = await fetch(`${API_BASE}/live-lab/state`, { headers: getHeaders() });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to load Live Lab state'));
    }
    return res.json();
  },

  async getLiveLabNetworkInfo(): Promise<LiveLabNetworkInfo> {
    const res = await fetch(`${API_BASE}/live-lab/network-info`, { headers: getHeaders() });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to load Live Lab network info'));
    }
    return res.json();
  },

  async startLiveLabStream(seed = 2024, speed = 1.0): Promise<any> {
    const res = await fetch(`${API_BASE}/live-lab/stream/start`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ seed, speed })
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to start stream'));
    }
    return res.json();
  },

  async pauseLiveLabStream(): Promise<any> {
    const res = await fetch(`${API_BASE}/live-lab/stream/pause`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to pause stream'));
    }
    return res.json();
  },

  async stepLiveLabPipeline(): Promise<any> {
    const res = await fetch(`${API_BASE}/live-lab/stream/step`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to step pipeline'));
    }
    return res.json();
  },

  async updateLiveLabConfig(cfg: { speed?: number; traffic_exposure_enabled?: boolean }): Promise<any> {
    const res = await fetch(`${API_BASE}/live-lab/stream/config`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify(cfg)
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to update Live Lab config'));
    }
    return res.json();
  },

  async submitLiveLabReport(payload: {
    description: string;
    category_id: string;
    latitude: number;
    longitude: number;
  }): Promise<LiveLabProcessingEntry> {
    const res = await fetch(`${API_BASE}/live-lab/reports`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to submit Live Lab report'));
    }
    return res.json();
  },

  async resetLiveLab(): Promise<any> {
    const res = await fetch(`${API_BASE}/live-lab/reset`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      let err: any = null;
      try { err = JSON.parse(txt); } catch {}
      throw new ApiHttpError(res.status, parseErrorMessage(err, txt || 'Failed to reset Live Lab'));
    }
    return res.json();
  }
};
