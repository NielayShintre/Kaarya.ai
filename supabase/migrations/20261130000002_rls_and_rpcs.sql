-- Kaarya.ai Phase 3: RLS, atomic booking RPC, scoped public lookup, realtime.

alter table public.businesses enable row level security;
alter table public.business_users enable row level security;
alter table public.services enable row level security;
alter table public.service_areas enable row level security;
alter table public.technicians enable row level security;
alter table public.technician_services enable row level security;
alter table public.technician_availability enable row level security;
alter table public.customers enable row level security;
alter table public.conversations enable row level security;
alter table public.conversation_messages enable row level security;
alter table public.jobs enable row level security;
alter table public.job_events enable row level security;

-- Membership helper (wrapped auth.uid() so the planner caches it).
create function public.is_business_member(b_id uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.business_users bu
    where bu.business_id = b_id and bu.user_id = (select auth.uid())
  );
$$;
revoke execute on function public.is_business_member(uuid) from public, anon;
grant execute on function public.is_business_member(uuid) to authenticated;

-- Direct-business-id tables: members read & write their own business only.
do $$
declare t text;
begin
  foreach t in array array['services','service_areas','technicians','customers','conversations','jobs'] loop
    execute format('create policy %I on public.%I for select to authenticated using ((select public.is_business_member(business_id)))', t||'_sel', t);
    execute format('create policy %I on public.%I for insert to authenticated with check ((select public.is_business_member(business_id)))', t||'_ins', t);
    execute format('create policy %I on public.%I for update to authenticated using ((select public.is_business_member(business_id))) with check ((select public.is_business_member(business_id)))', t||'_upd', t);
  end loop;
end $$;

create policy businesses_sel on public.businesses for select to authenticated
  using ((select public.is_business_member(id)));
create policy businesses_upd on public.businesses for update to authenticated
  using ((select public.is_business_member(id))) with check ((select public.is_business_member(id)));

create policy business_users_sel on public.business_users for select to authenticated
  using (user_id = (select auth.uid()));

-- Child tables reach business through their parent.
create policy technician_services_sel on public.technician_services for select to authenticated
  using (exists (select 1 from public.technicians t where t.id = technician_id and (select public.is_business_member(t.business_id))));
create policy technician_availability_sel on public.technician_availability for select to authenticated
  using (exists (select 1 from public.technicians t where t.id = technician_id and (select public.is_business_member(t.business_id))));
create policy technician_availability_upd on public.technician_availability for update to authenticated
  using (exists (select 1 from public.technicians t where t.id = technician_id and (select public.is_business_member(t.business_id))))
  with check (exists (select 1 from public.technicians t where t.id = technician_id and (select public.is_business_member(t.business_id))));
create policy conversation_messages_sel on public.conversation_messages for select to authenticated
  using (exists (select 1 from public.conversations c where c.id = conversation_id and (select public.is_business_member(c.business_id))));
create policy job_events_sel on public.job_events for select to authenticated
  using (exists (select 1 from public.jobs j where j.id = job_id and (select public.is_business_member(j.business_id))));
-- No anon policies anywhere: anonymous visitors only reach data via the RPCs below.
-- Agent writes go through the backend with the service-role key (bypasses RLS).

-- Atomic confirm + assign. Locks eligible technicians, re-checks overlap, writes event.
create function public.confirm_and_assign_booking(
  p_business_id uuid, p_customer_id uuid, p_service_id uuid, p_conversation_id uuid,
  p_issue text, p_address text, p_locality text,
  p_start timestamptz, p_source text default 'web_voice'
) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_mode text; v_dur int; v_end timestamptz; v_tech uuid; v_job uuid;
  v_token text; v_status text;
begin
  select autonomy_mode into v_mode from public.businesses where id = p_business_id;
  select duration_minutes into v_dur from public.services
    where id = p_service_id and business_id = p_business_id and active;
  if v_mode is null or v_dur is null then
    return jsonb_build_object('ok', false, 'reason', 'invalid_business_or_service');
  end if;
  v_end := p_start + make_interval(mins => v_dur);

  select t.id into v_tech
  from public.technicians t
  join public.technician_services ts on ts.technician_id = t.id and ts.service_id = p_service_id
  where t.business_id = p_business_id and t.active
    and exists (select 1 from public.technician_availability a
      where a.technician_id = t.id and a.active
        and a.day_of_week = extract(dow from p_start at time zone 'Asia/Kolkata')::int
        and (p_start at time zone 'Asia/Kolkata')::time >= a.start_time
        and (v_end at time zone 'Asia/Kolkata')::time <= a.end_time)
    and not exists (select 1 from public.jobs j
      where j.assigned_technician_id = t.id and j.status in ('confirmed','assigned','in_progress')
        and tstzrange(j.scheduled_start, j.scheduled_end, '[)') && tstzrange(p_start, v_end, '[)'))
  order by t.name
  limit 1
  for update of t skip locked;

  if v_tech is null then
    return jsonb_build_object('ok', false, 'reason', 'slot_unavailable');
  end if;

  v_status := case v_mode when 'autonomous' then 'assigned' when 'balanced' then 'assigned' else 'pending_review' end;
  v_token := encode(extensions.gen_random_bytes(18), 'base64');
  v_token := translate(v_token, '+/=', '-_');

  begin
    insert into public.jobs (business_id, customer_id, service_id, conversation_id, issue_description,
      service_address, locality, scheduled_start, scheduled_end, status, assigned_technician_id,
      public_token, booking_mode, source)
    values (p_business_id, p_customer_id, p_service_id, p_conversation_id, p_issue, p_address, p_locality,
      p_start, v_end, v_status, case when v_status = 'assigned' then v_tech end, v_token, v_mode, p_source)
    returning id into v_job;
  exception when exclusion_violation then
    return jsonb_build_object('ok', false, 'reason', 'slot_unavailable');
  end;

  insert into public.job_events (job_id, event_type, actor_type, payload)
  values (v_job, 'booking_created', 'agent',
    jsonb_build_object('status', v_status, 'technician_id', v_tech, 'mode', v_mode));
  return jsonb_build_object('ok', true, 'job_id', v_job, 'status', v_status, 'public_token', v_token);
end $$;
revoke execute on function public.confirm_and_assign_booking(uuid,uuid,uuid,uuid,text,text,text,timestamptz,text) from public, anon, authenticated;

-- Customer confirmation page: exact-token lookup, safe columns only.
create function public.get_public_booking_by_token(p_token text) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'public_token', j.public_token, 'customer_first_name', split_part(c.name, ' ', 1),
    'service_name', s.name, 'locality', j.locality,
    'scheduled_start', j.scheduled_start, 'scheduled_end', j.scheduled_end,
    'technician_first_name', split_part(t.name, ' ', 1), 'status', j.status)
  from public.jobs j
  join public.customers c on c.id = j.customer_id
  join public.services s on s.id = j.service_id
  left join public.technicians t on t.id = j.assigned_technician_id
  where p_token is not null and j.public_token = p_token;
$$;
revoke execute on function public.get_public_booking_by_token(text) from public;
grant execute on function public.get_public_booking_by_token(text) to anon, authenticated;

alter publication supabase_realtime add table public.jobs, public.job_events, public.conversations;
