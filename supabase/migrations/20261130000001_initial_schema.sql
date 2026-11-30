-- Kaarya.ai Phase 3: schema (12 PRD tables), indexes, anti-double-booking constraint.
create extension if not exists pgcrypto;
create extension if not exists btree_gist;

create table public.businesses (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  timezone text not null default 'Asia/Kolkata',
  operating_hours jsonb not null default '{"start":"09:00","end":"19:00"}',
  autonomy_mode text not null default 'balanced' check (autonomy_mode in ('conservative','balanced','autonomous')),
  created_at timestamptz not null default now()
);

create table public.business_users (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'owner' check (role in ('owner','staff')),
  created_at timestamptz not null default now(),
  unique (business_id, user_id)
);
create index business_users_user_idx on public.business_users(user_id);

create table public.services (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  name text not null,
  description text,
  duration_minutes int not null check (duration_minutes between 15 and 480),
  active boolean not null default true,
  created_at timestamptz not null default now()
);
create index services_business_idx on public.services(business_id);

create table public.service_areas (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  locality_name text not null,
  aliases text[] not null default '{}',
  active boolean not null default true
);
create index service_areas_business_idx on public.service_areas(business_id);

create table public.technicians (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  name text not null,
  phone text,
  active boolean not null default true,
  created_at timestamptz not null default now()
);
create index technicians_business_idx on public.technicians(business_id);

create table public.technician_services (
  id uuid primary key default gen_random_uuid(),
  technician_id uuid not null references public.technicians(id) on delete cascade,
  service_id uuid not null references public.services(id) on delete cascade,
  unique (technician_id, service_id)
);
create index technician_services_service_idx on public.technician_services(service_id);

create table public.technician_availability (
  id uuid primary key default gen_random_uuid(),
  technician_id uuid not null references public.technicians(id) on delete cascade,
  day_of_week int not null check (day_of_week between 0 and 6),
  start_time time not null,
  end_time time not null,
  active boolean not null default true,
  check (end_time > start_time)
);
create index technician_availability_tech_idx on public.technician_availability(technician_id);

create table public.customers (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  name text not null,
  phone text not null,
  created_at timestamptz not null default now(),
  unique (business_id, phone)
);

create table public.conversations (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  customer_id uuid references public.customers(id) on delete set null,
  channel text not null default 'web_voice' check (channel in ('web_voice','web_text')),
  language text not null default 'hinglish',
  status text not null default 'active' check (status in ('active','completed','escalated','abandoned')),
  structured_state jsonb not null default '{}',
  livekit_room_name text,
  ended_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index conversations_business_idx on public.conversations(business_id, created_at desc);
create index conversations_customer_idx on public.conversations(customer_id);

create table public.conversation_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  speaker text not null check (speaker in ('customer','agent','system')),
  transcript text not null,
  source text not null default 'voice_transcript' check (source in ('voice_transcript','text_fallback')),
  created_at timestamptz not null default now()
);
create index conversation_messages_conv_idx on public.conversation_messages(conversation_id, created_at);

create table public.jobs (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  customer_id uuid not null references public.customers(id) on delete restrict,
  service_id uuid not null references public.services(id) on delete restrict,
  conversation_id uuid references public.conversations(id) on delete set null,
  issue_description text,
  service_address text,
  locality text,
  scheduled_start timestamptz not null,
  scheduled_end timestamptz not null,
  status text not null default 'pending_review'
    check (status in ('pending_review','confirmed','assigned','in_progress','completed','cancelled')),
  assigned_technician_id uuid references public.technicians(id) on delete set null,
  public_token text unique,
  booking_mode text not null default 'balanced',
  source text not null default 'web_voice' check (source in ('web_voice','web_text')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (scheduled_end > scheduled_start),
  -- Database-level guarantee: one technician can never hold overlapping active jobs.
  constraint jobs_no_overlapping_technician_slots exclude using gist (
    assigned_technician_id with =,
    tstzrange(scheduled_start, scheduled_end, '[)') with &&
  ) where (assigned_technician_id is not null and status in ('confirmed','assigned','in_progress'))
);
create index jobs_business_start_idx on public.jobs(business_id, scheduled_start);
create index jobs_customer_idx on public.jobs(customer_id);
create index jobs_service_idx on public.jobs(service_id);
create index jobs_tech_idx on public.jobs(assigned_technician_id);

create table public.job_events (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.jobs(id) on delete cascade,
  event_type text not null,
  actor_type text not null check (actor_type in ('agent','owner','system','customer')),
  actor_id text,
  payload jsonb not null default '{}',
  created_at timestamptz not null default now()
);
create index job_events_job_idx on public.job_events(job_id, created_at);

-- Append-only audit log.
create function public.job_events_block_mutation() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'job_events is append-only';
end $$;
create trigger job_events_append_only before update or delete on public.job_events
  for each row execute function public.job_events_block_mutation();
