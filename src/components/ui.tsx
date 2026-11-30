import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  UserCheck,
  Wrench,
  XCircle,
} from 'lucide-react';
import { ILLUSTRATIONS, type IllustrationKey } from '../config/brand';

export type ButtonVariant = 'primary' | 'terracotta' | 'secondary' | 'ghost' | 'danger';
export type ButtonSize = 'sm' | 'md' | 'lg';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: React.ReactNode;
}

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-[#272824] text-[#F8F6F1] hover:bg-[#3B3C36] border border-[#272824]',
  terracotta:
    'bg-[#C47B53] text-[#F8F6F1] hover:bg-[#A55F39] border border-[#A55F39]',
  secondary:
    'bg-[#FFFFFF] text-[#272824] hover:bg-[#EAE1D4]/70 border border-[#272824]/20',
  ghost:
    'bg-transparent text-[#272824] hover:bg-[#EAE1D4]/60 border border-transparent',
  danger:
    'bg-[#9A3B26] text-[#F8F6F1] hover:bg-[#7D2E1D] border border-[#7D2E1D]',
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: 'min-h-[38px] px-3.5 py-1.5 text-xs rounded-xl',
  md: 'min-h-[48px] px-5 py-2.5 text-sm rounded-2xl',
  lg: 'min-h-[56px] px-6 py-3.5 text-base rounded-2xl',
};

export function Button({
  variant = 'primary',
  size = 'md',
  icon,
  children,
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`kaarya-press inline-flex cursor-pointer items-center justify-center gap-2.5 font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#C47B53] disabled:cursor-not-allowed disabled:opacity-55 ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...props}
    >
      {icon && <span className="shrink-0">{icon}</span>}
      <span>{children}</span>
    </button>
  );
}

export type CardVariant = 'default' | 'sand' | 'subtle';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: CardVariant;
}

const CARD_VARIANTS: Record<CardVariant, string> = {
  default: 'bg-[#FFFFFF] border-[#272824]/15 kaarya-card-ink',
  sand: 'bg-[#EAE1D4]/55 border-[#DDD4C6]',
  subtle: 'bg-[#F8F6F1] border-[#DDD4C6]',
};

export function Card({
  variant = 'default',
  className = '',
  children,
  ...props
}: CardProps) {
  return (
    <div
      className={`rounded-3xl border p-5 sm:p-6 ${CARD_VARIANTS[variant]} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}

export type BookingStatus =
  | 'pending_review'
  | 'confirmed'
  | 'assigned'
  | 'in_progress'
  | 'completed'
  | 'cancelled';

interface StatusMeta {
  label: string;
  toneClass: string;
  Icon: React.ComponentType<{ className?: string }>;
}

const BOOKING_STATUS_META: Record<BookingStatus, StatusMeta> = {
  pending_review: {
    label: 'Needs review',
    toneClass: 'border-[#C47B53] bg-[#C47B53]/15 text-[#272824]',
    Icon: AlertTriangle,
  },
  confirmed: {
    label: 'Confirmed',
    toneClass: 'border-[#A5B59A] bg-[#A5B59A]/25 text-[#272824]',
    Icon: CheckCircle2,
  },
  assigned: {
    label: 'Technician assigned',
    toneClass: 'border-[#88769C] bg-[#88769C]/15 text-[#272824]',
    Icon: UserCheck,
  },
  in_progress: {
    label: 'In progress',
    toneClass: 'border-[#C47B53] bg-[#EAE1D4] text-[#272824]',
    Icon: Wrench,
  },
  completed: {
    label: 'Completed',
    toneClass: 'border-[#4E6143] bg-[#A5B59A]/35 text-[#272824]',
    Icon: Clock,
  },
  cancelled: {
    label: 'Cancelled',
    toneClass: 'border-[#DDD4C6] bg-[#EAE1D4]/60 text-[#5F5E57]',
    Icon: XCircle,
  },
};

export function StatusBadge({
  status,
  className = '',
}: {
  status: BookingStatus;
  className?: string;
}) {
  const meta = BOOKING_STATUS_META[status];
  const Icon = meta.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${meta.toneClass} ${className}`}
    >
      <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      <span>{meta.label}</span>
    </span>
  );
}

export function Illustration({
  name,
  alt,
  framed = false,
  className = '',
}: {
  name: IllustrationKey;
  alt?: string;
  framed?: boolean;
  className?: string;
}) {
  const asset = ILLUSTRATIONS[name];
  const img = (
    <img
      src={asset.src}
      alt={alt ?? asset.defaultAlt}
      className={framed ? 'h-48 w-full object-contain' : className}
    />
  );

  if (!framed) return img;
  return (
    <div
      className={`relative overflow-hidden rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] px-4 py-3 ${className}`}
    >
      {img}
    </div>
  );
}

export function EmptyState({
  illustration = 'emptySchedule',
  title,
  description,
  action,
}: {
  illustration?: IllustrationKey;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <Card variant="sand" className="flex flex-col items-center text-center">
      <Illustration name={illustration} framed className="mb-5 w-full max-w-xs" />
      <h3 className="text-lg font-bold text-[#272824]">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm leading-relaxed text-[#5F5E57]">
        {description}
      </p>
      {action && <div className="mt-5">{action}</div>}
    </Card>
  );
}
