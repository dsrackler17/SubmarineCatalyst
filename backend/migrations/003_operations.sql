-- 003 · Untrusted candidates, reviewer actions, disputes, quarantine, job history,
-- and the restricted worker. Additive.
begin;
do $$ begin if not exists(select 1 from pg_roles where rolname='sc_worker') then create role sc_worker nologin; end if; end $$;
grant usage on schema sc_lab to sc_worker;

-- Anything read by a model or a parser from prose. Never shown to subscribers.
create table sc_lab.candidate(
 id bigint generated always as identity primary key,
 kind text not null check(kind in ('event','field','crl','record')),
 origin text not null check(origin in ('llm','parser','legacy_override','subscriber_report','import')),
 dedupe_key text not null unique, payload jsonb not null,
 evidence_id bigint references sc_lab.evidence, quoted_text text,
 parser_version text not null, created_at timestamptz not null default clock_timestamp());
-- Reviewer decisions. The newest action is the current state.
create table sc_lab.review_action(
 id bigint generated always as identity primary key,
 candidate_id bigint not null references sc_lab.candidate,
 action text not null check(action in ('approve','reject','dispute','reopen')),
 reviewer uuid not null, reason text not null check(length(trim(reason))>=5),
 at timestamptz not null default clock_timestamp());
create table sc_lab.dispute(
 id bigint generated always as identity primary key, event_key text not null,
 opened_by uuid, reason text not null, evidence_id bigint references sc_lab.evidence,
 status text not null check(status in ('open','resolved')), at timestamptz not null default clock_timestamp());
-- A reviewed correction to a legacy column. Probabilities are never corrected in
-- place: a new model version issues a new forecast instead.
create table sc_lab.field_revision(
 id bigint generated always as identity primary key, entity text not null, entity_key text not null,
 field text not null check(field !~* '(poa|probability|score|grade)'),
 old_value jsonb, new_value jsonb not null, candidate_id bigint not null references sc_lab.candidate,
 evidence_id bigint not null references sc_lab.evidence, known_at timestamptz not null default clock_timestamp());
create table sc_lab.quarantine(
 id bigint generated always as identity primary key, source text not null, reason text not null,
 raw_sha256 text, sample jsonb, rows integer not null check(rows>=0), at timestamptz not null default clock_timestamp());
create table sc_lab.job_run(
 id bigint generated always as identity primary key, source text not null,
 started_at timestamptz not null, finished_at timestamptz not null default clock_timestamp(),
 status text not null check(status in ('ok','partial','failed','disabled')),
 rows_in integer not null default 0, rows_new integer not null default 0, rows_unchanged integer not null default 0,
 rows_rejected integer not null default 0, requests integer not null default 0,
 checkpoint jsonb, error text, next_retry_at timestamptz);
do $$ declare t text; begin
 foreach t in array array['candidate','review_action','dispute','field_revision','quarantine','job_run'] loop
  execute format('alter table sc_lab.%I enable row level security',t);
  execute format('create trigger sc_freeze before update or delete on sc_lab.%I for each row execute function sc_lab.immutable()',t);
  execute format('create trigger sc_freeze_truncate before truncate on sc_lab.%I for each statement execute function sc_lab.immutable()',t);
 end loop;
end $$;

create function sc_lab.add_evidence(r jsonb, p_source text, p_key text, p_raw text) returns bigint
language plpgsql set search_path=pg_catalog as $$
declare v_id bigint; v_digest text := encode(sha256(convert_to((r->'payload')::text,'UTF8')),'hex');
begin
 insert into sc_lab.evidence(source,source_key,url,locator,digest,raw_sha256,parser_version,units,confidence_reason,payload,published_at)
 values(p_source,p_key,r->>'url',r->>'locator',v_digest,p_raw,r->>'parser_version',r->>'units',r->>'confidence_reason',r->'payload',(r->>'published_at')::timestamptz)
 on conflict do nothing returning id into v_id;
 if v_id is null then select id into v_id from sc_lab.evidence where source=p_source and source_key=p_key and digest=v_digest; end if;
 return v_id;
end $$;

-- The only way a worker writes observations. One transaction per batch. Repeating
-- a batch changes nothing; a value that changes, or changes back, adds a release.
create function sc_lab.ingest_observations(batch jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
declare r jsonb; prev sc_lab.observation; v_source text := batch->>'source'; n_new int := 0; n_same int := 0; n_bad int := 0;
 n_release int; v_id bigint; v_pub timestamptz; v_val numeric; v_known timestamptz;
begin
 if v_source is null or jsonb_typeof(batch->'rows') is distinct from 'array' then raise exception 'Batch needs source and rows'; end if;
 perform pg_advisory_xact_lock(hashtext('sc_lab.'||v_source));
 for r in select x from jsonb_array_elements(batch->'rows') with ordinality t(x,n)
  order by x->>'series', x->>'observed', (x->>'published_at')::timestamptz nulls last, n loop
  v_pub := (r->>'published_at')::timestamptz; v_val := (r->>'value')::numeric;
  if v_pub > clock_timestamp() or (r->>'observed')::date > (now()+interval '1 day')::date then
   n_bad := n_bad+1;
   insert into sc_lab.quarantine(source,reason,raw_sha256,sample,rows) values(v_source,'future_dated',batch->>'raw_sha256',r,1);
   continue;
  end if;
  if v_pub is null then
   select * into prev from sc_lab.observation where series=r->>'series' and observed=(r->>'observed')::date order by known_at desc limit 1;
  else
   select * into prev from sc_lab.observation where series=r->>'series' and observed=(r->>'observed')::date and published_at=v_pub order by known_at desc limit 1;
  end if;
  if found and prev.value is not distinct from v_val and prev.units=r->>'units' then n_same := n_same+1; continue; end if;
  select count(*)+1, greatest(clock_timestamp(), max(known_at)+interval '1 microsecond') into n_release, v_known
   from sc_lab.observation where series=r->>'series' and observed=(r->>'observed')::date;
  v_id := sc_lab.add_evidence(r, v_source, concat_ws('|',r->>'series',r->>'observed',coalesce(r->>'release','r'||n_release)||'#'||n_release), batch->>'raw_sha256');
  insert into sc_lab.observation values(r->>'series',(r->>'observed')::date,greatest(v_known,clock_timestamp()),v_pub,v_val,r->>'units',v_id);
  n_new := n_new+1;
 end loop;
 return jsonb_build_object('new',n_new,'unchanged',n_same,'rejected',n_bad);
end $$;

-- Evidence without a numeric series: filings, registry rows, regulatory actions.
create function sc_lab.ingest_records(batch jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
declare r jsonb; v_source text := batch->>'source'; n_new int := 0; n_same int := 0; prev text; n int; d text;
begin
 if v_source is null or jsonb_typeof(batch->'rows') is distinct from 'array' then raise exception 'Batch needs source and rows'; end if;
 perform pg_advisory_xact_lock(hashtext('sc_lab.'||v_source));
 for r in select * from jsonb_array_elements(batch->'rows') loop
  d := encode(sha256(convert_to((r->'payload')::text,'UTF8')),'hex');
  select digest into prev from sc_lab.evidence where source=v_source and source_key like replace(replace(replace(r->>'key','\','\\'),'%','\%'),'_','\_')||'|r%' order by id desc limit 1;
  if prev=d then n_same := n_same+1; continue; end if;
  select count(*)+1 into n from sc_lab.evidence where source=v_source and source_key like replace(replace(replace(r->>'key','\','\\'),'%','\%'),'_','\_')||'|r%';
  perform sc_lab.add_evidence(r, v_source, (r->>'key')||'|r'||n, batch->>'raw_sha256');
  n_new := n_new+1;
 end loop;
 return jsonb_build_object('new',n_new,'unchanged',n_same,'rejected',0);
end $$;

create function sc_lab.submit_candidate(c jsonb) returns bigint
language plpgsql security definer set search_path=pg_catalog as $$
declare v_ev bigint; v_id bigint;
begin
 if c ? 'evidence' then v_ev := sc_lab.add_evidence(c->'evidence', c->'evidence'->>'source', c->'evidence'->>'key', c->'evidence'->>'raw_sha256'); end if;
 insert into sc_lab.candidate(kind,origin,dedupe_key,payload,evidence_id,quoted_text,parser_version)
 values(c->>'kind',c->>'origin',c->>'dedupe_key',c->'payload',v_ev,c->>'quoted_text',c->>'parser_version')
 on conflict(dedupe_key) do nothing returning id into v_id;
 return v_id; -- null when the same candidate was already queued
end $$;
create function sc_lab.quarantine_batch(q jsonb) returns void language sql security definer set search_path=pg_catalog as $$
 insert into sc_lab.quarantine(source,reason,raw_sha256,sample,rows) values(q->>'source',q->>'reason',q->>'raw_sha256',q->'sample',(q->>'rows')::int) $$;
create function sc_lab.record_run(j jsonb) returns void language sql security definer set search_path=pg_catalog as $$
 insert into sc_lab.job_run(source,started_at,status,rows_in,rows_new,rows_unchanged,rows_rejected,requests,checkpoint,error,next_retry_at)
 values(j->>'source',(j->>'started_at')::timestamptz,j->>'status',coalesce((j->>'rows_in')::int,0),coalesce((j->>'rows_new')::int,0),
  coalesce((j->>'rows_unchanged')::int,0),coalesce((j->>'rows_rejected')::int,0),coalesce((j->>'requests')::int,0),j->'checkpoint',left(j->>'error',500),(j->>'next_retry_at')::timestamptz) $$;
create function sc_lab.last_checkpoint(p_source text) returns jsonb language sql stable security definer set search_path=pg_catalog as $$
 select checkpoint from sc_lab.job_run where source=p_source and checkpoint is not null and checkpoint<>'null'::jsonb order by id desc limit 1 $$;
create function sc_lab.issue_forecast(f jsonb) returns bigint language sql security definer set search_path=pg_catalog as $$
 insert into sc_lab.forecast(subject,target,model_version,input_cutoff,issued_at,horizon_end,record_kind,probability,estimate,inputs)
 values(f->>'subject',f->>'target',f->>'model_version',(f->>'input_cutoff')::timestamptz,(f->>'issued_at')::timestamptz,(f->>'horizon_end')::timestamptz,
  f->>'record_kind',(f->>'probability')::numeric,(f->>'estimate')::numeric,f->'inputs') returning id $$;
create function sc_lab.record_outcome(o jsonb) returns void language plpgsql security definer set search_path=pg_catalog as $$
declare v_ev bigint := sc_lab.add_evidence(o->'evidence',o->'evidence'->>'source',o->'evidence'->>'key',o->'evidence'->>'raw_sha256');
begin
 insert into sc_lab.outcome values(o->>'subject',o->>'target',(o->>'horizon_end')::timestamptz,clock_timestamp(),o->>'label',(o->>'value')::numeric,v_ev);
end $$;

create view sc_lab.source_health as
select s.source, l.status last_status, l.finished_at last_attempt, l.error last_error, l.next_retry_at,
 (select max(finished_at) from sc_lab.job_run j where j.source=s.source and j.status in ('ok','partial')) last_success,
 (select coalesce(sum(rows_rejected),0) from sc_lab.job_run j where j.source=s.source and finished_at>now()-interval '30 days') rows_rejected_30d,
 (select count(*) from sc_lab.job_run j where j.source=s.source and j.status='failed'
   and j.id>coalesce((select max(id) from sc_lab.job_run k where k.source=s.source and k.status in ('ok','partial')),0)) failures_in_a_row
from (select distinct source from sc_lab.job_run) s
cross join lateral (select * from sc_lab.job_run j where j.source=s.source order by id desc limit 1) l;

revoke all on all tables in schema sc_lab from public;
revoke all on all functions in schema sc_lab from public;
grant execute on function sc_lab.ingest_observations(jsonb), sc_lab.ingest_records(jsonb), sc_lab.submit_candidate(jsonb),
 sc_lab.quarantine_batch(jsonb), sc_lab.record_run(jsonb), sc_lab.last_checkpoint(text), sc_lab.issue_forecast(jsonb), sc_lab.record_outcome(jsonb) to sc_worker;
commit;
