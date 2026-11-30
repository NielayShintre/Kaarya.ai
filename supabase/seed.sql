-- Dev seed: Shree Plumbing Services (fictional). Dates are relative to today in IST.
do $$
declare b uuid := gen_random_uuid(); s uuid[]; t uuid[]; i int; d date := (now() at time zone 'Asia/Kolkata')::date;
  names text[] := array['Pipe leakage repair','Tap installation or replacement','Drain blockage','Water pump repair','Bathroom fittings installation'];
  mins int[] := array[60,45,60,90,90];
  techs text[] := array['Vikram Kamble','Rajesh Sharma','Imran Shaikh','Sunil Pawar','Pradeep More'];
  skills int[][] := array[[1,2,3,4,5],[1,2,3,0,0],[1,2,4,0,0],[3,4,5,0,0],[1,2,5,0,0]];
  k int; c uuid; j uuid;
begin
  insert into public.businesses(id, name) values (b, 'Shree Plumbing Services');
  for i in 1..5 loop
    s[i] := gen_random_uuid();
    insert into public.services(id, business_id, name, duration_minutes) values (s[i], b, names[i], mins[i]);
  end loop;
  for i in 1..5 loop
    t[i] := gen_random_uuid();
    insert into public.technicians(id, business_id, name, phone) values (t[i], b, techs[i], '+91 90000 0000' || i);
    for k in 1..5 loop
      if skills[i][k] > 0 then
        insert into public.technician_services(technician_id, service_id) values (t[i], s[skills[i][k]]);
      end if;
    end loop;
    for k in 0..6 loop
      insert into public.technician_availability(technician_id, day_of_week, start_time, end_time) values (t[i], k, '09:00', '19:00');
    end loop;
  end loop;
  insert into public.service_areas(business_id, locality_name, aliases) values
    (b,'Andheri West','{andheri w,lokhandwala,versova}'), (b,'Andheri East','{andheri e,marol,chakala}'),
    (b,'Bandra West','{bandra w,pali hill,carter road}'), (b,'Juhu','{juhu tara,vile parle w}'),
    (b,'Goregaon West','{goregaon w,bangur nagar,motilal nagar}');
  -- Fictional sample jobs
  insert into public.customers(business_id,name,phone) values (b,'Demo Customer A','+91 98000 00000') returning id into c;
  insert into public.jobs(business_id,customer_id,service_id,issue_description,locality,scheduled_start,scheduled_end,status,assigned_technician_id,public_token)
  values (b,c,s[1],'Sample (fictional) job','Andheri West',(d + time '10:00') at time zone 'Asia/Kolkata',(d + time '11:00') at time zone 'Asia/Kolkata','assigned',t[1],encode(gen_random_bytes(18),'hex'))
  returning id into j;
  insert into public.job_events(job_id,event_type,actor_type,payload) values (j,'seeded_demo_job','system','{"fictional":true}');
end $$;
