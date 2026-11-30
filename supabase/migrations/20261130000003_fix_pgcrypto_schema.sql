-- Patch: pgcrypto lives in the extensions schema on Supabase.
create or replace function public.confirm_and_assign_booking(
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

