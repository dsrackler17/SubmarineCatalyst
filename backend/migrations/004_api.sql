-- 004 · Entitlement-checked read functions, and the admin review function.
-- These are the only objects the browser can reach. Additive: new public.sc_*
-- functions, no change to any existing table, policy, plan or trigger.
-- Requires: auth.uid(), public.profiles(id, is_paid, is_admin). See sql/compat_check.sql.
begin;
-- Reads only the caller's own row. If a paid_until or access_expires_at column
-- exists, a past date also ends access; otherwise is_paid alone decides, as today.
create function sc_lab.access() returns text language plpgsql stable security definer set search_path=pg_catalog as $$
declare p jsonb;
begin
 if auth.uid() is null then return 'anonymous'; end if;
 select to_jsonb(x) into p from public.profiles x where x.id=auth.uid();
 if p is null then return 'none'; end if;
 if (p->>'is_admin')::boolean is true then return 'admin'; end if;
 if (p->>'is_paid')::boolean is not true then return 'none'; end if;
 if coalesce(p->>'paid_until',p->>'access_expires_at')::timestamptz <= now() then return 'expired'; end if;
 return 'paid';
end $$;
create function sc_lab.require_paid() returns void language plpgsql stable security definer set search_path=pg_catalog as $$
begin if sc_lab.access() not in ('paid','admin') then raise exception 'Subscription required' using errcode='42501'; end if; end $$;
create function sc_lab.require_admin() returns void language plpgsql stable security definer set search_path=pg_catalog as $$
begin if sc_lab.access() <> 'admin' then raise exception 'Administrator required' using errcode='42501'; end if; end $$;

-- "What changed?" Reviewed rows only, newest first, with the value they replaced.
create function public.sc_event_changes(p_since timestamptz default null, p_limit int default 100)
returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return (select coalesce(jsonb_agg(to_jsonb(z)),'[]') from (
  select * from (
   select r.event_key, r.event_type, r.change_kind, r.review, r.basis, r.precision_code, r.target_from, r.target_to, r.note, r.known_at,
    lag(r.target_from) over w previous_from, lag(r.target_to) over w previous_to, r.cycle,
    (select alias from sc_lab.issuer_alias a where a.issuer_key=r.issuer_key and a.kind='ticker' and a.valid @> r.known_at::date limit 1) ticker,
    (select alias from sc_lab.asset_alias a where a.asset_key=r.asset_key order by array_position(array['brand','generic','code'],a.kind) limit 1) asset,
    (select name from sc_lab.indication i where i.indication_key=r.indication_key) indication,
    e.source, e.url, e.locator, e.published_at, e.retrieved_at, e.confidence_reason,
    (select max(e2.published_at) from sc_lab.event_revision r2 join sc_lab.evidence e2 on e2.id=r2.evidence_id
      where r2.event_key=r.event_key and r2.review='verified') last_verified_filing
   from sc_lab.event_revision r join sc_lab.evidence e on e.id=r.evidence_id
   where r.review in ('verified','disputed','retracted') window w as (partition by r.event_key order by r.known_at)
  ) q where p_since is null or known_at>p_since order by known_at desc limit least(greatest(p_limit,1),500)) z);
end $$;

create function public.sc_macro_series(p_series text[], p_from date default null, p_as_of timestamptz default now())
returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 if cardinality(p_series)>12 then raise exception 'Too many series'; end if;
 return jsonb_build_object('mode','live','as_of',p_as_of,
  'series',(select coalesce(jsonb_object_agg(series,j),'{}') from (
    select s.series, jsonb_build_object('units',max(s.units),'source',max(e.source),'url',max(e.url),'retrieved_at',max(e.retrieved_at),
      'points',jsonb_agg(jsonb_build_array(s.observed,s.value) order by s.observed)) j
    from sc_lab.snapshot(least(p_as_of,now())) s join sc_lab.evidence e on e.id=s.evidence_id
    where s.series=any(p_series) and (p_from is null or s.observed>=p_from) group by s.series) q),
  'health',(select coalesce(jsonb_object_agg(source,jsonb_build_object('last_success',last_success,'last_status',last_status,'next_retry_at',next_retry_at)),'{}') from sc_lab.source_health));
end $$;

create function public.sc_report_issue(p_event_key text, p_reason text) returns void
language plpgsql security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 if length(trim(p_reason)) not between 10 and 2000 then raise exception 'Describe the issue in 10 to 2000 characters'; end if;
 if not exists(select 1 from sc_lab.event_revision where event_key=p_event_key and review<>'pending') then raise exception 'Unknown event'; end if;
 if (select count(*) from sc_lab.dispute where opened_by=auth.uid() and at>now()-interval '1 day')>=10 then raise exception 'Daily limit reached'; end if;
 insert into sc_lab.dispute(event_key,opened_by,reason,status) values(p_event_key,auth.uid(),p_reason,'open');
end $$;

create function public.sc_review_queue(p_state text default 'open', p_limit int default 100)
returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_admin();
 return jsonb_build_object(
  'candidates',(select coalesce(jsonb_agg(to_jsonb(q) order by q.id),'[]') from (
    select c.id,c.kind,c.origin,c.payload,c.quoted_text,c.parser_version,c.created_at,coalesce(a.action,'open') state,a.reason last_reason,a.at last_action_at,
     e.url,e.locator,e.published_at,e.retrieved_at,e.confidence_reason
    from sc_lab.candidate c left join sc_lab.evidence e on e.id=c.evidence_id
    left join lateral (select * from sc_lab.review_action a where a.candidate_id=c.id order by id desc limit 1) a on true
    where p_state='all' or (p_state='open' and coalesce(a.action,'reopen') in ('reopen','dispute')) or a.action=p_state
    order by c.id limit least(greatest(p_limit,1),500)) q),
  'disputes',(select coalesce(jsonb_agg(to_jsonb(d)-'opened_by' order by d.id desc),'[]') from (select * from sc_lab.dispute order by id desc limit 50) d),
  'quarantine',(select coalesce(jsonb_agg(to_jsonb(x) order by x.id desc),'[]') from (select * from sc_lab.quarantine order by id desc limit 50) x),
  'health',(select coalesce(jsonb_agg(to_jsonb(h) order by h.source),'[]') from sc_lab.source_health h));
end $$;

-- Approval needs a source URL, a location in it, and a publication time. The
-- reviewer may attach them here. A rejected candidate is kept.
create function public.sc_review_decide(p_candidate bigint, p_action text, p_reason text, p_evidence jsonb default null)
returns jsonb language plpgsql security definer set search_path=pg_catalog as $$
declare c sc_lab.candidate; e sc_lab.evidence; p jsonb; prev sc_lab.event_revision; v_prec text; v_from date; v_to date; v_kind text; v_state text; v_ev bigint;
begin
 perform sc_lab.require_admin();
 if p_action not in ('approve','reject','dispute','reopen') then raise exception 'Unknown action'; end if;
 select * into c from sc_lab.candidate where id=p_candidate;
 if not found then raise exception 'Unknown candidate'; end if;
 perform pg_advisory_xact_lock(hashtext('sc_lab.candidate'), p_candidate::int);
 select action into v_state from sc_lab.review_action where candidate_id=p_candidate order by id desc limit 1;
 if v_state='approve' then raise exception 'Already approved; submit a new candidate to change it'; end if;
 insert into sc_lab.review_action(candidate_id,action,reviewer,reason) values(p_candidate,p_action,auth.uid(),p_reason);
 if p_action<>'approve' then return jsonb_build_object('state',p_action); end if;

 v_ev := c.evidence_id;
 if p_evidence is not null then
  v_ev := sc_lab.add_evidence(p_evidence||jsonb_build_object('payload',p_evidence,'parser_version','reviewer'),'reviewer','candidate|'||p_candidate,null);
 end if;
 select * into e from sc_lab.evidence where id=v_ev;
 if e.id is null or e.locator is null or e.published_at is null or length(trim(e.locator))<3 then
  raise exception 'Approval needs a source URL, its location in the source, and a publication time'; end if;
 p := c.payload;
 if c.kind='crl' then return sc_lab.publish_crl(c,e); end if;      -- 005
 if c.kind='record' then return sc_lab.publish_record(c,e); end if;
 if c.kind='field' then
  if p->>'field'='cmo_audit_flag' and p->'new_value'='true' and not sc_lab.names_483(c,e) then
   raise exception 'A Form 483 claim needs an exact quote that names the Form 483'; end if;
  insert into sc_lab.field_revision(entity,entity_key,field,old_value,new_value,candidate_id,evidence_id)
  values(p->>'entity',p->>'entity_key',p->>'field',p->'old_value',p->'new_value',c.id,e.id);
  return jsonb_build_object('state','approve','published','field_revision');
 end if;
 v_from := (p->>'target_from')::date; v_to := (p->>'target_to')::date;
 v_prec := case when v_from is null then 'unknown' when v_from=v_to then 'day' else 'window' end;
 select * into prev from sc_lab.event_revision where event_key=p->>'event_key' and review<>'pending' order by known_at desc limit 1;
 v_kind := coalesce(nullif(p->>'change_kind',''), case when prev.event_key is null then 'new' when v_to>prev.target_to then 'extended' when v_to<prev.target_to then 'moved_earlier' else 'corrected' end);
 insert into sc_lab.event_revision(event_key,known_at,issuer_key,asset_key,indication_key,application_key,cycle,event_type,target_from,target_to,precision_code,basis,change_kind,review,note,evidence_id)
 values(p->>'event_key',clock_timestamp(),p->>'issuer_key',p->>'asset_key',p->>'indication_key',p->>'application_key',p->>'cycle',p->>'event_type',v_from,v_to,v_prec,p->>'basis',v_kind,
  case v_kind when 'disputed' then 'disputed' when 'withdrawn' then 'retracted' else 'verified' end,p->>'note',e.id);
 return jsonb_build_object('state','approve','published','event_revision','change_kind',v_kind);
end $$;

revoke all on all functions in schema sc_lab from public;
revoke all on function public.sc_event_changes(timestamptz,int), public.sc_macro_series(text[],date,timestamptz), public.sc_report_issue(text,text),
 public.sc_review_queue(text,int), public.sc_review_decide(bigint,text,text,jsonb) from public, anon;
-- anon gets no execute right at all; signed-in callers are then checked by name.
grant execute on function public.sc_event_changes(timestamptz,int), public.sc_macro_series(text[],date,timestamptz), public.sc_report_issue(text,text),
 public.sc_review_queue(text,int), public.sc_review_decide(bigint,text,text,jsonb) to authenticated;
grant execute on function sc_lab.ingest_observations(jsonb), sc_lab.ingest_records(jsonb), sc_lab.submit_candidate(jsonb), sc_lab.quarantine_batch(jsonb),
 sc_lab.record_run(jsonb), sc_lab.last_checkpoint(text), sc_lab.issue_forecast(jsonb), sc_lab.record_outcome(jsonb) to sc_worker;
commit;
