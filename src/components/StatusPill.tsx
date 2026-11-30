import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Mic,
  MicOff,
  PhoneOff,
  Radio,
  Sparkles,
  Volume2,
} from 'lucide-react';

export type VoiceUiState =
  | 'idle'
  | 'connecting'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'muted'
  | 'reconnecting'
  | 'ended'
  | 'error';

interface StatusConfig {
  label: string;
  toneClass: string;
  Icon: React.ComponentType<{ className?: string }>;
  spin?: boolean;
}

const STATE_MAP: Record<VoiceUiState, StatusConfig> = {
  idle: {
    label: 'Ready to listen',
    toneClass: 'bg-[#EAE1D4] text-[#272824] border-[#DDD4C6]',
    Icon: Radio,
  },
  connecting: {
    label: 'Connecting voice session...',
    toneClass: 'bg-[#EAE1D4] text-[#272824] border-[#C47B53]',
    Icon: Loader2,
    spin: true,
  },
  listening: {
    label: 'Listening — speak naturally',
    toneClass: 'bg-[#A5B59A]/25 text-[#272824] border-[#A5B59A]',
    Icon: Mic,
  },
  thinking: {
    label: 'Understanding your request...',
    toneClass: 'bg-[#88769C]/15 text-[#272824] border-[#88769C]',
    Icon: Sparkles,
  },
  speaking: {
    label: 'Assistant speaking',
    toneClass: 'bg-[#C47B53]/15 text-[#272824] border-[#C47B53]',
    Icon: Volume2,
  },
  muted: {
    label: 'Microphone muted',
    toneClass: 'bg-[#EAE1D4] text-[#5F5E57] border-[#DDD4C6]',
    Icon: MicOff,
  },
  reconnecting: {
    label: 'Reconnecting audio...',
    toneClass: 'bg-[#C47B53]/20 text-[#272824] border-[#C47B53]',
    Icon: Loader2,
    spin: true,
  },
  ended: {
    label: 'Conversation ended',
    toneClass: 'bg-[#EAE1D4] text-[#5F5E57] border-[#DDD4C6]',
    Icon: PhoneOff,
  },
  error: {
    label: 'Voice connection issue',
    toneClass: 'bg-[#C47B53]/20 text-[#272824] border-[#C47B53]',
    Icon: AlertTriangle,
  },
};

export function VoiceStateBadge({ state }: { state: VoiceUiState }) {
  const cfg = STATE_MAP[state];
  const Icon = cfg.Icon;
  return (
    <span
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-medium ${cfg.toneClass}`}
    >
      <Icon className={`h-4 w-4 shrink-0 ${cfg.spin ? 'animate-spin' : ''}`} />
      <span>{cfg.label}</span>
    </span>
  );
}

export function ModeBadge({
  mode,
  voiceReady,
}: {
  mode: 'live' | 'demo';
  voiceReady: boolean;
}) {
  if (mode === 'live' && voiceReady) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#A5B59A] bg-[#A5B59A]/25 px-3 py-1 text-xs font-semibold text-[#272824]">
        <CheckCircle2 className="h-3.5 w-3.5 text-[#4E6143]" />
        Live Voice Mode
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[#C47B53] bg-[#C47B53]/15 px-3 py-1 text-xs font-semibold text-[#272824]">
      <AlertTriangle className="h-3.5 w-3.5 text-[#A55F39]" />
      Demo / Zero-Key Mode
    </span>
  );
}
