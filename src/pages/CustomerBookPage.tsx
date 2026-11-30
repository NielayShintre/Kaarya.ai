import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  LiveKitRoom,
  RoomAudioRenderer,
  useConnectionState,
  useLocalParticipant,
  useRoomContext,
  useTranscriptions,
  useVoiceAssistant,
} from '@livekit/components-react';
import { ConnectionState, RoomEvent } from 'livekit-client';
import {
  AlertCircle,
  ArrowRight,
  Clock,
  Info,
  Keyboard,
  MapPin,
  MessageSquare,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Wrench,
} from 'lucide-react';
import { BRAND_CONFIG } from '../config/brand';
import {
  AppointmentSlot,
  BookingSummary,
  Button,
  Card,
  ConversationMessage,
  Illustration,
  ModeBadge,
  StatusBadge,
  VoiceRecorder,
  VoiceStateBadge,
  type VoiceUiState,
} from '../components';
import type {
  ApiErrorDetail,
  BookingOutcomePayload,
  ConversationDraftState,
  LiveKitTokenResponse,
  SystemStatusResponse,
  TextTurnResponse,
} from '../types/api';

function notifyOwnerDesk() {
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const bc = new BroadcastChannel('kaarya-updates');
      bc.postMessage({ ts: Date.now() });
      bc.close();
    }
  } catch {
    // Ignore environments without BroadcastChannel
  }
}

function formatIstSlot(iso: string): string {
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

function toSlotCard(iso: string, serviceName?: string | null): { dateLabel: string; timeRange: string } {
  try {
    const start = new Date(iso);
    const svc = BRAND_CONFIG.demoBusiness.services.find((s) => s.name === serviceName);
    const end = new Date(start.getTime() + (svc?.durationMinutes ?? 60) * 60_000);
    const dateLabel = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: 'numeric',
      month: 'short',
      weekday: 'short',
    }).format(start);
    const t = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: 'numeric',
      minute: '2-digit',
    });
    return { dateLabel, timeRange: `${t.format(start)} – ${t.format(end)} IST` };
  } catch {
    return { dateLabel: 'IST Slot', timeRange: iso };
  }
}

function getActiveStep(draft: ConversationDraftState | null, hasOutcome: boolean): number {
  if (hasOutcome) return 4;
  if (!draft) return 0;
  if (!draft.service_requested || !draft.locality) return 0;
  if (!draft.service_address || !draft.customer_name || !draft.customer_phone) return 1;
  if (!draft.selected_slot) return 2;
  return 3;
}

const FIELD_DEMO_CHIPS: Record<string, string[]> = {
  locality: ['Andheri West', 'Bandra West', 'Juhu'],
  service_address: ['Flat 402, Sea Breeze, Lokhandwala'],
  customer_name: ['Rohan Mehta'],
  customer_phone: ['98200 12345'],
};

const ESCALATION_COPY: Record<
  string,
  { badge: string; title: string; detail: string; urgent?: boolean }
> = {
  out_of_area: {
    badge: 'Owner notified',
    title: 'Outside Current Service Area',
    detail:
      'We currently cover Andheri West, Andheri East, Bandra West, Juhu, and Goregaon West. Your enquiry has been shared with the business owner.',
  },
  unsupported_service: {
    badge: 'Owner notified',
    title: 'Service Not Available Online',
    detail:
      'We handle residential plumbing repairs and installations. Your enquiry has been shared with the business owner.',
  },
  gas_hazard: {
    badge: 'Emergency safety alert',
    title: 'Safety Alert — Immediate Action Needed',
    detail:
      'Turn off the main gas valve, open windows, and call 1906 (LPG Emergency) or 112 right away. The business owner has been alerted.',
    urgent: true,
  },
  urgent: {
    badge: 'Priority review',
    title: 'Priority Request Sent to Owner',
    detail:
      'Marked urgent so the business owner can review and confirm the earliest possible visit.',
    urgent: true,
  },
  no_availability: {
    badge: 'Owner notified',
    title: 'No Standard Slots Open Online',
    detail:
      'Standard slots are full for that window. The business owner has your details and will follow up.',
  },
  default: {
    badge: 'Owner notified',
    title: 'Forwarded to Business Owner',
    detail:
      'Your message has been logged for Shree Plumbing Services. The owner will get back to you shortly.',
  },
};

function isTerminalOutcome(
  outcome?: string | null
): outcome is 'booked' | 'pending_review' | 'escalated' {
  return outcome === 'booked' || outcome === 'pending_review' || outcome === 'escalated';
}

function OutcomeCard({ outcome, onReset }: { outcome: BookingOutcomePayload; onReset?: () => void }) {
  if (!isTerminalOutcome(outcome.outcome)) return null;
  const isEscalated = outcome.outcome === 'escalated';
  const badgeStatus = outcome.outcome === 'booked' ? 'assigned' : 'pending_review';
  const esc = isEscalated ? (ESCALATION_COPY[outcome.reason || ''] ?? ESCALATION_COPY.default) : null;
  const cardStyle = esc
    ? esc.urgent
      ? 'border-[#C47B53] bg-[#C47B53]/12'
      : 'border-[#DDD4C6] bg-[#F8F6F1]'
    : 'border-[#A5B59A] bg-[#A5B59A]/15';

  return (
    <div className={`rounded-2xl border p-3.5 text-xs text-[#272824] ${cardStyle}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold">
          {outcome.outcome === 'booked' && 'Booking confirmed'}
          {outcome.outcome === 'pending_review' && 'Sent for owner approval'}
          {esc?.title}
        </span>
        {esc ? (
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
              esc.urgent
                ? 'border-[#C47B53] bg-[#FFFFFF] text-[#A55F39]'
                : 'border-[#DDD4C6] bg-[#FFFFFF] text-[#5F5E57]'
            }`}
          >
            {esc.badge}
          </span>
        ) : (
          <StatusBadge status={badgeStatus} />
        )}
      </div>
      {esc && <p className="mt-1.5 leading-relaxed text-[#5F5E57]">{esc.detail}</p>}
      {outcome.public_token && (
        <p className="mt-1.5 text-[#5F5E57]">
          Ref: <code>{outcome.public_token}</code>
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {outcome.public_token && (
          <Link to={`/booking/${outcome.public_token}`}>
            <Button size="sm" variant="primary" icon={<ArrowRight className="h-3.5 w-3.5" />}>
              View Confirmation Page
            </Button>
          </Link>
        )}
        {onReset && (
          <Button size="sm" variant="ghost" icon={<RotateCcw className="h-3.5 w-3.5" />} onClick={onReset}>
            New Request
          </Button>
        )}
      </div>
    </div>
  );
}

interface ActiveSession {
  token: string;
  serverUrl: string;
  roomName: string;
  participantIdentity: string;
}

interface RoomNotice {
  type: string;
  message: string;
}

const CALL_STEPS = [
  '1. Problem & Area',
  '2. Name & Phone',
  '3. Day & Time',
  '4. Confirm',
];

function LiveSessionView({
  onEndSession,
  onRoomError,
  onDraftChange,
  onOutcomeChange,
}: {
  onEndSession: () => void;
  onRoomError: (msg: string) => void;
  onDraftChange: (draft: ConversationDraftState | null) => void;
  onOutcomeChange: (hasOutcome: boolean) => void;
}) {
  const room = useRoomContext();
  const connectionState = useConnectionState();
  const { state: agentState, audioTrack } = useVoiceAssistant();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const transcriptions = useTranscriptions();

  const [isTogglingMic, setIsTogglingMic] = useState(false);
  const [roomNotice, setRoomNotice] = useState<string | null>(null);
  const [liveSlots, setLiveSlots] = useState<string[]>([]);
  const [liveDraft, setLiveDraft] = useState<ConversationDraftState | null>(null);
  const [liveOutcome, setLiveOutcome] = useState<BookingOutcomePayload | null>(null);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [slotLocked, setSlotLocked] = useState(false);
  const transcriptBoxRef = useRef<HTMLDivElement | null>(null);
  const slotTimerRef = useRef<number | null>(null);
  const sawBusyAfterLockRef = useRef(false);

  useEffect(() => {
    return () => {
      if (slotTimerRef.current !== null) window.clearTimeout(slotTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!slotLocked) {
      sawBusyAfterLockRef.current = false;
      return;
    }
    if (agentState === 'thinking' || agentState === 'speaking') {
      sawBusyAfterLockRef.current = true;
    } else if (agentState === 'listening' && sawBusyAfterLockRef.current) {
      if (slotTimerRef.current !== null) window.clearTimeout(slotTimerRef.current);
      setSlotLocked(false);
    }
  }, [agentState, slotLocked]);

  useEffect(() => {
    const handleData = (
      payload: Uint8Array,
      _participant: unknown,
      _kind: unknown,
      topic?: string
    ) => {
      try {
        const text = new TextDecoder().decode(payload);
        if (topic === 'kaarya.status') {
          const parsed = JSON.parse(text) as RoomNotice;
          if (parsed.type !== 'provider_notice' && parsed.message) {
            setRoomNotice(parsed.message);
          }
        } else if (topic === 'kaarya.booking') {
          const pkt = JSON.parse(text) as {
            type?: string;
            slots?: string[];
            state?: ConversationDraftState;
          } & BookingOutcomePayload;
          if (pkt.type === 'draft_updated' && pkt.state) {
            setLiveDraft(pkt.state);
            onDraftChange(pkt.state);
            if (pkt.state.selected_slot) {
              setSelectedSlotId(pkt.state.selected_slot);
            }
            notifyOwnerDesk();
          } else if (pkt.type === 'slots_available' && Array.isArray(pkt.slots)) {
            const nextSlots = pkt.slots.slice(0, 6);
            setLiveSlots(nextSlots);
            setSlotLocked(false);
            setSelectedSlotId((prev) => (prev && nextSlots.includes(prev) ? prev : null));
          } else if (pkt.type === 'booking_outcome' && isTerminalOutcome(pkt.outcome)) {
            setLiveOutcome(pkt);
            onOutcomeChange(true);
            setLiveSlots([]);
            setSlotLocked(false);
            notifyOwnerDesk();
          }
        }
      } catch {
        // Ignore malformed packets
      }
    };
    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [onDraftChange, onOutcomeChange, room]);

  const sendClientPacket = async (pkt: Record<string, unknown>) => {
    try {
      const encoded = new TextEncoder().encode(JSON.stringify(pkt));
      await localParticipant.publishData(encoded, { reliable: true, topic: 'kaarya.client' });
    } catch {
      // Voice path stays primary if client packet fails
    }
  };

  const effectiveSelectedSlot = selectedSlotId ?? liveDraft?.selected_slot ?? null;

  const handleSelectLiveSlot = (id: string) => {
    if (slotLocked || effectiveSelectedSlot === id) return;
    setSelectedSlotId(id);
    setSlotLocked(true);
    sawBusyAfterLockRef.current = false;
    if (slotTimerRef.current !== null) window.clearTimeout(slotTimerRef.current);
    slotTimerRef.current = window.setTimeout(() => setSlotLocked(false), 3500);
    setLiveDraft((prev) => (prev ? { ...prev, selected_slot: id } : { selected_slot: id }));
    void sendClientPacket({ type: 'select_slot', slot: id });
  };

  const lastTranscriptText = transcriptions[transcriptions.length - 1]?.text;

  useEffect(() => {
    const el = transcriptBoxRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [transcriptions.length, lastTranscriptText]);

  const uiState: VoiceUiState = useMemo(() => {
    if (connectionState === ConnectionState.Connecting) return 'connecting';
    if (connectionState === ConnectionState.Reconnecting) return 'reconnecting';
    if (connectionState === ConnectionState.Disconnected) return 'ended';
    if (!isMicrophoneEnabled) return 'muted';
    if (agentState === 'speaking') return 'speaking';
    if (agentState === 'thinking') return 'thinking';
    if (agentState === 'listening') return 'listening';
    return 'connecting';
  }, [agentState, connectionState, isMicrophoneEnabled]);

  const toggleMute = async () => {
    setIsTogglingMic(true);
    try {
      await localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled);
    } catch (err) {
      onRoomError(
        err instanceof Error ? err.message : 'Unable to toggle microphone.'
      );
    } finally {
      setIsTogglingMic(false);
    }
  };

  const handleHangup = async () => {
    await room.disconnect();
    onEndSession();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#5F5E57]">
        <span>Live WebRTC Session</span>
        <span>
          Call ref:{' '}
          <code className="rounded bg-[#EAE1D4] px-1.5 py-0.5 text-[#272824]">
            {room.name.replace('kaarya-booking-', '')}
          </code>
        </span>
      </div>

      {roomNotice && (
        <div className="flex items-start gap-2.5 rounded-xl border border-[#C47B53] bg-[#C47B53]/10 p-3 text-sm text-[#272824]">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
          <span>{roomNotice}</span>
        </div>
      )}

      <VoiceRecorder
        isActive={true}
        isConnecting={false}
        isMuted={!isMicrophoneEnabled}
        isTogglingMic={isTogglingMic}
        state={uiState}
        trackRef={audioTrack}
        agentState={agentState}
        onStart={() => {}}
        onToggleMute={toggleMute}
        onEnd={handleHangup}
      />

      <div className="rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1]/75 p-4">
        <div className="mb-3 flex items-center justify-between border-b border-[#DDD4C6] pb-2">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-[#5F5E57]">
            <MessageSquare className="h-3.5 w-3.5 text-[#C47B53]" />
            Live Transcript
          </h3>
          <span className="text-[11px] font-medium text-[#5F5E57]">
            Hindi &amp; Hinglish
          </span>
        </div>

        <div ref={transcriptBoxRef} className="max-h-72 space-y-3 overflow-y-auto pr-1">
          {transcriptions.length === 0 ? (
            <p className="py-6 text-center text-sm text-[#5F5E57]">
              Boliye — e.g. &ldquo;{BRAND_CONFIG.demoBusiness.samplePrompts[0]}&rdquo;
            </p>
          ) : (
            transcriptions.map((item, idx) => (
              <ConversationMessage
                key={`${item.streamInfo.id}-${idx}`}
                speaker={
                  item.participantInfo.identity.startsWith('customer-')
                    ? 'customer'
                    : 'assistant'
                }
                text={item.text}
              />
            ))
          )}
        </div>
      </div>

      {!liveOutcome && liveSlots.length > 0 && (
        <div className="space-y-2 rounded-2xl border border-[#DDD4C6] bg-[#FFFFFF] p-3.5">
          <p className="text-xs font-semibold text-[#272824]">Available Slots (tap or speak)</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {liveSlots.map((slot) => {
              const { dateLabel, timeRange } = toSlotCard(slot, liveDraft?.service_requested);
              return (
                <AppointmentSlot
                  key={slot}
                  id={slot}
                  dateLabel={dateLabel}
                  timeRange={timeRange}
                  selected={effectiveSelectedSlot === slot}
                  disabled={slotLocked}
                  onSelect={handleSelectLiveSlot}
                />
              );
            })}
          </div>
        </div>
      )}

      {!liveOutcome &&
        liveDraft?.service_requested &&
        liveDraft.locality &&
        liveDraft.service_address &&
        liveDraft.customer_name &&
        liveDraft.customer_phone &&
        effectiveSelectedSlot && (
          <BookingSummary
            summary={{
              customerName: liveDraft.customer_name,
              customerPhone: liveDraft.customer_phone,
              serviceName: liveDraft.service_requested,
              locality: liveDraft.locality,
              address: liveDraft.service_address,
              slotLabel: formatIstSlot(effectiveSelectedSlot),
              status: 'confirmed',
            }}
          />
        )}

      {liveOutcome && <OutcomeCard outcome={liveOutcome} />}

      <RoomAudioRenderer />
    </div>
  );
}

export function CustomerBookPage() {
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [session, setSession] = useState<ActiveSession | null>(null);
  const [isConnecting, setIsConnecting] = useState(false);
  const [endedNotice, setEndedNotice] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const [showTextFallback, setShowTextFallback] = useState(false);
  const [draftMessage, setDraftMessage] = useState('');
  const [textConversationId, setTextConversationId] = useState<string | null>(null);
  const [textMessages, setTextMessages] = useState<Array<{ speaker: 'customer' | 'assistant'; text: string }>>([]);
  const [availableSlots, setAvailableSlots] = useState<string[]>([]);
  const [lastTurn, setLastTurn] = useState<TextTurnResponse | null>(null);
  const [bookingOutcome, setBookingOutcome] = useState<TextTurnResponse | null>(null);
  const [voiceDraft, setVoiceDraft] = useState<ConversationDraftState | null>(null);
  const [voiceFinalized, setVoiceFinalized] = useState(false);
  const [isSendingText, setIsSendingText] = useState(false);
  const [optimisticTextSlot, setOptimisticTextSlot] = useState<string | null>(null);
  const [textError, setTextError] = useState<string | null>(null);
  const textSendLockRef = useRef(false);
  const textMessagesBoxRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = textMessagesBoxRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [textMessages.length]);

  useEffect(() => {
    let active = true;
    fetch('/api/status')
      .then(async (res) => {
        if (!res.ok) throw new Error(`Status check returned HTTP ${res.status}`);
        return (await res.json()) as SystemStatusResponse;
      })
      .then((data) => {
        if (active) {
          setStatus(data);
          setStatusError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setStatusError(
            err instanceof Error ? err.message : 'Unable to reach Kaarya.ai backend.'
          );
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const startVoiceSession = async () => {
    setVoiceError(null);
    setEndedNotice(false);
    setIsConnecting(true);

    // Request microphone permission only on user tap
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Browser microphone access is unavailable in this environment.');
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
    } catch (err) {
      setIsConnecting(false);
      setShowTextFallback(true);
      setVoiceError(
        err instanceof Error
          ? `Microphone access needed: ${err.message}. You can type below instead.`
          : 'Microphone permission denied. You can type below instead.'
      );
      return;
    }

    try {
      const res = await fetch('/api/livekit/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          participant_name: 'Customer',
          channel: 'web_voice',
          language_hint: 'codemix',
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as ApiErrorDetail | null;
        throw new Error(
          errBody?.error || `Failed to create LiveKit session (HTTP ${res.status}).`
        );
      }
      const tok = (await res.json()) as LiveKitTokenResponse;
      setSession({
        token: tok.token,
        serverUrl: tok.server_url,
        roomName: tok.room_name,
        participantIdentity: tok.participant_identity,
      });
    } catch (err) {
      setShowTextFallback(true);
      setVoiceError(
        err instanceof Error ? err.message : 'Failed to connect to LiveKit voice session.'
      );
    } finally {
      setIsConnecting(false);
    }
  };

  const handleSamplePromptClick = (prompt: string) => {
    setShowTextFallback(true);
    setDraftMessage(prompt);
  };

  const effectiveTextSlot = optimisticTextSlot ?? lastTurn?.state?.selected_slot ?? null;

  const sendTextTurn = async (messageText: string, selectedSlot?: string) => {
    const trimmed = messageText.trim();
    if (!trimmed || isSendingText || textSendLockRef.current) return;
    if (selectedSlot && effectiveTextSlot === selectedSlot) return;
    textSendLockRef.current = true;
    setIsSendingText(true);
    setTextError(null);
    if (selectedSlot) {
      setOptimisticTextSlot(selectedSlot);
    } else {
      setDraftMessage('');
    }
    setTextMessages((prev) => [...prev, { speaker: 'customer', text: trimmed }]);

    try {
      const res = await fetch('/api/conversation/text-turn', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: textConversationId,
          message: trimmed,
          ...(selectedSlot ? { selected_slot: selectedSlot } : {}),
        }),
      });
      if (!res.ok) throw new Error(`Text fallback returned HTTP ${res.status}`);
      const data = (await res.json()) as TextTurnResponse;
      setTextConversationId(data.conversation_id);
      setLastTurn(data);
      setTextMessages((prev) => [...prev, { speaker: 'assistant', text: data.reply }]);
      const nextSlots = data.available_slots ?? [];
      setAvailableSlots(nextSlots);
      if (data.state?.selected_slot) {
        setOptimisticTextSlot(data.state.selected_slot);
      } else if (nextSlots.length > 0 && optimisticTextSlot && !nextSlots.includes(optimisticTextSlot)) {
        setOptimisticTextSlot(null);
      }
      if (data.outcome === 'booked' || data.outcome === 'pending_review' || data.outcome === 'escalated') {
        setBookingOutcome(data);
        setAvailableSlots([]);
      }
      notifyOwnerDesk();
    } catch (err) {
      if (selectedSlot) setOptimisticTextSlot(lastTurn?.state?.selected_slot ?? null);
      setTextError(err instanceof Error ? err.message : 'Unable to send message.');
    } finally {
      textSendLockRef.current = false;
      setIsSendingText(false);
    }
  };

  const resetTextSession = () => {
    textSendLockRef.current = false;
    setTextConversationId(null);
    setTextMessages([]);
    setAvailableSlots([]);
    setLastTurn(null);
    setBookingOutcome(null);
    setOptimisticTextSlot(null);
    setTextError(null);
  };

  const handleTextSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void sendTextTurn(draftMessage);
  };

  const activeDraft = session ? voiceDraft : (lastTurn?.state ?? null);
  const activeStep = getActiveStep(activeDraft, session ? voiceFinalized : Boolean(bookingOutcome));
  const nextMissing = lastTurn?.missing_fields?.[0];
  const quickChips = !lastTurn
    ? ['Kitchen mein gas cylinder ki smell hai']
    : (FIELD_DEMO_CHIPS[nextMissing || ''] ?? []);

  return (
    <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-9">
      <div className="grid grid-cols-1 items-stretch gap-6 lg:grid-cols-12 lg:gap-8">
        {/* Left Column: Cohesive Open Peeps Scene + Service Coverage */}
        <Card
          variant="sand"
          className="order-2 flex flex-col justify-between lg:order-1 lg:col-span-5"
        >
          <div>
            <Illustration name="voiceBooking" framed className="mb-5" />

            <h1 className="text-xl font-bold tracking-tight text-[#272824] sm:text-2xl">
              Plumber chahiye? Seedha bol kar book karein.
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[#5F5E57]">
              Speak naturally in Hindi or Hinglish — no forms to fill. Tell us your
              plumbing issue and Mumbai locality.
            </p>
          </div>

          <dl className="mt-5 space-y-4 border-t border-[#DDD4C6] pt-4 text-xs">
            <div className="flex items-start gap-2.5">
              <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
              <div>
                <dt className="font-semibold text-[#272824]">Service Hours</dt>
                <dd className="mt-0.5 text-[#5F5E57]">
                  {BRAND_CONFIG.demoBusiness.operatingHours}
                </dd>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
              <div>
                <dt className="font-semibold text-[#272824]">Mumbai Areas Covered</dt>
                <dd className="mt-1.5 flex flex-wrap gap-1.5">
                  {BRAND_CONFIG.demoBusiness.coveredAreas.map((area) => (
                    <span
                      key={area}
                      className="rounded-lg border border-[#DDD4C6] bg-[#F8F6F1] px-2.5 py-0.5 font-medium text-[#272824] transition hover:border-[#C47B53]"
                    >
                      {area}
                    </span>
                  ))}
                </dd>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <Wrench className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
              <div>
                <dt className="font-semibold text-[#272824]">Plumbing Services</dt>
                <dd className="mt-1.5 flex flex-wrap gap-1.5">
                  {BRAND_CONFIG.demoBusiness.services.map((svc) => (
                    <span
                      key={svc.name}
                      title={`Estimated duration: ${svc.durationMinutes} min`}
                      className="rounded-lg border border-transparent bg-[#FFFFFF]/85 px-2.5 py-0.5 text-[#5F5E57] transition hover:border-[#DDD4C6] hover:text-[#272824]"
                    >
                      {svc.name} · ~{svc.durationMinutes}m
                    </span>
                  ))}
                </dd>
              </div>
            </div>
          </dl>
        </Card>

        {/* Right Column: Voice Reception Desk */}
        <Card
          variant="default"
          className="order-1 flex flex-col justify-between lg:order-2 lg:col-span-7"
        >
          <div>
            {/* Receptionist Header */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#EAE1D4] pb-4">
              <div className="flex items-center gap-3">
                <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-2xl border border-[#DDD4C6] bg-[#EAE1D4]/70">
                  <Illustration
                    name="receptionist"
                    className="h-full w-full object-contain"
                  />
                  <span
                    aria-hidden="true"
                    className="absolute right-1 bottom-1 h-2.5 w-2.5 rounded-full border-2 border-[#FFFFFF] bg-[#4E6143]"
                  />
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#A55F39]">
                    {BRAND_CONFIG.demoBusiness.name}
                  </p>
                  <h2 className="text-lg font-bold text-[#272824]">
                    Aparna · Voice Reception Desk
                  </h2>
                </div>
              </div>

              {status && (
                <ModeBadge
                  mode={status.mode}
                  voiceReady={status.voice_pipeline_ready}
                />
              )}
            </div>

            {/* 4-Step Call Flow Strip */}
            <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {CALL_STEPS.map((step, i) => {
                const done = i < activeStep;
                const current = i === activeStep;
                return (
                  <div
                    key={step}
                    className={`rounded-xl border px-2.5 py-2 text-center text-[11px] font-semibold ${
                      done
                        ? 'border-[#A5B59A] bg-[#A5B59A]/20 text-[#272824]'
                        : current
                          ? 'border-[#C47B53]/60 bg-[#C47B53]/12 text-[#272824]'
                          : 'border-[#EAE1D4] bg-[#F8F6F1] text-[#5F5E57]'
                    }`}
                  >
                    {step}
                  </div>
                );
              })}
            </div>

            {/* Honest Provider / Key Diagnostics */}
            {statusError && (
              <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-[#C47B53] bg-[#C47B53]/15 p-3 text-sm text-[#272824]">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                <span>Backend unreachable: {statusError}</span>
              </div>
            )}

            {status && !status.voice_pipeline_ready && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#C47B53] bg-[#C47B53]/15 p-3 text-sm text-[#272824]">
                <div className="flex items-start gap-2.5">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                  <div>
                    <p className="font-semibold">Live Voice Pipeline Keys Not Set</p>
                    <p className="mt-0.5 text-xs text-[#5F5E57]">
                      Missing: {status.missing_voice_keys.join(', ')}. Running in Zero-Key
                      Demo Mode.
                    </p>
                  </div>
                </div>
                {!showTextFallback && (
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={<Keyboard className="h-3.5 w-3.5" />}
                    onClick={() => setShowTextFallback(true)}
                  >
                    Open Interactive Text Demo
                  </Button>
                )}
              </div>
            )}

            {voiceError && (
              <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-[#C47B53] bg-[#C47B53]/15 p-3 text-sm text-[#272824]">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#A55F39]" />
                <span>{voiceError}</span>
              </div>
            )}

            <div className="mt-5">
              {!session ? (
                <div className="space-y-5">
                  {endedNotice && (
                    <div className="flex justify-start">
                      <VoiceStateBadge state="ended" />
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-3">
                    <VoiceRecorder
                      isActive={false}
                      isConnecting={isConnecting}
                      isMuted={false}
                      state="idle"
                      onStart={startVoiceSession}
                      onToggleMute={() => {}}
                      onEnd={() => {}}
                    />

                    <Button
                      variant="ghost"
                      size="md"
                      icon={<Keyboard className="h-4 w-4" />}
                      onClick={() => setShowTextFallback((v) => !v)}
                    >
                      {showTextFallback ? 'Hide text input' : 'Type instead'}
                    </Button>
                  </div>

                  {/* Hinglish Conversation Starters */}
                  <div className="border-t border-[#EAE1D4] pt-4">
                    <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-[#5F5E57]">
                      <Sparkles className="h-3.5 w-3.5 text-[#C47B53]" />
                      Try saying something like:
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {BRAND_CONFIG.demoBusiness.samplePrompts.map((prompt) => (
                        <button
                          key={prompt}
                          type="button"
                          onClick={() => handleSamplePromptClick(prompt)}
                          className="cursor-pointer rounded-xl border border-[#DDD4C6] bg-[#F8F6F1] px-3 py-1.5 text-left text-xs text-[#272824] transition hover:border-[#C47B53] hover:bg-[#EAE1D4]/50"
                        >
                          &ldquo;{prompt}&rdquo;
                        </button>
                      ))}
                    </div>
                  </div>

                  {showTextFallback && (
                    <form
                      onSubmit={handleTextSubmit}
                      className="space-y-3 rounded-2xl border border-[#DDD4C6] bg-[#F8F6F1] p-3.5"
                    >
                      <label
                        htmlFor="text-fallback-input"
                        className="block text-xs font-semibold text-[#272824]"
                      >
                        Text Fallback (Hindi / Hinglish)
                      </label>

                      {textMessages.length > 0 && (
                        <div
                          ref={textMessagesBoxRef}
                          className="max-h-60 space-y-2 overflow-y-auto rounded-xl border border-[#EAE1D4] bg-[#FFFFFF]/85 p-3"
                        >
                          {textMessages.map((m, idx) => (
                            <ConversationMessage key={idx} speaker={m.speaker} text={m.text} />
                          ))}
                        </div>
                      )}

                      {!bookingOutcome && availableSlots.length > 0 && (
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          {availableSlots.map((slot) => {
                            const { dateLabel, timeRange } = toSlotCard(slot, lastTurn?.state?.service_requested);
                            return (
                              <AppointmentSlot
                                key={slot}
                                id={slot}
                                dateLabel={dateLabel}
                                timeRange={timeRange}
                                selected={effectiveTextSlot === slot}
                                disabled={isSendingText}
                                onSelect={(id) => void sendTextTurn(formatIstSlot(id), id)}
                              />
                            );
                          })}
                        </div>
                      )}

                      {lastTurn?.outcome === 'awaiting_confirmation' &&
                        lastTurn.state?.selected_slot &&
                        !bookingOutcome && (
                          <BookingSummary
                            summary={{
                              customerName: lastTurn.state.customer_name || 'Customer',
                              customerPhone: lastTurn.state.customer_phone || undefined,
                              serviceName: lastTurn.state.service_requested || 'Plumbing Service',
                              locality: lastTurn.state.locality || BRAND_CONFIG.demoBusiness.city,
                              address: lastTurn.state.service_address || undefined,
                              slotLabel: formatIstSlot(lastTurn.state.selected_slot),
                              status: 'confirmed',
                            }}
                            onConfirm={() => void sendTextTurn('Haan, confirm kar do')}
                            confirmDisabled={isSendingText}
                            confirmLabel={isSendingText ? 'Confirming…' : 'Confirm Appointment'}
                          />
                        )}

                      {bookingOutcome && (
                        <OutcomeCard outcome={bookingOutcome} onReset={resetTextSession} />
                      )}

                      {quickChips.length > 0 && !bookingOutcome && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-medium text-[#5F5E57]">Quick fill:</span>
                          {quickChips.map((chip) => (
                            <button
                              key={chip}
                              type="button"
                              disabled={isSendingText}
                              onClick={() => void sendTextTurn(chip)}
                              className="cursor-pointer rounded-lg border border-[#DDD4C6] bg-[#FFFFFF] px-2.5 py-1 text-[11px] font-medium text-[#272824] transition hover:border-[#C47B53]"
                            >
                              {chip}
                            </button>
                          ))}
                        </div>
                      )}

                      <div className="flex gap-2">
                        <input
                          id="text-fallback-input"
                          type="text"
                          value={draftMessage}
                          onChange={(e) => setDraftMessage(e.target.value)}
                          placeholder="Apni plumbing problem aur Mumbai area likhiye..."
                          className="min-h-[44px] flex-1 rounded-xl border border-[#DDD4C6] bg-[#FFFFFF] px-3 text-sm text-[#272824] placeholder:text-[#5F5E57]/70 focus-visible:outline-2 focus-visible:outline-[#C47B53]"
                        />
                        <Button
                          type="submit"
                          variant="terracotta"
                          size="md"
                          disabled={isSendingText}
                          icon={<Send className="h-4 w-4" />}
                        >
                          {isSendingText ? 'Sending…' : 'Send'}
                        </Button>
                      </div>
                      {textError && <p className="text-xs text-[#A55F39]">{textError}</p>}
                    </form>
                  )}
                </div>
              ) : (
                <LiveKitRoom
                  token={session.token}
                  serverUrl={session.serverUrl}
                  connect={true}
                  audio={true}
                  video={false}
                  onDisconnected={() => {
                    setSession(null);
                    setEndedNotice(true);
                  }}
                  onError={(err) => {
                    setVoiceError(err.message || 'LiveKit WebRTC connection error.');
                  }}
                >
                  <LiveSessionView
                    onEndSession={() => {
                      setSession(null);
                      setVoiceDraft(null);
                      setVoiceFinalized(false);
                      setEndedNotice(true);
                    }}
                    onRoomError={(msg) => setVoiceError(msg)}
                    onDraftChange={setVoiceDraft}
                    onOutcomeChange={setVoiceFinalized}
                  />
                </LiveKitRoom>
              )}
            </div>
          </div>

          <p className="mt-5 flex items-center gap-1.5 border-t border-[#EAE1D4] pt-3.5 text-xs text-[#5F5E57]">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[#4E6143]" />
            Microphone turns on only after you tap Talk. Raw audio is not stored permanently.
          </p>
        </Card>
      </div>

      <footer className="mt-8 text-center text-xs text-[#5F5E57]">
        {BRAND_CONFIG.demoBusiness.fictionalNotice}
      </footer>
    </main>
  );
}
