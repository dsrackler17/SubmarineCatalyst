-- 001 · Append-only evidence, observations, event revisions, forecasts, outcomes.
-- Additive: creates the private schema sc_lab only. Touches no existing object.
-- Based on the kit's sql/01_stage.sql. Differences are listed in docs/SCHEMA.md.
begin;
create schema sc_lab;
revoke all on schema sc_lab from public;

create table sc_lab.evidence(
 id bigint generated always as identity primary key,
 source text not null,
 source_key text not null,           -- includes the release version, so A, B, A keeps three rows
 url text not null check(url like 'https://%'),
 locator text,                       -- page, item, JSON path or quoted passage position
 digest text not null check(digest ~ '^[0-9a-f]{64}$'),
 raw_sha256 text check(raw_sha256 ~ '^[0-9a-f]{64}$'),  -- hash of the privately stored raw file
 parser_version text not null,
 units text,
 confidence_reason text,
 payload jsonb not null,
 published_at timestamptz,
 retrieved_at timestamptz not null default clock_timestamp(),
 unique(source,source_key,digest));

create table sc_lab.observation(
 series text not null, observed date not null, known_at timestamptz not null,
 published_at timestamptz, value numeric, units text not null,
 evidence_id bigint not null references sc_lab.evidence,
 primary key(series,observed,known_at));

create table sc_lab.event_revision(
 event_key text not null, known_at timestamptz not null, issuer_key text not null,
 asset_key text not null, indication_key text not null, application_key text, cycle text not null,
 event_type text not null, target_from date, target_to date,
 precision_code text not null check(precision_code in ('day','window','unknown')),
 basis text not null check(basis in ('confirmed','company_guided','estimated')),
 change_kind text not null check(change_kind in ('new','extended','moved_earlier','corrected','disputed','resolved','withdrawn')),
 review text not null check(review in ('pending','verified','disputed','retracted')),
 note text, evidence_id bigint not null references sc_lab.evidence,
 primary key(event_key,known_at),
 check(case precision_code when 'unknown' then target_from is null and target_to is null
  when 'day' then target_from is not null and target_to is not null and target_to=target_from
  else target_from is not null and target_to is not null and target_to>target_from end),
 -- A trial completion date is never a regulatory action date.
 check(event_type not in ('pdufa','fda_decision') or basis <> 'estimated'));

create table sc_lab.forecast(
 id bigint generated always as identity primary key, subject text not null,
 target text not null, model_version text not null, input_cutoff timestamptz not null,
 issued_at timestamptz not null, horizon_end timestamptz not null,
 record_kind text not null check(record_kind in ('live','reconstructed')),
 calibrated boolean not null default false,
 probability numeric check(probability between 0 and 1), estimate numeric,
 inputs jsonb not null, check(probability is not null or estimate is not null),
 check(input_cutoff<=issued_at),
 check(record_kind='reconstructed' or issued_at<horizon_end),
 unique(subject,target,model_version,issued_at,horizon_end));

create table sc_lab.outcome(
 subject text not null, target text not null, horizon_end timestamptz not null,
 known_at timestamptz not null, label text not null, value numeric,
 evidence_id bigint not null references sc_lab.evidence,
 primary key(subject,target,horizon_end,known_at));

create function sc_lab.check_known() returns trigger language plpgsql set search_path=pg_catalog as $$
begin
 if not exists(select 1 from sc_lab.evidence e where e.id=new.evidence_id
  and e.retrieved_at<=new.known_at and (e.published_at is null or e.published_at<=new.known_at))
 then raise exception 'Evidence unavailable at cutoff'; end if;
 return new;
end $$;
create function sc_lab.immutable() returns trigger language plpgsql set search_path=pg_catalog as $$
begin raise exception 'Append a new revision'; end $$;
-- A live forecast is stamped here, never by the caller, and never after its outcome.
create function sc_lab.stamp_forecast() returns trigger language plpgsql set search_path=pg_catalog as $$
begin
 if new.record_kind='live' then
  new.issued_at := clock_timestamp();
  if exists(select 1 from sc_lab.outcome o where o.subject=new.subject and o.target=new.target and o.horizon_end=new.horizon_end)
  then raise exception 'Outcome already recorded; store as reconstructed'; end if;
 else
  new.issued_at := coalesce(new.issued_at, clock_timestamp());
 end if;
 return new;
end $$;
create trigger stamp before insert on sc_lab.forecast for each row execute function sc_lab.stamp_forecast();

do $$
declare t text;
begin
 foreach t in array array['observation','event_revision','outcome','evidence','forecast'] loop
  execute format('alter table sc_lab.%I enable row level security',t);
  execute format('create trigger sc_freeze before update or delete on sc_lab.%I for each row execute function sc_lab.immutable()',t);
  execute format('create trigger sc_freeze_truncate before truncate on sc_lab.%I for each statement execute function sc_lab.immutable()',t);
  if t in ('observation','event_revision','outcome') then
   execute format('create trigger availability before insert on sc_lab.%I for each row execute function sc_lab.check_known()',t);
  end if;
 end loop;
end $$;

-- What this system actually held at a time. Among rows known by then, the latest
-- publication wins, so a late-arriving old vintage cannot displace a newer one.
create function sc_lab.snapshot(at_time timestamptz) returns setof sc_lab.observation
language sql stable security invoker set search_path=pg_catalog as $$
 select distinct on(series,observed) * from sc_lab.observation where known_at<=at_time
 order by series,observed,coalesce(published_at,known_at) desc,known_at desc
$$;
-- What was public at a time, rebuilt from publication stamps. A reconstruction,
-- not a replay: rows with no publication time are left out.
create function sc_lab.public_reconstruction(at_time timestamptz) returns setof sc_lab.observation
language sql stable security invoker set search_path=pg_catalog as $$
 select distinct on(series,observed) * from sc_lab.observation where published_at<=at_time
 order by series,observed,published_at desc,known_at desc
$$;
revoke all on all tables in schema sc_lab from public;
revoke all on all functions in schema sc_lab from public;
commit;
