-- 006 · Recovery estimates are shown only from a model that passed every test and
-- that an administrator released. Additive. Until then the answer is "insufficient_data".
begin;
alter table sc_lab.crl_revision add column application_number text check(application_number ~ '^(NDA|BLA)[0-9]{6}$');

create table sc_lab.model_evaluation(
 id bigint generated always as identity primary key, model_version text not null, target text not null,
 evaluated_at timestamptz not null default clock_timestamp(), data_through date not null,
 letters int not null check(letters>=0), approved int not null check(approved between 0 and letters),
 gates jsonb not null check(jsonb_typeof(gates)='object' and gates<>'{}'), report jsonb not null);
create table sc_lab.model_release(
 id bigint generated always as identity primary key, model_version text not null, target text not null,
 released boolean not null, decided_by uuid not null, decided_at timestamptz not null default clock_timestamp(), reason text not null);
do $$ declare t text; begin
 foreach t in array array['model_evaluation','model_release'] loop
  execute format('alter table sc_lab.%I enable row level security',t);
  execute format('create trigger sc_freeze before update or delete on sc_lab.%I for each row execute function sc_lab.immutable()',t);
  execute format('create trigger sc_freeze_truncate before truncate on sc_lab.%I for each statement execute function sc_lab.immutable()',t);
 end loop;
end $$;

create function sc_lab.record_evaluation(r jsonb) returns bigint language sql security definer set search_path=pg_catalog as $$
 insert into sc_lab.model_evaluation(model_version,target,data_through,letters,approved,gates,report)
 values(r->>'model',r->>'target_key',(r->>'data_through')::date,(r->>'letters')::int,(r->>'approved')::int,r->'gates',r) returning id $$;
-- The newest test decides. A later failure withdraws a released model by itself.
create function sc_lab.model_ready(p_target text) returns sc_lab.model_evaluation language sql stable set search_path=pg_catalog as $$
 select e from sc_lab.model_evaluation e where e.target=p_target and e.id=(select max(id) from sc_lab.model_evaluation where target=p_target)
  and not exists(select 1 from jsonb_each(e.gates) g where g.value is distinct from 'true'::jsonb) $$;

create function public.sc_release_model(p_target text, p_release boolean, p_reason text) returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
declare e sc_lab.model_evaluation;
begin
 perform sc_lab.require_admin();
 if length(trim(coalesce(p_reason,'')))<10 then raise exception 'Give a reason'; end if;
 e := sc_lab.model_ready(p_target);
 if p_release and e.id is null then raise exception 'The newest test of this model has not passed every check'; end if;
 insert into sc_lab.model_release(model_version,target,released,decided_by,reason)
 values(coalesce(e.model_version,'none'),p_target,p_release,auth.uid(),trim(p_reason));
 return jsonb_build_object('released',p_release,'model',e.model_version);
end $$;

create function public.sc_recovery_status() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
declare k constant text := 'crl_approval_12m'; e sc_lab.model_evaluation; ok sc_lab.model_evaluation; rel sc_lab.model_release;
begin
 perform sc_lab.require_paid();
 select * into e from sc_lab.model_evaluation where target=k order by id desc limit 1;
 ok := sc_lab.model_ready(k);
 select * into rel from sc_lab.model_release where target=k order by id desc limit 1;
 if ok.id is not null and rel.released and rel.model_version=ok.model_version then
  return jsonb_build_object('status','published','model',ok.model_version,'data_through',ok.data_through,
   'estimates',(select coalesce(jsonb_object_agg(subject,jsonb_build_object('probability',probability,'low',inputs->'low_80','high',inputs->'high_80','issued_at',issued_at)),'{}') from (
     select distinct on(subject) * from sc_lab.forecast where target=k and model_version=ok.model_version and record_kind='live' and inputs->'publishable'='true' order by subject,issued_at desc) f));
 end if;
 return jsonb_build_object('status','insufficient_data','data_through',e.data_through,'letters',e.letters,'approved',e.approved,
  'failed',(select coalesce(jsonb_agg(key order by key),'[]') from jsonb_each(e.gates) where value is distinct from 'true'::jsonb));
end $$;

-- Where a stated cash runway came from: the first document that gave the current date.
create or replace function public.sc_crl_records() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return (select coalesce(jsonb_agg(z.j order by z.d desc),'[]') from (
  select distinct on (r.crl_key) r.crl_date d, to_jsonb(r)-'evidence_id'-'candidate_id'-'note' ||
   jsonb_build_object('history',(select jsonb_agg(jsonb_build_object('note',h.note,'summary',h.summary,'url',e.url,'locator',e.locator,'published_at',e.published_at,'known_at',h.known_at) order by e.published_at)
     from sc_lab.crl_revision h join sc_lab.evidence e on e.id=h.evidence_id where h.crl_key=r.crl_key),
    'runway_source',(select jsonb_build_object('url',e.url,'locator',e.locator,'published_at',e.published_at,'quote',c.quoted_text)
     from sc_lab.crl_revision h join sc_lab.evidence e on e.id=h.evidence_id join sc_lab.candidate c on c.id=h.candidate_id
     where h.crl_key=r.crl_key and h.runway_through=r.runway_through order by h.known_at limit 1)) j
  from sc_lab.crl_revision r order by r.crl_key, r.known_at desc) z);
end $$;

-- The current approved date of each event, with every name its drug has, so that the
-- older pages can show the same date as the change page.
create function public.sc_reviewed_dates() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return (select coalesce(jsonb_agg(jsonb_build_object('event_type',r.event_type,'from',r.target_from,'to',r.target_to,'state',r.review,
   'tickers',(select jsonb_agg(alias) from sc_lab.issuer_alias a where a.issuer_key=r.issuer_key and a.kind='ticker' and a.valid @> current_date),
   'names',(select jsonb_agg(lower(alias)) from sc_lab.asset_alias a where a.asset_key=r.asset_key),
   'url',e.url,'locator',e.locator,'published_at',e.published_at)),'[]')
  from (select distinct on(event_key) * from sc_lab.event_revision where review<>'pending' order by event_key,known_at desc) r
  join sc_lab.evidence e on e.id=r.evidence_id where r.review='verified' and r.target_from is not null);
end $$;

-- Forward tests. A forecast is stored first; its outcome is added when it is known.
create function sc_lab.open_forecasts(p_target text) returns jsonb language sql stable security definer set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(to_jsonb(f) order by f.issued_at),'[]') from sc_lab.forecast f where f.target=p_target and f.record_kind='live'
  and not exists(select 1 from sc_lab.outcome o where o.subject=f.subject and o.target=f.target and o.horizon_end=f.horizon_end) $$;
create view sc_lab.forward_result as
 select f.target,f.model_version,f.subject,f.issued_at,f.horizon_end,f.probability,f.estimate,f.inputs,o.value outcome,o.known_at
 from sc_lab.forecast f join sc_lab.outcome o using(subject,target,horizon_end) where f.record_kind='live' and f.issued_at<o.known_at;

revoke all on all tables in schema sc_lab from public;
revoke all on function sc_lab.record_evaluation(jsonb), sc_lab.model_ready(text), sc_lab.open_forecasts(text) from public;
revoke all on function public.sc_release_model(text,boolean,text), public.sc_recovery_status(), public.sc_reviewed_dates() from public, anon;
grant execute on function public.sc_release_model(text,boolean,text), public.sc_recovery_status(), public.sc_reviewed_dates() to authenticated;
grant execute on function sc_lab.record_evaluation(jsonb), sc_lab.open_forecasts(text) to sc_worker;
commit;
