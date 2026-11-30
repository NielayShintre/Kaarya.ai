export type ProviderHealth = 'configured' | 'partial' | 'degraded' | 'not_set';

export interface ProviderStatus {
  name: string;
  configured: boolean;
  status: ProviderHealth;
  message: string;
}

export interface BrandSummary {
  name: string;
  tagline: string;
  demo_business_name: string;
  timezone: string;
}

export interface SystemStatusResponse {
  mode: 'live' | 'demo';
  voice_pipeline_ready: boolean;
  missing_voice_keys: string[];
  brand: BrandSummary;
  providers: Record<string, ProviderStatus>;
}

export interface LiveKitTokenResponse {
  room_name: string;
  participant_identity: string;
  token: string;
  server_url: string;
  agent_name: string;
  agent_dispatched: boolean;
  expires_in_seconds: number;
}

export interface ApiErrorDetail {
  error: string;
  code: string;
  missing_keys: string[];
}

export interface BookingOutcomePayload {
  outcome: 'booked' | 'pending_review' | 'escalated' | 'unavailable' | string;
  job_id?: string;
  status?: string;
  public_token?: string;
  service_name?: string;
  locality?: string;
  scheduled_start?: string;
  reason?: string;
  customer_message_hint?: string;
  alternatives?: string[];
}

export interface ConversationDraftState {
  service_requested?: string | null;
  problem_description?: string | null;
  customer_name?: string | null;
  customer_phone?: string | null;
  locality?: string | null;
  service_address?: string | null;
  preferred_date?: string | null;
  preferred_time_window?: string | null;
  selected_slot?: string | null;
  urgency?: string;
  customer_confirmed?: boolean;
}

export interface TextTurnResponse {
  conversation_id: string;
  outcome: string;
  reply: string;
  state?: ConversationDraftState;
  available_slots?: string[];
  missing_fields?: string[];
  job_id?: string;
  public_token?: string;
  service_name?: string;
  locality?: string;
  scheduled_start?: string;
  status?: string;
  reason?: string;
  llm_used?: boolean;
}

export interface PublicBookingResponse {
  public_token: string;
  customer_first_name: string | null;
  service_name: string;
  locality: string | null;
  scheduled_start: string;
  scheduled_end: string;
  technician_first_name: string | null;
  status: 'pending_review' | 'confirmed' | 'assigned' | 'in_progress' | 'completed' | 'cancelled';
}

export type AutonomyMode = 'conservative' | 'balanced' | 'autonomous';

export interface OwnerBusinessInfo {
  id: string;
  name: string;
  timezone: string;
  operating_hours: { start: string; end: string };
  autonomy_mode: AutonomyMode;
}

export interface OwnerServiceItem {
  id: string;
  name: string;
  description?: string | null;
  duration_minutes: number;
  active: boolean;
}

export interface OwnerAreaItem {
  id: string;
  locality_name: string;
  aliases: string[];
  active: boolean;
}

export interface OwnerTechnicianItem {
  id: string;
  name: string;
  phone?: string | null;
  active: boolean;
  service_ids: string[];
  specialties: string[];
  start_time: string;
  end_time: string;
  jobs_today_count: number;
  busy_now: boolean;
  status: 'assigned' | 'in_progress' | 'cancelled';
  availability_label: string;
}

export interface OwnerJobItem {
  id: string;
  customer_id: string;
  service_id: string;
  conversation_id?: string | null;
  customer_name?: string | null;
  customer_phone?: string | null;
  service_name?: string | null;
  duration_minutes?: number | null;
  technician_name?: string | null;
  technician_phone?: string | null;
  assigned_technician_id?: string | null;
  issue_description?: string | null;
  service_address?: string | null;
  locality?: string | null;
  scheduled_start: string;
  scheduled_end: string;
  status: 'pending_review' | 'confirmed' | 'assigned' | 'in_progress' | 'completed' | 'cancelled';
  public_token?: string | null;
  booking_mode: string;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface OwnerConversationItem {
  id: string;
  channel: string;
  language: string;
  status: 'active' | 'completed' | 'escalated' | 'abandoned';
  structured_state: ConversationDraftState & {
    escalation_reason?: string;
    owner_resolved?: boolean;
    owner_notes?: string;
  };
  livekit_room_name?: string | null;
  ended_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface OwnerAttentionItem {
  id: string;
  kind: 'job' | 'conversation';
  job_id?: string | null;
  conversation_id?: string | null;
  title: string;
  reason: string;
  customer_summary: string;
  urgent: boolean;
  created_at: string;
}

export interface OwnerRecentEventItem {
  id: string;
  job_id: string;
  event_type: string;
  actor_type: string;
  payload: Record<string, unknown>;
  created_at: string;
  locality?: string | null;
  service_name?: string | null;
  customer_name?: string | null;
}

export interface OwnerMetricsSummary {
  eligible_conversion_pct: number | null;
  eligible_enquiries: number;
  conversation_confirmed_bookings: number;
  total_enquiries: number;
  confirmed_bookings: number;
  attention_required: number;
  avg_confirmation_seconds: number | null;
  automated_eligible_pct: number | null;
  assignment_conflicts: number;
  abandoned_conversations: number;
  incomplete_details_count: number;
}

export interface OwnerSnapshotResponse {
  business: OwnerBusinessInfo;
  today_ist: string;
  overview: {
    new_enquiries_today: number;
    confirmed_bookings_today: number;
    jobs_requiring_attention: number;
    active_jobs: number;
  };
  todays_jobs: OwnerJobItem[];
  jobs: OwnerJobItem[];
  conversations: OwnerConversationItem[];
  attention_items: OwnerAttentionItem[];
  technicians: OwnerTechnicianItem[];
  recent_events: OwnerRecentEventItem[];
  services: OwnerServiceItem[];
  areas: OwnerAreaItem[];
  metrics: OwnerMetricsSummary;
}

export interface OwnerJobDetailResponse {
  job: OwnerJobItem;
  events: Array<{
    id: string;
    job_id: string;
    event_type: string;
    actor_type: string;
    payload: Record<string, unknown>;
    created_at: string;
  }>;
  messages: Array<{
    speaker: 'customer' | 'agent' | 'system';
    transcript: string;
    source: string;
    created_at: string;
  }>;
  eligible_technicians: Array<{ id: string; name: string }>;
  allowed_transitions: Array<'confirmed' | 'assigned' | 'in_progress' | 'completed' | 'cancelled'>;
}

export interface OwnerConversationDetailResponse {
  conversation: OwnerConversationItem;
  messages: Array<{
    speaker: 'customer' | 'agent' | 'system';
    transcript: string;
    source: string;
    created_at: string;
  }>;
}
