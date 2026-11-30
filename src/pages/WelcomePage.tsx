import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  LayoutDashboard,
  Lock,
  MapPin,
  Mic,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Wrench,
  XCircle,
} from 'lucide-react';
import { BRAND_CONFIG } from '../config/brand';
import {
  AppointmentSlot,
  Button,
  Card,
  ConversationMessage,
  Illustration,
  ModeBadge,
  StatusBadge,
  TechnicianCard,
  type BookingStatus,
} from '../components';
import type { SystemStatusResponse } from '../types/api';

type StageKey = 'intake' | 'slots' | 'dispatch' | 'escalation';
type AutonomyMode = 'conservative' | 'balanced' | 'autonomous';

interface StageTab {
  key: StageKey;
  step: string;
  label: string;
  caption: string;
}

const STAGES: StageTab[] = [
  {
    key: 'intake',
    step: '01',
    label: 'Voice Intake',
    caption: 'Understands Hindi & Hinglish code-mixed speech and extracts service + area.',
  },
  {
    key: 'slots',
    step: '02',
    label: 'Slot Check',
    caption: 'Queries real technician shifts in Asia/Kolkata — never invents availability.',
  },
  {
    key: 'dispatch',
    step: '03',
    label: 'Auto-Dispatch',
    caption: 'Locks the slot atomically after confirmation and assigns an eligible plumber.',
  },
  {
    key: 'escalation',
    step: '04',
    label: 'Smart Escalation',
    caption: 'Flags out-of-area, flooding, or safety issues to the owner attention queue.',
  },
];

interface AutonomyScenario {
  title: string;
  detail: string;
  outcomes: Record<AutonomyMode, { status: BookingStatus; note: string }>;
}

const AUTONOMY_MODES: Array<{
  key: AutonomyMode;
  label: string;
  summary: string;
}> = [
  {
    key: 'conservative',
    label: 'Conservative',
    summary: 'Every confirmed request waits in the owner queue before dispatch.',
  },
  {
    key: 'balanced',
    label: 'Balanced (Default)',
    summary: 'Auto-confirms & assigns eligible requests; escalates every exception.',
  },
  {
    key: 'autonomous',
    label: 'Autonomous',
    summary: 'Auto-books all in-rule requests; escalates hazards & unsupported scopes.',
  },
];

const AUTONOMY_SCENARIOS: AutonomyScenario[] = [
  {
    title: 'Pipe leakage in Andheri West (open 4–6 PM slot)',
    detail: 'Supported service · Covered area · Explicit customer confirmation',
    outcomes: {
      conservative: {
        status: 'pending_review',
        note: 'Slot held tentatively — awaits owner tap to confirm & assign.',
      },
      balanced: {
        status: 'assigned',
        note: 'Confirmed atomically and assigned to Vikram K. automatically.',
      },
      autonomous: {
        status: 'assigned',
        note: 'Confirmed atomically and assigned to Vikram K. automatically.',
      },
    },
  },
  {
    title: 'Tap installation in Powai (outside 5 Mumbai areas)',
    detail: 'Service supported · Locality outside configured coverage',
    outcomes: {
      conservative: {
        status: 'pending_review',
        note: 'Polite out-of-area message; queued for owner callback decision.',
      },
      balanced: {
        status: 'pending_review',
        note: 'No auto-booking allowed outside area — escalated to owner queue.',
      },
      autonomous: {
        status: 'pending_review',
        note: 'Rule guardrail blocks auto-booking — escalated to owner queue.',
      },
    },
  },
  {
    title: 'Heavy bathroom flooding or suspected gas smell',
    detail: 'Safety / emergency rule triggered',
    outcomes: {
      conservative: {
        status: 'pending_review',
        note: 'Advises immediate valve/emergency action; alerts owner urgently.',
      },
      balanced: {
        status: 'pending_review',
        note: 'Never promises arrival time — urgent escalation sent to owner.',
      },
      autonomous: {
        status: 'pending_review',
        note: 'Safety override halts automation — owner alerted immediately.',
      },
    },
  },
];

export function WelcomePage() {
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [activeStage, setActiveStage] = useState<StageKey>('intake');
  const [previewSlotId, setPreviewSlotId] = useState<string>('slot-today-4pm');
  const [autonomyMode, setAutonomyMode] = useState<AutonomyMode>('balanced');

  useEffect(() => {
    fetch('/api/status')
      .then((r) => (r.ok ? r.json() : null))
      .then((data: SystemStatusResponse | null) => {
        if (data) setStatus(data);
      })
      .catch(() => {});
  }, []);

  const currentStage = STAGES.find((s) => s.key === activeStage) ?? STAGES[0];
  const currentAutonomy =
    AUTONOMY_MODES.find((m) => m.key === autonomyMode) ?? AUTONOMY_MODES[1];

  return (
    <main className="mx-auto max-w-5xl space-y-12 px-4 py-8 sm:px-6 sm:py-12">
      {/* 1. Hero + Interactive 4-Stage Workflow Explorer */}
      <section className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-6">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="rounded-full border border-[#DDD4C6] bg-[#EAE1D4]/70 px-3 py-1 text-xs font-semibold text-[#272824]">
              {BRAND_CONFIG.demoBusiness.name} · {BRAND_CONFIG.demoBusiness.city}
            </span>
            {status && (
              <ModeBadge mode={status.mode} voiceReady={status.voice_pipeline_ready} />
            )}
          </div>

          <h1 className="text-3xl font-bold tracking-tight text-[#272824] sm:text-4xl">
            {BRAND_CONFIG.tagline}
          </h1>

          <p className="text-base leading-relaxed text-[#5F5E57]">
            {BRAND_CONFIG.name} is a voice-first AI operations companion for small
            Indian home-service businesses. Customers explain their plumbing issue in
            natural Hindi or Hinglish while deterministic rules verify area coverage,
            lock technician slots, and surface edge cases to the owner.
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Link to="/book">
              <Button
                variant="primary"
                size="lg"
                icon={<Mic className="h-4 w-4 text-[#C47B53]" />}
              >
                Try Live Voice Desk
              </Button>
            </Link>
            <Link to="/dashboard">
              <Button
                variant="secondary"
                size="lg"
                icon={<LayoutDashboard className="h-4 w-4" />}
              >
                Open Owner Desk
              </Button>
            </Link>
          </div>

          <ul className="grid grid-cols-1 gap-2.5 pt-2 text-xs font-medium text-[#272824] sm:grid-cols-3">
            <li className="flex items-center gap-2 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF]/80 px-3 py-2">
              <Sparkles className="h-4 w-4 shrink-0 text-[#C47B53]" />
              <span>Hindi &amp; Hinglish Voice</span>
            </li>
            <li className="flex items-center gap-2 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF]/80 px-3 py-2">
              <Lock className="h-4 w-4 shrink-0 text-[#4E6143]" />
              <span>Zero Double-Booking</span>
            </li>
            <li className="flex items-center gap-2 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF]/80 px-3 py-2">
              <ShieldCheck className="h-4 w-4 shrink-0 text-[#88769C]" />
              <span>Owner Guardrails</span>
            </li>
          </ul>
        </div>

        {/* Interactive Stage Explorer */}
        <Card variant="sand" className="space-y-4 lg:col-span-6">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
              Interactive Workflow Preview
            </span>
            <Link
              to="/book"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#272824] underline decoration-[#C47B53] underline-offset-4 hover:text-[#A55F39]"
            >
              Launch /book
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div
            role="tablist"
            aria-label="Kaarya.ai workflow stages"
            className="grid grid-cols-2 gap-2 sm:grid-cols-4"
          >
            {STAGES.map((stage) => {
              const isSelected = stage.key === activeStage;
              return (
                <button
                  key={stage.key}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => setActiveStage(stage.key)}
                  className={`cursor-pointer rounded-xl border px-2.5 py-2 text-left transition ${
                    isSelected
                      ? 'border-[#272824] bg-[#272824] text-[#F8F6F1]'
                      : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#272824] hover:border-[#C47B53]'
                  }`}
                >
                  <span className="block text-[10px] font-bold opacity-75">
                    {stage.step}
                  </span>
                  <span className="block text-xs font-semibold">{stage.label}</span>
                </button>
              );
            })}
          </div>

          {/* Stage Canvas */}
          <div role="tabpanel" className="space-y-3 rounded-2xl border border-[#DDD4C6] bg-[#FFFFFF] p-4">
            {activeStage === 'intake' && (
              <>
                <Illustration name="voiceBooking" framed />
                <ConversationMessage
                  speaker="customer"
                  text="Mere bathroom ka pipe leak ho raha hai Andheri West mein."
                />
                <div className="flex flex-wrap gap-1.5 pt-1 text-[11px] font-semibold">
                  <span className="rounded-lg bg-[#A5B59A]/25 px-2.5 py-1 text-[#272824]">
                    Service: Pipe leakage repair
                  </span>
                  <span className="rounded-lg bg-[#EAE1D4] px-2.5 py-1 text-[#272824]">
                    Area: Andheri West (Covered)
                  </span>
                </div>
              </>
            )}

            {activeStage === 'slots' && (
              <>
                <Illustration name="emptySchedule" framed />
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <AppointmentSlot
                    id="slot-today-4pm"
                    dateLabel="Today (IST)"
                    timeRange="4:00 PM – 6:00 PM"
                    technicianHint="2 plumbers free"
                    selected={previewSlotId === 'slot-today-4pm'}
                    onSelect={setPreviewSlotId}
                  />
                  <AppointmentSlot
                    id="slot-tomorrow-10am"
                    dateLabel="Tomorrow (IST)"
                    timeRange="10:00 AM – 12:00 PM"
                    technicianHint="4 plumbers free"
                    selected={previewSlotId === 'slot-tomorrow-10am'}
                    onSelect={setPreviewSlotId}
                  />
                </div>
              </>
            )}

            {activeStage === 'dispatch' && (
              <>
                <Illustration name="jobAssignment" framed />
                <TechnicianCard
                  name="Vikram Kamble"
                  phone="+91 98200 ••••4"
                  specialties={['Pipe leakage repair', 'Tap installation']}
                  availabilityLabel="Andheri West · 4:00 PM – 6:00 PM IST"
                  status="assigned"
                />
              </>
            )}

            {activeStage === 'escalation' && (
              <>
                <Illustration name="attentionRequired" framed />
                <div className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-[#C47B53] bg-[#C47B53]/10 p-3.5">
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                    <div>
                      <p className="text-sm font-bold text-[#272824]">
                        Out-of-Area or Emergency Escalation
                      </p>
                      <p className="mt-0.5 text-xs text-[#5F5E57]">
                        Requests outside the 5 Mumbai areas or severe leaks are never
                        auto-promised — they route straight to the owner queue.
                      </p>
                    </div>
                  </div>
                  <StatusBadge status="pending_review" />
                </div>
              </>
            )}

            <p className="text-xs text-[#5F5E57]">{currentStage.caption}</p>
          </div>
        </Card>
      </section>

      {/* 2. Interactive Autonomy Mode Simulator */}
      <section aria-labelledby="autonomy-heading" className="space-y-5">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
              Deterministic Business Rules
            </p>
            <h2
              id="autonomy-heading"
              className="mt-1 text-2xl font-bold tracking-tight text-[#272824]"
            >
              You decide how much runs automatically
            </h2>
          </div>

          <div
            role="group"
            aria-label="Select autonomy mode"
            className="inline-flex flex-wrap gap-1 rounded-2xl border border-[#DDD4C6] bg-[#EAE1D4]/60 p-1"
          >
            {AUTONOMY_MODES.map((mode) => {
              const active = mode.key === autonomyMode;
              return (
                <button
                  key={mode.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setAutonomyMode(mode.key)}
                  className={`cursor-pointer rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                    active
                      ? 'bg-[#272824] text-[#F8F6F1]'
                      : 'text-[#5F5E57] hover:text-[#272824]'
                  }`}
                >
                  {mode.label}
                </button>
              );
            })}
          </div>
        </div>

        <Card variant="default" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE1D4] pb-3">
            <p className="text-sm font-semibold text-[#272824]">
              Mode: <span className="text-[#A55F39]">{currentAutonomy.label}</span>
            </p>
            <p className="text-xs text-[#5F5E57]">{currentAutonomy.summary}</p>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {AUTONOMY_SCENARIOS.map((sc) => {
              const outcome = sc.outcomes[autonomyMode];
              return (
                <div
                  key={sc.title}
                  className="flex flex-col justify-between rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-4"
                >
                  <div>
                    <h3 className="text-sm font-bold text-[#272824]">{sc.title}</h3>
                    <p className="mt-1 text-xs text-[#5F5E57]">{sc.detail}</p>
                  </div>
                  <div className="mt-4 space-y-2 border-t border-[#DDD4C6] pt-3">
                    <StatusBadge status={outcome.status} />
                    <p className="text-xs leading-relaxed text-[#272824]">
                      {outcome.note}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </section>

      {/* 3. Before vs. With Kaarya.ai + Demo Business Scope */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card variant="sand" className="space-y-4 lg:col-span-6">
          <h2 className="text-lg font-bold text-[#272824]">
            Why small plumbing teams use {BRAND_CONFIG.name}
          </h2>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-4">
              <p className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#5F5E57]">
                <XCircle className="h-4 w-4 text-[#A55F39]" />
                Manual Coordination
              </p>
              <ul className="space-y-2 text-xs leading-relaxed text-[#5F5E57]">
                <li>Enquiries missed while on-site or riding between jobs.</li>
                <li>Addresses &amp; phone numbers scattered across WhatsApp notes.</li>
                <li>Accidental double-bookings for the same technician slot.</li>
              </ul>
            </div>

            <div className="rounded-2xl border border-[#A5B59A] bg-[#FFFFFF] p-4">
              <p className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#4E6143]">
                <CheckCircle2 className="h-4 w-4 text-[#4E6143]" />
                With {BRAND_CONFIG.name}
              </p>
              <ul className="space-y-2 text-xs leading-relaxed text-[#272824]">
                <li>24x7 Hindi/Hinglish voice desk that asks one question at a time.</li>
                <li>Server-validated service areas &amp; atomic slot locking.</li>
                <li>Full transcript, assigned plumber, and audit trail in one view.</li>
              </ul>
            </div>
          </div>
        </Card>

        <Card variant="default" className="flex flex-col justify-between space-y-4 lg:col-span-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
              Seeded Demo Business
            </p>
            <h2 className="mt-1 text-lg font-bold text-[#272824]">
              {BRAND_CONFIG.demoBusiness.name} ({BRAND_CONFIG.demoBusiness.city})
            </h2>

            <dl className="mt-4 space-y-3 text-xs">
              <div className="flex items-start gap-2">
                <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                <div>
                  <dt className="font-semibold text-[#272824]">Hours &amp; Team</dt>
                  <dd className="text-[#5F5E57]">
                    {BRAND_CONFIG.demoBusiness.operatingHours} · 5 fictional technicians
                  </dd>
                </div>
              </div>
              <div className="flex items-start gap-2">
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                <div>
                  <dt className="font-semibold text-[#272824]">Coverage Areas</dt>
                  <dd className="text-[#5F5E57]">
                    {BRAND_CONFIG.demoBusiness.coveredAreas.join(' · ')}
                  </dd>
                </div>
              </div>
              <div className="flex items-start gap-2">
                <Wrench className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                <div>
                  <dt className="font-semibold text-[#272824]">Supported Services</dt>
                  <dd className="text-[#5F5E57]">
                    {BRAND_CONFIG.demoBusiness.services.map((s) => s.name).join(' · ')}
                  </dd>
                </div>
              </div>
              <div className="flex items-start gap-2">
                <UserCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#4E6143]" />
                <div>
                  <dt className="font-semibold text-[#272824]">Voice Stack</dt>
                  <dd className="text-[#5F5E57]">
                    LiveKit WebRTC · Sarvam Saaras v4 &amp; Bulbul v4 (Aparna) · Gemini 2.5 Flash via OpenRouter
                  </dd>
                </div>
              </div>
            </dl>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#EAE1D4] pt-4">
            <span className="text-xs text-[#5F5E57]">
              {BRAND_CONFIG.demoBusiness.fictionalNotice}
            </span>
            <Link to="/book">
              <Button variant="terracotta" size="sm" icon={<Mic className="h-3.5 w-3.5" />}>
                Start Voice Booking
              </Button>
            </Link>
          </div>
        </Card>
      </section>
    </main>
  );
}
