import { BarVisualizer, type TrackReference } from '@livekit/components-react';
import type { AgentState } from '@livekit/components-react';
import { Mic, MicOff, PhoneOff, Volume2 } from 'lucide-react';
import { BRAND_CONFIG } from '../config/brand';
import { VoiceStateBadge, type VoiceUiState } from './StatusPill';
import { Button } from './ui';

const BAR_HEIGHTS = [14, 24, 34, 20, 30, 18, 12];

export function VoiceWaveform({
  state,
  trackRef,
  agentState,
}: {
  state: VoiceUiState;
  trackRef?: TrackReference;
  agentState?: AgentState;
}) {
  if (trackRef && agentState) {
    return (
      <div className="flex h-14 w-full items-center justify-center rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-4 sm:w-52">
        <BarVisualizer
          state={agentState}
          trackRef={trackRef}
          barCount={7}
          className="h-10 w-full"
        />
      </div>
    );
  }

  const active = state === 'listening' || state === 'speaking' || state === 'thinking';
  return (
    <div
      aria-label={`Audio waveform (${state})`}
      className="flex h-14 w-full items-center justify-center gap-1.5 rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-4 sm:w-52"
    >
      {BAR_HEIGHTS.map((h, i) => (
        <span
          key={i}
          style={{
            height: `${active ? h : 10}px`,
            animationDelay: `${i * 0.1}s`,
          }}
          className={`w-1.5 rounded-full transition-all ${
            state === 'speaking'
              ? 'kaarya-live-bar bg-[#C47B53]'
              : state === 'listening'
                ? 'kaarya-live-bar bg-[#4E6143]'
                : state === 'thinking'
                  ? 'kaarya-live-bar bg-[#88769C]'
                  : 'bg-[#DDD4C6]'
          }`}
        />
      ))}
    </div>
  );
}

export function VoiceRecorder({
  isActive,
  isConnecting,
  isMuted,
  isTogglingMic,
  state,
  trackRef,
  agentState,
  onStart,
  onToggleMute,
  onEnd,
}: {
  isActive: boolean;
  isConnecting: boolean;
  isMuted: boolean;
  isTogglingMic?: boolean;
  state: VoiceUiState;
  trackRef?: TrackReference;
  agentState?: AgentState;
  onStart: () => void;
  onToggleMute: () => void;
  onEnd: () => void;
}) {
  if (!isActive) {
    return (
      <button
        type="button"
        onClick={onStart}
        disabled={isConnecting}
        className="kaarya-press group inline-flex min-h-[58px] w-full cursor-pointer items-center justify-between gap-4 rounded-2xl border border-[#272824] bg-[#272824] px-4 py-3 text-left text-[#F8F6F1] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#C47B53] disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto sm:min-w-[290px]"
      >
        <span className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#C47B53] text-[#F8F6F1] transition group-hover:scale-105">
            <Mic className="h-4 w-4" />
          </span>
          <span>
            <span className="block text-base font-semibold leading-tight">
              {isConnecting ? 'Connecting voice desk...' : `Talk to ${BRAND_CONFIG.name}`}
            </span>
            <span className="block text-[11px] text-[#EAE1D4]/85">
              Tap once · speak Hindi or Hinglish
            </span>
          </span>
        </span>
        {/* Awakening voice bars micro-interaction */}
        <span aria-hidden="true" className="flex items-center gap-1 pr-1">
          <span className="kaarya-wave-bar kaarya-wave-bar-1 h-4 w-1 rounded-full bg-[#EAE1D4]/75" />
          <span className="kaarya-wave-bar kaarya-wave-bar-2 h-6 w-1 rounded-full bg-[#C47B53]" />
          <span className="kaarya-wave-bar kaarya-wave-bar-3 h-4 w-1 rounded-full bg-[#A5B59A]" />
        </span>
      </button>
    );
  }

  return (
    <div className="rounded-2xl border border-[#DDD4C6] bg-[#EAE1D4]/45 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <VoiceStateBadge state={state} />
        {!trackRef && (
          <span className="inline-flex items-center gap-1.5 text-xs text-[#5F5E57]">
            <Volume2 className="h-3.5 w-3.5 text-[#C47B53]" />
            Audio stream ready
          </span>
        )}
      </div>

      <div className="flex flex-col items-center gap-3 sm:flex-row sm:justify-between">
        <VoiceWaveform state={state} trackRef={trackRef} agentState={agentState} />

        <div className="flex w-full items-center gap-2.5 sm:w-auto">
          <Button
            variant={isMuted ? 'terracotta' : 'secondary'}
            size="md"
            disabled={isTogglingMic}
            onClick={onToggleMute}
            icon={isMuted ? <Mic className="h-4 w-4" /> : <MicOff className="h-4 w-4" />}
            className="flex-1 sm:flex-none"
          >
            {isMuted ? 'Unmute' : 'Mute'}
          </Button>
          <Button
            variant="primary"
            size="md"
            onClick={onEnd}
            icon={<PhoneOff className="h-4 w-4" />}
            className="flex-1 sm:flex-none"
          >
            End Call
          </Button>
        </div>
      </div>
    </div>
  );
}

export function ConversationMessage({
  speaker,
  text,
  source = 'voice_transcript',
  timestamp,
}: {
  speaker: 'customer' | 'assistant';
  text: string;
  source?: 'voice_transcript' | 'text_fallback';
  timestamp?: string;
}) {
  const isCustomer = speaker === 'customer';
  return (
    <div className={`flex flex-col ${isCustomer ? 'items-end' : 'items-start'}`}>
      <div className="mb-1 flex items-center gap-2 text-[11px] font-medium text-[#5F5E57]">
        <span>{isCustomer ? 'You' : `Aparna · ${BRAND_CONFIG.demoBusiness.name}`}</span>
        {source === 'text_fallback' && (
          <span className="rounded bg-[#EAE1D4] px-1.5 py-0.5 text-[10px]">Typed</span>
        )}
        {timestamp && <span>{timestamp}</span>}
      </div>
      <div
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
          isCustomer
            ? 'bg-[#272824] text-[#F8F6F1]'
            : 'border border-[#DDD4C6] bg-[#FFFFFF] text-[#272824]'
        }`}
      >
        {text}
      </div>
    </div>
  );
}
