import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { createClient } from '@supabase/supabase-js';
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  Briefcase,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Columns2,
  MapPin,
  MessageSquare,
  Phone,
  Plus,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  SlidersHorizontal,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import {
  AttentionQueue,
  Button,
  Card,
  ConversationMessage,
  EmptyState,
  Illustration,
  JobTimeline,
  ModeBadge,
  StatusBadge,
  TechnicianCard,
  type BookingStatus,
} from '../components';
import { BRAND_CONFIG } from '../config/brand';
import type {
  AutonomyMode,
  OwnerConversationDetailResponse,
  OwnerJobDetailResponse,
  OwnerJobItem,
  OwnerSnapshotResponse,
  OwnerTechnicianItem,
  SystemStatusResponse,
} from '../types/api';

type DashboardTab = 'operations' | 'metrics' | 'settings';
type ScheduleFilter = 'today' | 'all';

const AUTONOMY_OPTIONS: Array<{ value: AutonomyMode; label: string; desc: string }> = [
  {
    value: 'conservative',
    label: 'Conservative',
    desc: 'Every booking is saved as pending review for owner confirmation before assignment.',
  },
  {
    value: 'balanced',
    label: 'Balanced',
    desc: 'Standard eligible jobs auto-confirm and assign; hazards, complaints, and conflicts escalate.',
  },
  {
    value: 'autonomous',
    label: 'Autonomous',
    desc: 'Fast-tracks all eligible bookings automatically while still guarding safety & conflicts.',
  },
];

const TRANSITION_LABELS: Record<string, string> = {
  confirmed: 'Confirm Slot',
  assigned: 'Approve & Assign',
  in_progress: 'Start Job',
  completed: 'Mark Completed',
  cancelled: 'Reject / Cancel',
};

const EVENT_TITLES: Record<string, string> = {
  booking_created: 'Booking created',
  technician_assigned: 'Technician assigned',
  status_changed: 'Job status updated',
  seeded_demo_job: 'Sample demo booking seeded',
};

function fmtIstDateTime(iso: string): string {
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: 'numeric',
      month: 'short',
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function fmtIstRange(startIso: string, endIso: string): string {
  try {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const d = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      weekday: 'short',
      day: 'numeric',
      month: 'short',
    }).format(start);
    const t = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: 'numeric',
      minute: '2-digit',
    });
    return `${d} · ${t.format(start)} – ${t.format(end)} IST`;
  } catch {
    return `${startIso} – ${endIso}`;
  }
}

function TechnicianConfigRow({
  tech,
  services,
  busy,
  onSave,
}: {
  tech: OwnerTechnicianItem;
  services: OwnerSnapshotResponse['services'];
  busy: boolean;
  onSave: (
    techId: string,
    payload: { active?: boolean; start_time?: string; end_time?: string; service_ids?: string[] }
  ) => Promise<void>;
}) {
  const [startTime, setStartTime] = useState(tech.start_time);
  const [endTime, setEndTime] = useState(tech.end_time);

  const toggleSkill = (serviceId: string) => {
    const next = tech.service_ids.includes(serviceId)
      ? tech.service_ids.filter((id) => id !== serviceId)
      : [...tech.service_ids, serviceId];
    void onSave(tech.id, { service_ids: next });
  };

  return (
    <div className="rounded-2xl border border-[#DDD4C6] bg-[#FFFFFF] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-bold text-[#272824]">{tech.name}</p>
          <p className="text-xs text-[#5F5E57]">{tech.phone || 'No phone'}</p>
        </div>
        <Button
          size="sm"
          variant={tech.active ? 'secondary' : 'ghost'}
          disabled={busy}
          onClick={() => void onSave(tech.id, { active: !tech.active })}
        >
          {tech.active ? 'Active on Roster' : 'Off Duty'}
        </Button>
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-[#5F5E57]">
          Shift Start (IST)
          <input
            type="time"
            value={startTime}
            onChange={(e) => setStartTime(e.target.value)}
            className="mt-1 block rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-2.5 py-1.5 text-xs font-medium text-[#272824]"
          />
        </label>
        <label className="text-xs text-[#5F5E57]">
          Shift End (IST)
          <input
            type="time"
            value={endTime}
            onChange={(e) => setEndTime(e.target.value)}
            className="mt-1 block rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-2.5 py-1.5 text-xs font-medium text-[#272824]"
          />
        </label>
        <Button
          size="sm"
          variant="secondary"
          disabled={busy}
          onClick={() => void onSave(tech.id, { start_time: startTime, end_time: endTime })}
        >
          Save Shift
        </Button>
      </div>

      <div>
        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#5F5E57]">
          Assigned Capabilities
        </p>
        <div className="flex flex-wrap gap-1.5">
          {services.map((svc) => {
            const has = tech.service_ids.includes(svc.id);
            return (
              <button
                key={svc.id}
                type="button"
                disabled={busy}
                onClick={() => toggleSkill(svc.id)}
                className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                  has
                    ? 'border-[#272824] bg-[#272824] text-[#F8F6F1]'
                    : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#5F5E57] hover:border-[#C47B53]'
                }`}
              >
                {svc.name}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function OwnerDashboardPage() {
  const [snapshot, setSnapshot] = useState<OwnerSnapshotResponse | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const [activeTab, setActiveTab] = useState<DashboardTab>('operations');
  const [scheduleFilter, setScheduleFilter] = useState<ScheduleFilter>('today');
  const [splitDemo, setSplitDemo] = useState(false);

  const [selectedJobDetail, setSelectedJobDetail] = useState<OwnerJobDetailResponse | null>(null);
  const [selectedTechPick, setSelectedTechPick] = useState<string>('');
  const [selectedConvDetail, setSelectedConvDetail] = useState<OwnerConversationDetailResponse | null>(null);
  const [resolveNotes, setResolveNotes] = useState('');

  // Business config draft overrides (null = mirrors latest snapshot)
  const [bizNameDraft, setBizNameDraft] = useState<string | null>(null);
  const [bizStartDraft, setBizStartDraft] = useState<string | null>(null);
  const [bizEndDraft, setBizEndDraft] = useState<string | null>(null);
  const [newAreaName, setNewAreaName] = useState('');
  const [newAreaAliases, setNewAreaAliases] = useState('');

  const attentionRef = useRef<HTMLDivElement | null>(null);

  const supaUrl = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.trim();
  const supaKey = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined)?.trim();
  const supabaseRealtimeEnabled = Boolean(
    supaUrl &&
      supaKey &&
      !supaUrl.toLowerCase().includes('your-') &&
      !supaKey.toLowerCase().includes('your_')
  );

  const loadSnapshot = useCallback(async () => {
    try {
      const [snapRes, statusRes] = await Promise.all([
        fetch('/api/owner/snapshot'),
        fetch('/api/status').catch(() => null),
      ]);
      if (!snapRes.ok) throw new Error(`Dashboard load failed (HTTP ${snapRes.status})`);
      const data = (await snapRes.json()) as OwnerSnapshotResponse;
      setSnapshot(data);
      setError(null);
      if (statusRes && statusRes.ok) {
        setSystemStatus((await statusRes.json()) as SystemStatusResponse);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load owner dashboard.');
    } finally {
      setLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  const refreshManual = () => {
    setIsRefreshing(true);
    void loadSnapshot();
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch('/api/owner/snapshot'),
      fetch('/api/status').catch(() => null),
    ])
      .then(async ([snapRes, statusRes]) => {
        if (!snapRes.ok) throw new Error(`Dashboard load failed (HTTP ${snapRes.status})`);
        const data = (await snapRes.json()) as OwnerSnapshotResponse;
        const st =
          statusRes && statusRes.ok
            ? ((await statusRes.json()) as SystemStatusResponse)
            : null;
        if (!active) return;
        setSnapshot(data);
        setError(null);
        if (st) setSystemStatus(st);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load owner dashboard.');
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
          setIsRefreshing(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedJobDetail && !selectedConvDetail) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setSelectedJobDetail(null);
        setSelectedConvDetail(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedConvDetail, selectedJobDetail]);

  // Live sync: BroadcastChannel + optional Supabase Realtime + visibility-aware polling
  useEffect(() => {
    let bc: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== 'undefined') {
      try {
        bc = new BroadcastChannel('kaarya-updates');
        bc.onmessage = () => void loadSnapshot();
      } catch {
        bc = null;
      }
    }

    let supaChannel: ReturnType<ReturnType<typeof createClient>['channel']> | null = null;
    let supaClient: ReturnType<typeof createClient> | null = null;
    if (supabaseRealtimeEnabled && supaUrl && supaKey) {
      try {
        supaClient = createClient(supaUrl, supaKey);
        supaChannel = supaClient
          .channel('kaarya-owner-live')
          .on('postgres_changes', { event: '*', schema: 'public', table: 'jobs' }, () => {
            void loadSnapshot();
          })
          .on('postgres_changes', { event: '*', schema: 'public', table: 'conversations' }, () => {
            void loadSnapshot();
          })
          .on('postgres_changes', { event: '*', schema: 'public', table: 'job_events' }, () => {
            void loadSnapshot();
          })
          .subscribe();
      } catch {
        supaClient = null;
        supaChannel = null;
      }
    }

    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadSnapshot();
      }
    }, 5000);

    return () => {
      window.clearInterval(timer);
      if (bc) bc.close();
      if (supaClient && supaChannel) {
        void supaClient.removeChannel(supaChannel);
      }
    };
  }, [loadSnapshot, supaKey, supaUrl, supabaseRealtimeEnabled]);

  const openJob = async (jobId: string) => {
    setActionError(null);
    setSelectedConvDetail(null);
    try {
      const res = await fetch(`/api/owner/jobs/${jobId}`);
      if (!res.ok) throw new Error(`Unable to load job details (HTTP ${res.status})`);
      const detail = (await res.json()) as OwnerJobDetailResponse;
      setSelectedJobDetail(detail);
      setSelectedTechPick(
        detail.job.assigned_technician_id || detail.eligible_technicians[0]?.id || ''
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to open job.');
    }
  };

  const openConversation = async (conversationId: string) => {
    setActionError(null);
    setSelectedJobDetail(null);
    setResolveNotes('');
    try {
      const res = await fetch(`/api/owner/conversations/${conversationId}`);
      if (!res.ok) throw new Error(`Unable to load transcript (HTTP ${res.status})`);
      setSelectedConvDetail((await res.json()) as OwnerConversationDetailResponse);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to open conversation.');
    }
  };

  const handleJobStatus = async (jobId: string, status: BookingStatus) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/jobs/${jobId}/status`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: { reason?: string } } | null;
        throw new Error(body?.detail?.reason || `Status update failed (HTTP ${res.status})`);
      }
      await loadSnapshot();
      if (selectedJobDetail?.job.id === jobId) {
        await openJob(jobId);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update status.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleAssignTechnician = async (jobId: string) => {
    if (!selectedTechPick) return;
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/jobs/${jobId}/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ technician_id: selectedTechPick }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: { reason?: string } } | null;
        throw new Error(
          body?.detail?.reason === 'technician_unavailable'
            ? 'Selected technician is busy or outside shift for that slot.'
            : body?.detail?.reason || `Assignment failed (HTTP ${res.status})`
        );
      }
      await loadSnapshot();
      await openJob(jobId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not assign technician.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleResolveConversation = async (conversationId: string) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/conversations/${conversationId}/resolve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notes: resolveNotes }),
      });
      if (!res.ok) throw new Error(`Could not resolve request (HTTP ${res.status})`);
      setSelectedConvDetail(null);
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not mark resolved.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleBusinessUpdate = async (patch: {
    name?: string;
    start_hour?: string;
    end_hour?: string;
    autonomy_mode?: AutonomyMode;
  }) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch('/api/owner/business', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || `Save failed (HTTP ${res.status})`);
      }
      setBizNameDraft(null);
      setBizStartDraft(null);
      setBizEndDraft(null);
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update business settings.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleServiceUpdate = async (
    serviceId: string,
    patch: { active?: boolean; duration_minutes?: number }
  ) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/services/${serviceId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) throw new Error(`Service update failed (HTTP ${res.status})`);
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update service.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleAreaToggle = async (areaId: string, active: boolean) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/areas/${areaId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
      });
      if (!res.ok) throw new Error(`Area update failed (HTTP ${res.status})`);
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update locality.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleAddArea = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newAreaName.trim()) return;
    setActionBusy(true);
    setActionError(null);
    try {
      const aliases = newAreaAliases
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean);
      const res = await fetch('/api/owner/areas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ locality_name: newAreaName.trim(), aliases }),
      });
      if (!res.ok) throw new Error(`Add locality failed (HTTP ${res.status})`);
      setNewAreaName('');
      setNewAreaAliases('');
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to add locality.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleTechnicianUpdate = async (
    techId: string,
    payload: { active?: boolean; start_time?: string; end_time?: string; service_ids?: string[] }
  ) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/owner/technicians/${techId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || `Technician update failed (HTTP ${res.status})`);
      }
      await loadSnapshot();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update technician.');
    } finally {
      setActionBusy(false);
    }
  };

  const visibleJobs: OwnerJobItem[] = useMemo(() => {
    if (!snapshot) return [];
    return scheduleFilter === 'today' ? snapshot.todays_jobs : snapshot.jobs;
  }, [scheduleFilter, snapshot]);

  if (loading && !snapshot) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-12 text-center text-sm text-[#5F5E57] sm:px-6">
        Loading {BRAND_CONFIG.demoBusiness.name} operations desk…
      </main>
    );
  }

  if (error && !snapshot) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
        <Card variant="default" className="space-y-4">
          <div className="flex items-start gap-2.5 text-sm text-[#272824]">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#A55F39]" />
            <div>
              <h1 className="font-bold">Unable to load Owner Desk</h1>
              <p className="mt-1 text-xs text-[#5F5E57]">{error}</p>
            </div>
          </div>
          <Button size="sm" variant="primary" onClick={() => void loadSnapshot()}>
            Retry
          </Button>
        </Card>
      </main>
    );
  }

  if (!snapshot) return null;

  const dashboardBody = (
    <div className="space-y-6">
      {/* Header Command Bar */}
      <Card variant="default" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="h-14 w-14 shrink-0 overflow-hidden rounded-2xl border border-[#DDD4C6] bg-[#EAE1D4]/70">
              <Illustration name="businessOwner" className="h-full w-full object-contain" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
                  Owner Operations Desk
                </span>
                <span className="inline-flex items-center gap-1 rounded-full border border-[#A5B59A] bg-[#A5B59A]/20 px-2.5 py-0.5 text-[11px] font-semibold text-[#272824]">
                  <span className="h-1.5 w-1.5 rounded-full bg-[#4E6143]" />
                  {supabaseRealtimeEnabled ? 'Supabase Realtime' : 'Live Auto-Sync'}
                </span>
              </div>
              <h1 className="text-xl font-bold tracking-tight text-[#272824] sm:text-2xl">
                {snapshot.business.name}
              </h1>
              <p className="text-xs text-[#5F5E57]">
                {snapshot.business.operating_hours.start} – {snapshot.business.operating_hours.end} IST ·{' '}
                {snapshot.today_ist}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {systemStatus && (
              <ModeBadge
                mode={systemStatus.mode}
                voiceReady={systemStatus.voice_pipeline_ready}
              />
            )}
            <Button
              size="sm"
              variant={splitDemo ? 'primary' : 'secondary'}
              icon={<Columns2 className="h-3.5 w-3.5" />}
              onClick={() => setSplitDemo((v) => !v)}
            >
              {splitDemo ? 'Exit Split View' : 'Split Demo View'}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={isRefreshing}
              icon={<RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />}
              onClick={refreshManual}
            >
              Refresh
            </Button>
          </div>
        </div>

        {/* Autonomy Quick Switcher + Workspace Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#EAE1D4] pt-4">
          <div role="tablist" aria-label="Dashboard sections" className="flex flex-wrap gap-1.5">
            {[
              { id: 'operations' as const, label: 'Operations', icon: Briefcase },
              { id: 'metrics' as const, label: 'Product Metrics', icon: BarChart3 },
              { id: 'settings' as const, label: 'Business Settings', icon: SettingsIcon },
            ].map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  aria-selected={active}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
                    active
                      ? 'border-[#272824] bg-[#272824] text-[#F8F6F1]'
                      : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#5F5E57] hover:border-[#C47B53] hover:text-[#272824]'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 flex items-center gap-1 text-xs font-medium text-[#5F5E57]">
              <SlidersHorizontal className="h-3.5 w-3.5 text-[#A55F39]" />
              Autonomy:
            </span>
            {AUTONOMY_OPTIONS.map((opt) => {
              const selected = snapshot.business.autonomy_mode === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  disabled={actionBusy}
                  aria-pressed={selected}
                  onClick={() => void handleBusinessUpdate({ autonomy_mode: opt.value })}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                    selected
                      ? 'border-[#A55F39] bg-[#C47B53] text-[#F8F6F1]'
                      : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#272824] hover:border-[#C47B53]'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {actionError && (
          <div className="flex items-start gap-2 rounded-xl border border-[#C47B53] bg-[#C47B53]/15 p-3 text-xs text-[#272824]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
            <span>{actionError}</span>
          </div>
        )}
      </Card>

      {/* Overview KPI Strip */}
      <section aria-label="Overview metrics" className="grid grid-cols-2 gap-3 sm:grid-cols-4 sm:gap-4">
        <Card variant="subtle" className="p-4 sm:p-5">
          <p className="text-xs font-semibold text-[#5F5E57]">New Enquiries Today</p>
          <p className="mt-1.5 text-2xl font-bold text-[#272824]">
            {snapshot.overview.new_enquiries_today}
          </p>
          <p className="mt-0.5 text-[11px] text-[#5F5E57]">Voice &amp; text sessions</p>
        </Card>

        <Card variant="subtle" className="p-4 sm:p-5">
          <p className="text-xs font-semibold text-[#5F5E57]">Confirmed Bookings Today</p>
          <p className="mt-1.5 text-2xl font-bold text-[#4E6143]">
            {snapshot.overview.confirmed_bookings_today}
          </p>
          <p className="mt-0.5 text-[11px] text-[#5F5E57]">Scheduled in IST</p>
        </Card>

        <button
          type="button"
          onClick={() => {
            setActiveTab('operations');
            attentionRef.current?.scrollIntoView({ behavior: 'smooth' });
          }}
          className="cursor-pointer text-left"
        >
          <Card
            variant="subtle"
            className={`h-full p-4 transition sm:p-5 ${
              snapshot.overview.jobs_requiring_attention > 0
                ? 'border-[#C47B53] bg-[#C47B53]/10'
                : ''
            }`}
          >
            <p className="text-xs font-semibold text-[#5F5E57]">Jobs Requiring Attention</p>
            <p className="mt-1.5 text-2xl font-bold text-[#A55F39]">
              {snapshot.overview.jobs_requiring_attention}
            </p>
            <p className="mt-0.5 text-[11px] text-[#5F5E57]">Escalations &amp; reviews</p>
          </Card>
        </button>

        <Card variant="subtle" className="p-4 sm:p-5">
          <p className="text-xs font-semibold text-[#5F5E57]">Active Jobs</p>
          <p className="mt-1.5 text-2xl font-bold text-[#272824]">
            {snapshot.overview.active_jobs}
          </p>
          <p className="mt-0.5 text-[11px] text-[#5F5E57]">Confirmed through in-progress</p>
        </Card>
      </section>

      {activeTab === 'operations' && (
        <div role="tabpanel" className="space-y-6">
          {/* Needs Your Attention Queue */}
          <section ref={attentionRef} className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-bold text-[#272824]">
                <ShieldCheck className="h-4 w-4 text-[#A55F39]" />
                Needs Your Attention
              </h2>
              <span className="text-xs text-[#5F5E57]">
                {snapshot.attention_items.length} item
                {snapshot.attention_items.length === 1 ? '' : 's'}
              </span>
            </div>
            <AttentionQueue
              items={snapshot.attention_items.map((item) => ({
                id: item.id,
                title: item.title,
                reason: item.reason,
                customerSummary: item.customer_summary,
                urgent: item.urgent,
              }))}
              onReview={(id) => {
                const match = snapshot.attention_items.find((x) => x.id === id);
                if (!match) return;
                if (match.kind === 'job' && match.job_id) {
                  void openJob(match.job_id);
                } else if (match.conversation_id) {
                  void openConversation(match.conversation_id);
                }
              }}
            />
          </section>

          {/* Schedule + Incoming Requests */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Schedule */}
            <Card variant="default" className="space-y-4 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE1D4] pb-3">
                <h2 className="flex items-center gap-2 text-base font-bold text-[#272824]">
                  <CalendarCheck className="h-4 w-4 text-[#A55F39]" />
                  {scheduleFilter === 'today' ? "Today's Schedule" : 'All Scheduled Jobs'}
                </h2>
                <div className="flex gap-1 rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] p-1 text-xs font-semibold">
                  <button
                    type="button"
                    onClick={() => setScheduleFilter('today')}
                    className={`cursor-pointer rounded-lg px-2.5 py-1 transition ${
                      scheduleFilter === 'today'
                        ? 'bg-[#272824] text-[#F8F6F1]'
                        : 'text-[#5F5E57]'
                    }`}
                  >
                    Today ({snapshot.todays_jobs.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setScheduleFilter('all')}
                    className={`cursor-pointer rounded-lg px-2.5 py-1 transition ${
                      scheduleFilter === 'all'
                        ? 'bg-[#272824] text-[#F8F6F1]'
                        : 'text-[#5F5E57]'
                    }`}
                  >
                    All Jobs ({snapshot.jobs.length})
                  </button>
                </div>
              </div>

              {visibleJobs.length === 0 ? (
                <EmptyState
                  illustration="emptySchedule"
                  title="No jobs in this view"
                  description="Switch to All Jobs or open /book to create a new voice or text booking."
                  action={
                    <div className="flex flex-wrap items-center justify-center gap-2">
                      {scheduleFilter === 'today' && snapshot.jobs.length > 0 && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setScheduleFilter('all')}
                        >
                          View All Jobs ({snapshot.jobs.length})
                        </Button>
                      )}
                      <Link
                        to="/book"
                        className="kaarya-press inline-flex items-center gap-1.5 rounded-2xl border border-[#272824] bg-[#272824] px-3.5 py-2 text-xs font-semibold text-[#F8F6F1]"
                      >
                        <span>Open Customer Desk</span>
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                  }
                />
              ) : (
                <div className="space-y-3">
                  {visibleJobs.map((job) => (
                    <div
                      key={job.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1]/75 p-3.5 transition hover:border-[#C47B53]"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-bold text-[#272824]">
                            {job.service_name || 'Plumbing Service'}
                          </span>
                          <StatusBadge status={job.status} />
                        </div>
                        <p className="text-xs font-medium text-[#272824]">
                          {job.customer_name || 'Customer'}{' '}
                          {job.customer_phone ? `· ${job.customer_phone}` : ''}
                        </p>
                        <p className="flex flex-wrap items-center gap-3 text-xs text-[#5F5E57]">
                          <span className="inline-flex items-center gap-1">
                            <Clock className="h-3 w-3 text-[#A55F39]" />
                            {fmtIstRange(job.scheduled_start, job.scheduled_end)}
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="h-3 w-3 text-[#A55F39]" />
                            {job.locality || 'Mumbai'}
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <UserCheck className="h-3 w-3 text-[#4E6143]" />
                            {job.technician_name || 'Unassigned'}
                          </span>
                        </p>
                      </div>
                      <Button size="sm" variant="secondary" onClick={() => void openJob(job.id)}>
                        Open Job
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            {/* Incoming Requests */}
            <Card variant="default" className="space-y-4 lg:col-span-5">
              <div className="flex items-center justify-between border-b border-[#EAE1D4] pb-3">
                <h2 className="flex items-center gap-2 text-base font-bold text-[#272824]">
                  <MessageSquare className="h-4 w-4 text-[#A55F39]" />
                  Incoming Requests
                </h2>
                <span className="text-xs text-[#5F5E57]">
                  {snapshot.conversations.length} logged
                </span>
              </div>

              {snapshot.conversations.length === 0 ? (
                <p className="rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-4 text-center text-xs text-[#5F5E57]">
                  No incoming voice or text requests yet.
                </p>
              ) : (
                <div className="max-h-[460px] space-y-2.5 overflow-y-auto pr-1">
                  {snapshot.conversations.slice(0, 12).map((conv) => {
                    const st = conv.structured_state || {};
                    const linkedJob = snapshot.jobs.find((j) => j.conversation_id === conv.id);
                    return (
                      <div
                        key={conv.id}
                        className="rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-bold text-[#272824]">
                            {st.customer_name || st.service_requested || 'Voice/Text Enquiry'}
                          </span>
                          <span className="rounded-full border border-[#DDD4C6] bg-[#FFFFFF] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#5F5E57]">
                            {conv.channel === 'web_voice' ? 'Voice' : 'Text'} · {conv.status}
                          </span>
                        </div>
                        <p className="mt-1 text-[#5F5E57]">
                          {[st.service_requested, st.locality, st.customer_phone]
                            .filter(Boolean)
                            .join(' · ') || 'Capturing details…'}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[11px] text-[#5F5E57]">
                            {fmtIstDateTime(conv.created_at)}
                          </span>
                          <div className="flex gap-1.5">
                            {linkedJob && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => void openJob(linkedJob.id)}
                              >
                                Job
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => void openConversation(conv.id)}
                            >
                              Transcript
                            </Button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </Card>
          </div>

          {/* Technician Availability */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-bold text-[#272824]">
                <Users className="h-4 w-4 text-[#A55F39]" />
                Technician Availability
              </h2>
              <span className="text-xs text-[#5F5E57]">
                {snapshot.technicians.filter((t) => t.active).length} active on roster
              </span>
            </div>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {snapshot.technicians.map((tech) => (
                <TechnicianCard
                  key={tech.id}
                  name={tech.name}
                  phone={tech.phone || undefined}
                  specialties={tech.specialties}
                  availabilityLabel={tech.availability_label}
                  status={tech.status}
                />
              ))}
            </div>
          </section>

          {/* Recent Activity */}
          <Card variant="default" className="space-y-3">
            <div className="flex items-center justify-between border-b border-[#EAE1D4] pb-3">
              <h2 className="flex items-center gap-2 text-base font-bold text-[#272824]">
                <Activity className="h-4 w-4 text-[#A55F39]" />
                Recent Activity
              </h2>
              <span className="text-xs text-[#5F5E57]">Append-only job events</span>
            </div>
            {snapshot.recent_events.length === 0 ? (
              <p className="text-xs text-[#5F5E57]">No job events recorded yet.</p>
            ) : (
              <ul className="divide-y divide-[#EAE1D4] text-xs">
                {snapshot.recent_events.slice(0, 12).map((ev) => (
                  <li key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <span className="font-semibold text-[#272824]">
                        {EVENT_TITLES[ev.event_type] || ev.event_type}
                      </span>{' '}
                      <span className="text-[#5F5E57]">
                        · {ev.service_name || 'Job'} ({ev.customer_name || 'Customer'}
                        {ev.locality ? `, ${ev.locality}` : ''}) · by {ev.actor_type}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] text-[#5F5E57]">
                        {fmtIstDateTime(ev.created_at)}
                      </span>
                      <Button size="sm" variant="ghost" onClick={() => void openJob(ev.job_id)}>
                        View
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}

      {activeTab === 'metrics' && (
        <div role="tabpanel" className="space-y-4">
          <Card variant="default" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#EAE1D4] pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
                  Primary Outcome Metric
                </p>
                <h2 className="text-lg font-bold text-[#272824]">
                  Eligible Enquiry to Confirmed Booking Conversion
                </h2>
              </div>
              <div className="text-right">
                <p className="text-3xl font-bold text-[#4E6143]">
                  {snapshot.metrics.eligible_conversion_pct !== null
                    ? `${snapshot.metrics.eligible_conversion_pct}%`
                    : '—'}
                </p>
                <p className="text-xs text-[#5F5E57]">
                  {snapshot.metrics.conversation_confirmed_bookings} confirmed of{' '}
                  {snapshot.metrics.eligible_enquiries} eligible enquiries
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                { label: 'Total Enquiries', value: snapshot.metrics.total_enquiries },
                { label: 'Confirmed Bookings', value: snapshot.metrics.confirmed_bookings },
                { label: 'Requests Needing Attention', value: snapshot.metrics.attention_required },
                {
                  label: 'Avg Time to Confirmation',
                  value:
                    snapshot.metrics.avg_confirmation_seconds !== null
                      ? `${snapshot.metrics.avg_confirmation_seconds}s`
                      : '—',
                },
                {
                  label: '% Eligible Bookings Automated',
                  value:
                    snapshot.metrics.automated_eligible_pct !== null
                      ? `${snapshot.metrics.automated_eligible_pct}%`
                      : '—',
                },
                { label: 'Assignment Conflicts', value: snapshot.metrics.assignment_conflicts },
                { label: 'Abandoned Conversations', value: snapshot.metrics.abandoned_conversations },
                {
                  label: 'Incomplete Customer Details',
                  value: snapshot.metrics.incomplete_details_count,
                },
              ].map((m) => (
                <div
                  key={m.label}
                  className="rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-4"
                >
                  <p className="text-xs font-medium text-[#5F5E57]">{m.label}</p>
                  <p className="mt-1.5 text-xl font-bold text-[#272824]">{m.value}</p>
                </div>
              ))}
            </div>

            <p className="text-xs text-[#5F5E57]">
              All metrics are computed strictly from stored database records. Telephone/PSTN missed-call claims are excluded from this web-voice MVP.
            </p>
          </Card>
        </div>
      )}

      {activeTab === 'settings' && (
        <div role="tabpanel" className="space-y-6">
          {/* Business Identity & Hours + Automation Mode */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card variant="default" className="space-y-4">
              <div>
                <h2 className="text-base font-bold text-[#272824]">Business Name &amp; Hours</h2>
                <p className="mt-0.5 text-xs text-[#5F5E57]">
                  Slots are offered to callers only inside these daily IST operating hours.
                </p>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleBusinessUpdate({
                    name: bizNameDraft ?? snapshot.business.name,
                    start_hour: bizStartDraft ?? snapshot.business.operating_hours.start,
                    end_hour: bizEndDraft ?? snapshot.business.operating_hours.end,
                  });
                }}
                className="space-y-3"
              >
                <label className="block text-xs font-semibold text-[#272824]">
                  Business Name
                  <input
                    type="text"
                    value={bizNameDraft ?? snapshot.business.name}
                    onChange={(e) => setBizNameDraft(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 py-2 text-sm text-[#272824]"
                  />
                </label>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-semibold text-[#272824]">
                    Opening Hour (IST)
                    <input
                      type="time"
                      value={bizStartDraft ?? snapshot.business.operating_hours.start}
                      onChange={(e) => setBizStartDraft(e.target.value)}
                      className="mt-1 w-full rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 py-2 text-sm text-[#272824]"
                    />
                  </label>
                  <label className="block text-xs font-semibold text-[#272824]">
                    Closing Hour (IST)
                    <input
                      type="time"
                      value={bizEndDraft ?? snapshot.business.operating_hours.end}
                      onChange={(e) => setBizEndDraft(e.target.value)}
                      className="mt-1 w-full rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 py-2 text-sm text-[#272824]"
                    />
                  </label>
                </div>
                <Button type="submit" size="sm" variant="primary" disabled={actionBusy}>
                  Save Business Settings
                </Button>
              </form>
            </Card>

            <Card variant="default" className="space-y-3">
              <div>
                <h2 className="text-base font-bold text-[#272824]">Automation Mode</h2>
                <p className="mt-0.5 text-xs text-[#5F5E57]">
                  Choose how much Aparna handles automatically versus sending to your queue first.
                </p>
              </div>
              <div className="space-y-2.5">
                {AUTONOMY_OPTIONS.map((opt) => {
                  const selected = snapshot.business.autonomy_mode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleBusinessUpdate({ autonomy_mode: opt.value })}
                      className={`w-full cursor-pointer rounded-2xl border p-3.5 text-left transition ${
                        selected
                          ? 'border-[#272824] bg-[#272824] text-[#F8F6F1]'
                          : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#272824] hover:border-[#C47B53]'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-bold">{opt.label}</span>
                        {selected && <CheckCircle2 className="h-4 w-4 text-[#A5B59A]" />}
                      </div>
                      <p className="mt-1 text-xs opacity-80">{opt.desc}</p>
                    </button>
                  );
                })}
              </div>
            </Card>
          </div>

          {/* Services & Covered Areas */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card variant="default" className="space-y-3">
              <div>
                <h2 className="text-base font-bold text-[#272824]">Services Offered</h2>
                <p className="mt-0.5 text-xs text-[#5F5E57]">
                  Turn services on or off and adjust estimated appointment durations.
                </p>
              </div>
              <div className="space-y-2.5">
                {snapshot.services.map((svc) => (
                  <div
                    key={svc.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-3"
                  >
                    <div>
                      <p className="text-sm font-bold text-[#272824]">{svc.name}</p>
                      <p className="text-xs text-[#5F5E57]">~{svc.duration_minutes} minutes</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        aria-label={`${svc.name} duration`}
                        value={svc.duration_minutes}
                        disabled={actionBusy}
                        onChange={(e) =>
                          void handleServiceUpdate(svc.id, {
                            duration_minutes: Number(e.target.value),
                          })
                        }
                        className="rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] px-2 py-1 text-xs text-[#272824]"
                      >
                        {[30, 45, 60, 90, 120].map((m) => (
                          <option key={m} value={m}>
                            {m}m
                          </option>
                        ))}
                      </select>
                      <Button
                        size="sm"
                        variant={svc.active ? 'secondary' : 'ghost'}
                        disabled={actionBusy}
                        onClick={() => void handleServiceUpdate(svc.id, { active: !svc.active })}
                      >
                        {svc.active ? 'Active' : 'Paused'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            <Card variant="default" className="space-y-3">
              <div>
                <h2 className="text-base font-bold text-[#272824]">Covered Service Areas</h2>
                <p className="mt-0.5 text-xs text-[#5F5E57]">
                  Only active Mumbai localities can be booked online; others escalate to you.
                </p>
              </div>
              <div className="space-y-2">
                {snapshot.areas.map((area) => (
                  <div
                    key={area.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-3"
                  >
                    <div>
                      <p className="text-sm font-bold text-[#272824]">{area.locality_name}</p>
                      <p className="text-[11px] text-[#5F5E57]">
                        Aliases: {area.aliases.join(', ') || 'None'}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant={area.active ? 'secondary' : 'ghost'}
                      disabled={actionBusy}
                      onClick={() => void handleAreaToggle(area.id, !area.active)}
                    >
                      {area.active ? 'Covered' : 'Paused'}
                    </Button>
                  </div>
                ))}
              </div>

              <form onSubmit={handleAddArea} className="space-y-2 border-t border-[#EAE1D4] pt-3">
                <p className="text-xs font-semibold text-[#272824]">Add Service Locality</p>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <input
                    type="text"
                    placeholder="Locality (e.g. Bandra East)"
                    value={newAreaName}
                    onChange={(e) => setNewAreaName(e.target.value)}
                    className="flex-1 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] px-3 py-1.5 text-xs text-[#272824]"
                  />
                  <input
                    type="text"
                    placeholder="Aliases (bkc, kalanagar)"
                    value={newAreaAliases}
                    onChange={(e) => setNewAreaAliases(e.target.value)}
                    className="flex-1 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] px-3 py-1.5 text-xs text-[#272824]"
                  />
                  <Button
                    type="submit"
                    size="sm"
                    variant="terracotta"
                    disabled={actionBusy}
                    icon={<Plus className="h-3.5 w-3.5" />}
                  >
                    Add
                  </Button>
                </div>
              </form>
            </Card>
          </div>

          {/* Technicians, Shifts & Capabilities */}
          <Card variant="default" className="space-y-3">
            <div>
              <h2 className="text-base font-bold text-[#272824]">
                Technicians, Shift Hours &amp; Capabilities
              </h2>
              <p className="mt-0.5 text-xs text-[#5F5E57]">
                Toggle active duty, adjust daily shift timings, and assign which plumbing skills each technician handles.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              {snapshot.technicians.map((tech) => (
                <TechnicianConfigRow
                  key={`${tech.id}-${tech.start_time}-${tech.end_time}`}
                  tech={tech}
                  services={snapshot.services}
                  busy={actionBusy}
                  onSave={handleTechnicianUpdate}
                />
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  );

  return (
    <main className={`mx-auto px-4 py-6 sm:px-6 sm:py-8 ${splitDemo ? 'max-w-[1440px]' : 'max-w-6xl'}`}>
      {splitDemo ? (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-5">
            <Card variant="sand" className="sticky top-20 space-y-3 p-3 sm:p-4">
              <div className="flex items-center justify-between px-1">
                <span className="text-xs font-bold text-[#272824]">
                  Customer Voice Desk (/book)
                </span>
                <Link to="/book" className="text-xs font-semibold text-[#A55F39] hover:underline">
                  Open full tab
                </Link>
              </div>
              <iframe
                src="/book"
                title="Customer Voice Desk"
                allow="microphone"
                className="h-[740px] w-full rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1]"
              />
            </Card>
          </div>
          <div className="xl:col-span-7">{dashboardBody}</div>
        </div>
      ) : (
        dashboardBody
      )}

      {/* Job Detail Slide-Over Modal */}
      {selectedJobDetail && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Job Details"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedJobDetail(null);
          }}
          className="fixed inset-0 z-40 flex justify-end bg-[#272824]/40 backdrop-blur-xs"
        >
          <div className="h-full w-full max-w-xl overflow-y-auto border-l border-[#DDD4C6] bg-[#F8F6F1] p-5 shadow-2xl sm:p-6">
            <div className="flex items-start justify-between gap-3 border-b border-[#DDD4C6] pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
                  Job Dispatch Detail
                </p>
                <h2 className="mt-0.5 text-lg font-bold text-[#272824]">
                  {selectedJobDetail.job.service_name}
                </h2>
                <div className="mt-1.5 flex flex-wrap items-center gap-2">
                  <StatusBadge status={selectedJobDetail.job.status} />
                  {selectedJobDetail.job.public_token && (
                    <Link
                      to={`/booking/${selectedJobDetail.job.public_token}`}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#A55F39] hover:underline"
                    >
                      Customer Link
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  )}
                </div>
              </div>
              <button
                type="button"
                aria-label="Close job panel"
                onClick={() => setSelectedJobDetail(null)}
                className="cursor-pointer rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] p-2 text-[#272824] hover:border-[#C47B53]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 space-y-5">
              {/* Customer & Address Summary */}
              <Card variant="default" className="space-y-3 p-4 sm:p-5">
                <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                  <div>
                    <p className="text-[#5F5E57]">Customer</p>
                    <p className="font-bold text-[#272824]">
                      {selectedJobDetail.job.customer_name || 'Customer'}
                    </p>
                    {selectedJobDetail.job.customer_phone && (
                      <p className="mt-0.5 flex items-center gap-1 text-[#5F5E57]">
                        <Phone className="h-3 w-3 text-[#C47B53]" />
                        {selectedJobDetail.job.customer_phone}
                      </p>
                    )}
                  </div>
                  <div>
                    <p className="text-[#5F5E57]">Appointment (IST)</p>
                    <p className="font-bold text-[#272824]">
                      {fmtIstRange(
                        selectedJobDetail.job.scheduled_start,
                        selectedJobDetail.job.scheduled_end
                      )}
                    </p>
                  </div>
                  <div className="sm:col-span-2">
                    <p className="text-[#5F5E57]">
                      Address ({selectedJobDetail.job.locality || 'Mumbai'})
                    </p>
                    <p className="font-medium text-[#272824]">
                      {selectedJobDetail.job.service_address ||
                        selectedJobDetail.job.locality ||
                        'Address pending'}
                    </p>
                    {selectedJobDetail.job.issue_description && (
                      <p className="mt-1 text-[#5F5E57]">
                        Issue: {selectedJobDetail.job.issue_description}
                      </p>
                    )}
                  </div>
                </div>
              </Card>

              {/* Assign / Reassign Technician */}
              {selectedJobDetail.job.status !== 'completed' &&
                selectedJobDetail.job.status !== 'cancelled' && (
                  <Card variant="default" className="space-y-3 p-4 sm:p-5">
                    <p className="text-xs font-bold text-[#272824]">
                      Assign / Reassign Technician
                    </p>
                    <p className="text-xs text-[#5F5E57]">
                      Currently:{' '}
                      <span className="font-semibold text-[#272824]">
                        {selectedJobDetail.job.technician_name || 'Unassigned'}
                      </span>
                    </p>
                    {selectedJobDetail.eligible_technicians.length === 0 ? (
                      <p className="text-xs text-[#A55F39]">
                        No other eligible technicians are free during this window.
                      </p>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        <select
                          aria-label="Select technician"
                          value={selectedTechPick}
                          onChange={(e) => setSelectedTechPick(e.target.value)}
                          className="min-h-[40px] flex-1 rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 text-xs font-medium text-[#272824]"
                        >
                          {selectedJobDetail.eligible_technicians.map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name}
                            </option>
                          ))}
                        </select>
                        <Button
                          size="sm"
                          variant="primary"
                          disabled={actionBusy || !selectedTechPick}
                          onClick={() => void handleAssignTechnician(selectedJobDetail.job.id)}
                        >
                          Assign Technician
                        </Button>
                      </div>
                    )}
                  </Card>
                )}

              {/* Status Transitions & Approve/Reject */}
              {selectedJobDetail.allowed_transitions.length > 0 && (
                <Card variant="default" className="space-y-3 p-4 sm:p-5">
                  <p className="text-xs font-bold text-[#272824]">
                    {selectedJobDetail.job.status === 'pending_review'
                      ? 'Owner Approval & Status Actions'
                      : 'Update Job Status'}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {selectedJobDetail.allowed_transitions.map((nextStatus) => (
                      <Button
                        key={nextStatus}
                        size="sm"
                        variant={
                          nextStatus === 'cancelled'
                            ? 'danger'
                            : nextStatus === 'assigned' || nextStatus === 'completed'
                              ? 'terracotta'
                              : 'secondary'
                        }
                        disabled={actionBusy}
                        onClick={() =>
                          void handleJobStatus(selectedJobDetail.job.id, nextStatus)
                        }
                      >
                        {TRANSITION_LABELS[nextStatus] || nextStatus}
                      </Button>
                    ))}
                  </div>
                </Card>
              )}

              {/* Event History */}
              <Card variant="default" className="space-y-3 p-4 sm:p-5">
                <p className="text-xs font-bold text-[#272824]">Event History</p>
                {selectedJobDetail.events.length === 0 ? (
                  <p className="text-xs text-[#5F5E57]">No events recorded yet.</p>
                ) : (
                  <JobTimeline
                    events={selectedJobDetail.events.map((ev) => ({
                      id: ev.id,
                      title: EVENT_TITLES[ev.event_type] || ev.event_type,
                      actor: ev.actor_type,
                      timestamp: fmtIstDateTime(ev.created_at),
                      detail: ev.payload?.to ? `Status → ${String(ev.payload.to)}` : undefined,
                    }))}
                  />
                )}
              </Card>

              {/* Conversation Transcript */}
              {selectedJobDetail.messages.length > 0 && (
                <Card variant="default" className="space-y-3 p-4 sm:p-5">
                  <p className="text-xs font-bold text-[#272824]">Conversation Transcript</p>
                  <div className="space-y-2.5">
                    {selectedJobDetail.messages.map((m, idx) => (
                      <ConversationMessage
                        key={idx}
                        speaker={m.speaker === 'customer' ? 'customer' : 'assistant'}
                        text={m.transcript}
                      />
                    ))}
                  </div>
                </Card>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Conversation / Escalation Review Slide-Over Modal */}
      {selectedConvDetail && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Conversation Review"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedConvDetail(null);
          }}
          className="fixed inset-0 z-40 flex justify-end bg-[#272824]/40 backdrop-blur-xs"
        >
          <div className="h-full w-full max-w-xl overflow-y-auto border-l border-[#DDD4C6] bg-[#F8F6F1] p-5 shadow-2xl sm:p-6">
            <div className="flex items-start justify-between gap-3 border-b border-[#DDD4C6] pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
                  Enquiry &amp; Escalation Review
                </p>
                <h2 className="mt-0.5 text-lg font-bold text-[#272824]">
                  {selectedConvDetail.conversation.structured_state.customer_name ||
                    selectedConvDetail.conversation.structured_state.service_requested ||
                    'Customer Request'}
                </h2>
                <p className="text-xs text-[#5F5E57]">
                  Status: {selectedConvDetail.conversation.status} · Channel:{' '}
                  {selectedConvDetail.conversation.channel}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close conversation panel"
                onClick={() => setSelectedConvDetail(null)}
                className="cursor-pointer rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] p-2 text-[#272824] hover:border-[#C47B53]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 space-y-5">
              <Card variant="default" className="space-y-2 p-4 text-xs sm:p-5">
                <p className="font-bold text-[#272824]">Captured Request Details</p>
                <dl className="grid grid-cols-2 gap-2">
                  <div>
                    <dt className="text-[#5F5E57]">Service / Issue</dt>
                    <dd className="font-semibold text-[#272824]">
                      {selectedConvDetail.conversation.structured_state.service_requested ||
                        selectedConvDetail.conversation.structured_state.problem_description ||
                        '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#5F5E57]">Locality</dt>
                    <dd className="font-semibold text-[#272824]">
                      {selectedConvDetail.conversation.structured_state.locality || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#5F5E57]">Phone</dt>
                    <dd className="font-semibold text-[#272824]">
                      {selectedConvDetail.conversation.structured_state.customer_phone || '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#5F5E57]">Escalation Reason</dt>
                    <dd className="font-semibold text-[#A55F39]">
                      {selectedConvDetail.conversation.structured_state.escalation_reason || '—'}
                    </dd>
                  </div>
                </dl>
              </Card>

              <Card variant="default" className="space-y-3 p-4 sm:p-5">
                <p className="text-xs font-bold text-[#272824]">Transcript</p>
                {selectedConvDetail.messages.length === 0 ? (
                  <p className="text-xs text-[#5F5E57]">No transcript turns stored yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {selectedConvDetail.messages.map((m, idx) => (
                      <ConversationMessage
                        key={idx}
                        speaker={m.speaker === 'customer' ? 'customer' : 'assistant'}
                        text={m.transcript}
                      />
                    ))}
                  </div>
                )}
              </Card>

              {selectedConvDetail.conversation.status === 'escalated' && (
                <Card variant="default" className="space-y-3 p-4 sm:p-5">
                  <p className="text-xs font-bold text-[#272824]">Resolve Escalation</p>
                  <input
                    type="text"
                    value={resolveNotes}
                    onChange={(e) => setResolveNotes(e.target.value)}
                    placeholder="Optional callback notes (e.g. Called customer at 2pm)..."
                    className="w-full rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 py-2 text-xs text-[#272824]"
                  />
                  <Button
                    size="sm"
                    variant="terracotta"
                    disabled={actionBusy}
                    onClick={() =>
                      void handleResolveConversation(selectedConvDetail.conversation.id)
                    }
                  >
                    Mark Resolved
                  </Button>
                </Card>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
