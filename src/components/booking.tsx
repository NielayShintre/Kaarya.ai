import {
  AlertTriangle,
  Calendar,
  Check,
  Clock,
  MapPin,
  Phone,
  ShieldCheck,
  User,
  Wrench,
} from 'lucide-react';
import { BRAND_CONFIG } from '../config/brand';
import {
  Button,
  Card,
  Illustration,
  StatusBadge,
  type BookingStatus,
} from './ui';

export interface AppointmentSlotProps {
  id: string;
  dateLabel: string;
  timeRange: string;
  technicianHint?: string;
  selected?: boolean;
  disabled?: boolean;
  onSelect: (id: string) => void;
}

export function AppointmentSlot({
  id,
  dateLabel,
  timeRange,
  technicianHint,
  selected = false,
  disabled = false,
  onSelect,
}: AppointmentSlotProps) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onSelect(id)}
      aria-pressed={selected}
      className={`group kaarya-press flex w-full cursor-pointer items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#C47B53] disabled:cursor-not-allowed disabled:opacity-60 ${
        selected
          ? 'border-[#272824] bg-[#272824] text-[#F8F6F1] ring-2 ring-[#C47B53]/50'
          : 'border-[#DDD4C6] bg-[#F8F6F1] text-[#272824] hover:border-[#C47B53]'
      }`}
    >
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5 text-xs font-medium opacity-80">
            <Calendar className="h-3.5 w-3.5" />
            {dateLabel}
          </span>
          {selected && (
            <span className="rounded-full bg-[#A5B59A] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-[#272824]">
              Selected
            </span>
          )}
        </div>
        <span className="mt-0.5 block text-sm font-bold">{timeRange}</span>
        {technicianHint && (
          <span className="mt-0.5 block text-[11px] opacity-75">
            {technicianHint}
          </span>
        )}
      </div>
      <span
        aria-hidden="true"
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border transition ${
          selected
            ? 'border-[#A5B59A] bg-[#A5B59A] text-[#272824]'
            : 'border-[#C4B9A6] bg-[#FFFFFF]'
        }`}
      >
        {selected ? (
          <Check className="h-4 w-4 stroke-[2.5]" />
        ) : (
          <span className="h-2.5 w-2.5 rounded-full bg-[#C47B53]/60 opacity-0 transition group-hover:opacity-100" />
        )}
      </span>
    </button>
  );
}

export function TechnicianCard({
  name,
  phone,
  specialties,
  availabilityLabel,
  status = 'assigned',
}: {
  name: string;
  phone?: string;
  specialties: string[];
  availabilityLabel: string;
  status?: BookingStatus;
}) {
  return (
    <Card variant="subtle" className="p-4 sm:p-4">
      <div className="flex items-center gap-3.5">
        <div className="h-14 w-14 shrink-0 overflow-hidden rounded-2xl border border-[#DDD4C6] bg-[#EAE1D4]/70">
          <Illustration name="plumber" className="h-full w-full object-contain" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="truncate text-sm font-bold text-[#272824]">{name}</h4>
            <StatusBadge status={status} />
          </div>
          <p className="mt-0.5 text-xs text-[#5F5E57]">{availabilityLabel}</p>
          {phone && (
            <p className="mt-0.5 flex items-center gap-1 text-xs font-medium text-[#272824]">
              <Phone className="h-3 w-3 text-[#C47B53]" />
              {phone}
            </p>
          )}
        </div>
      </div>
      {specialties.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {specialties.map((item) => (
            <span
              key={item}
              className="rounded-lg border border-[#DDD4C6] bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#5F5E57]"
            >
              {item}
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

export interface BookingSummaryData {
  reference?: string;
  customerName: string;
  customerPhone?: string;
  serviceName: string;
  locality: string;
  address?: string;
  slotLabel: string;
  status: BookingStatus;
}

export function BookingSummary({
  summary,
  onConfirm,
  confirmLabel = 'Confirm Appointment',
  confirmDisabled = false,
}: {
  summary: BookingSummaryData;
  onConfirm?: () => void;
  confirmLabel?: string;
  confirmDisabled?: boolean;
}) {
  return (
    <Card variant="default" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE1D4] pb-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
            {summary.reference ? `Booking ${summary.reference}` : 'Booking Summary'}
          </p>
          <h3 className="text-base font-bold text-[#272824]">{summary.serviceName}</h3>
        </div>
        <StatusBadge status={summary.status} />
      </div>

      <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
        <div className="flex items-start gap-2">
          <User className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
          <div>
            <dt className="text-xs text-[#5F5E57]">Customer</dt>
            <dd className="font-semibold text-[#272824]">{summary.customerName}</dd>
            {summary.customerPhone && (
              <dd className="text-xs text-[#5F5E57]">{summary.customerPhone}</dd>
            )}
          </div>
        </div>

        <div className="flex items-start gap-2">
          <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
          <div>
            <dt className="text-xs text-[#5F5E57]">Appointment Window (IST)</dt>
            <dd className="font-semibold text-[#272824]">{summary.slotLabel}</dd>
          </div>
        </div>

        <div className="flex items-start gap-2 sm:col-span-2">
          <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
          <div>
            <dt className="text-xs text-[#5F5E57]">
              {summary.address ? summary.locality : 'Service Area'}
            </dt>
            <dd className="font-medium text-[#272824]">
              {summary.address || summary.locality}
            </dd>
          </div>
        </div>
      </dl>

      {onConfirm && (
        <Button
          variant="terracotta"
          size="md"
          disabled={confirmDisabled}
          onClick={onConfirm}
          className="w-full"
        >
          {confirmLabel}
        </Button>
      )}
    </Card>
  );
}

export interface JobEventItem {
  id: string;
  title: string;
  actor: string;
  timestamp: string;
  detail?: string;
}

export function JobTimeline({ events }: { events: JobEventItem[] }) {
  return (
    <ol className="space-y-3 border-l-2 border-[#DDD4C6] pl-4">
      {events.map((ev) => (
        <li key={ev.id} className="relative">
          <span
            aria-hidden="true"
            className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-[#272824] bg-[#A5B59A]"
          />
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm font-semibold text-[#272824]">{ev.title}</span>
            <span className="text-xs text-[#5F5E57]">{ev.timestamp}</span>
          </div>
          <p className="text-xs text-[#5F5E57]">
            By {ev.actor}
            {ev.detail ? ` — ${ev.detail}` : ''}
          </p>
        </li>
      ))}
    </ol>
  );
}

export interface AttentionItem {
  id: string;
  title: string;
  reason: string;
  customerSummary: string;
  urgent?: boolean;
}

export function AttentionQueue({
  items,
  onReview,
}: {
  items: AttentionItem[];
  onReview: (id: string) => void;
}) {
  if (items.length === 0) {
    return (
      <Card variant="subtle" className="text-center text-sm text-[#5F5E57]">
        All requests handled smoothly — nothing waiting for owner review.
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      {items.map((item) => (
        <Card
          key={item.id}
          variant="default"
          className={`p-4 sm:p-4 ${item.urgent ? 'border-[#C47B53]' : ''}`}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
              <div>
                <h4 className="text-sm font-bold text-[#272824]">{item.title}</h4>
                <p className="mt-0.5 text-xs font-medium text-[#A55F39]">{item.reason}</p>
                <p className="mt-1 text-xs text-[#5F5E57]">{item.customerSummary}</p>
              </div>
            </div>
            <Button size="sm" variant="secondary" onClick={() => onReview(item.id)}>
              Review
            </Button>
          </div>
        </Card>
      ))}
    </div>
  );
}

const CONFIRMATION_COPY = {
  pending_review: {
    illustration: 'attentionRequired' as const,
    heading: 'Request Saved for Owner Review',
    subtitle: 'Aapki request save ho gayi hai. Business owner slot verify karke jaldi confirm karenge.',
    accent: 'text-[#A55F39]',
  },
  cancelled: {
    illustration: 'emptySchedule' as const,
    heading: 'Booking Cancelled',
    subtitle: 'Yeh appointment cancel ho chuki hai.',
    accent: 'text-[#5F5E57]',
  },
  completed: {
    illustration: 'bookingConfirmed' as const,
    heading: 'Service Completed',
    subtitle: 'Yeh plumbing job poora ho chuka hai. Dhanyavaad!',
    accent: 'text-[#4E6143]',
  },
  default: {
    illustration: 'bookingConfirmed' as const,
    heading: 'Booking Confirmed',
    subtitle: 'Aapki booking confirm ho gayi hai. Hamare technician samay par aapse coordinate karenge.',
    accent: 'text-[#4E6143]',
  },
};

export function ConfirmationScreen({
  summary,
  technician,
  actions,
}: {
  summary: BookingSummaryData;
  technician?: { name: string; phone?: string; specialties: string[] };
  actions?: React.ReactNode;
}) {
  const copy =
    summary.status === 'pending_review'
      ? CONFIRMATION_COPY.pending_review
      : summary.status === 'cancelled'
        ? CONFIRMATION_COPY.cancelled
        : summary.status === 'completed'
          ? CONFIRMATION_COPY.completed
          : CONFIRMATION_COPY.default;

  return (
    <div className="mx-auto max-w-xl space-y-5">
      <Card variant="default" className="text-center">
        <div className="mx-auto mb-3 h-24 w-24">
          <Illustration name={copy.illustration} className="h-full w-full object-contain" />
        </div>
        <p className={`text-xs font-semibold uppercase tracking-wider ${copy.accent}`}>
          {BRAND_CONFIG.demoBusiness.name}
        </p>
        <h1 className="mt-1 text-2xl font-bold text-[#272824]">
          {copy.heading}
        </h1>
        <p className="mt-1.5 text-sm text-[#5F5E57]">
          {copy.subtitle}
        </p>
      </Card>

      <BookingSummary summary={summary} />

      {technician && (
        <TechnicianCard
          name={technician.name}
          phone={technician.phone}
          specialties={technician.specialties}
          availabilityLabel="Assigned for your slot"
          status="assigned"
        />
      )}

      {actions && <div className="flex flex-wrap justify-center gap-3">{actions}</div>}

      <p className="flex items-center justify-center gap-1.5 text-xs text-[#5F5E57]">
        <ShieldCheck className="h-4 w-4 text-[#4E6143]" />
        <Wrench className="h-3.5 w-3.5 text-[#A55F39]" />
        {BRAND_CONFIG.name} · {BRAND_CONFIG.tagline}
      </p>
    </div>
  );
}
