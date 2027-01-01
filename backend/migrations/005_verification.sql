-- 005 · Reviewed CRL records, and a source check for every catalyst and CRL row
-- the site already has. Additive: reads existing tables, changes none of them.
begin;
create table sc_lab.crl_revision(
 crl_key text not null, known_at timestamptz not null default clock_timestamp(),
 ticker text not null, company_name text not null, drug text not null, indication text not null,
 crl_date date not null, deficiencies text[] not null check(cardinality(deficiencies)>0 and
  deficiencies <@ array['cmc','facility','nonclinical','clinical_efficacy','clinical_safety','labeling','human_factors','other']),
 clinical_data_requested boolean, fda_meeting text not null default 'none_disclosed' check(fda_meeting in ('none_disclosed','requested','scheduled','held')),
 resubmission text not null default 'not_filed' check(resubmission in ('not_filed','filed','accepted','approved','withdrawn')),
 runway_through date,                 -- as stated by the company, never calculated here
 form_483 boolean check(form_483),    -- true or unknown. Silence in a source is not "no".
 summary text not null, note text, candidate_id bigint not null references sc_lab.candidate,
 evidence_id bigint not null references sc_lab.evidence, primary key(crl_key,known_at));
create table sc_lab.record_verification(
 entity text not null, record_key text not null, known_at timestamptz not null default clock_timestamp(),
 candidate_id bigint not null references sc_lab.candidate, evidence_id bigint not null references sc_lab.evidence,
 primary key(entity,record_key,known_at));
do $$ declare t text; begin
 foreach t in array array['crl_revision','record_verification'] loop
  execute format('alter table sc_lab.%I enable row level security',t);
  execute format('create trigger sc_freeze before update or delete on sc_lab.%I for each row execute function sc_lab.immutable()',t);
  execute format('create trigger sc_freeze_truncate before truncate on sc_lab.%I for each statement execute function sc_lab.immutable()',t);
 end loop;
end $$;

create function sc_lab.names_483(c sc_lab.candidate, e sc_lab.evidence) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(e.payload->>'quote',c.quoted_text,'') ~* 'form\s+(fda\s+)?483' $$;

-- A later document adds to what is known. Fields it does not mention are carried over.
create function sc_lab.publish_crl(c sc_lab.candidate, e sc_lab.evidence) returns jsonb
language plpgsql set search_path=pg_catalog as $$
declare prev jsonb; p jsonb; r sc_lab.crl_revision;
begin
 select to_jsonb(x)-'known_at'-'evidence_id'-'candidate_id'-'note' into prev from sc_lab.crl_revision x where x.crl_key=c.payload->>'crl_key' order by known_at desc limit 1;
 p := coalesce(prev,'{}') || jsonb_strip_nulls(c.payload);
 if prev is not null and (p->>'crl_date') is distinct from (prev->>'crl_date') then raise exception 'Another CRL date needs its own crl_key'; end if;
 if c.payload->'form_483'='true' and not sc_lab.names_483(c,e) then raise exception 'A Form 483 claim needs an exact quote that names the Form 483'; end if;
 r := jsonb_populate_record(null::sc_lab.crl_revision, '{"fda_meeting":"none_disclosed","resubmission":"not_filed"}'::jsonb || p || jsonb_build_object('known_at',clock_timestamp(),'candidate_id',c.id,'evidence_id',e.id));
 insert into sc_lab.crl_revision select r.*;
 return jsonb_build_object('state','approve','published','crl_revision');
end $$;
-- Scraped page text and placeholders are not drug names. Such a row cannot be checked.
create function sc_lab.drug_named(s text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(trim(s),'')<>'' and trim(s) !~* 'needs update|pending resolution|name pending|drug pending|drug not identified|exhibit [0-9]|\.html?\y|pdufa date|^(drug|placeholder|tbd|unknown|pending|null|newsroom|contact us|investors?|press releases?|news releases?|forward-looking statements?)$|^ex-[0-9]|^§' $$;
create function sc_lab.publish_record(c sc_lab.candidate, e sc_lab.evidence) returns jsonb
language plpgsql set search_path=pg_catalog as $$
begin
 if c.payload->>'entity'<>'catalyst_events' and not sc_lab.drug_named(c.payload->>'drug') then
  raise exception 'This row does not name a drug. Correct the row first'; end if;
 insert into sc_lab.record_verification(entity,record_key,candidate_id,evidence_id) values(c.payload->>'entity',c.payload->>'entity_key',c.id,e.id);
 return jsonb_build_object('state','approve','published','record_verification');
end $$;

-- The key is made of the claims themselves, so editing a row removes its check.
-- js/sc-contract.js recordKey() must give the same text.
create function sc_lab.record_key(j jsonb) returns text language sql immutable set search_path=pg_catalog as $$
 select lower(array_to_string(array(select regexp_replace(trim(coalesce(v,'')),'\s+',' ','g') from unnest(array[
  j->>'ticker', coalesce(j->>'drug',j->>'drug_name',j->>'event_description',j->>'title'), j->>'indication', coalesce(j->>'date',j->>'event_date',j->>'crl_date')]) with ordinality u(v,n) order by n),'|')) $$;
create function sc_lab.existing_records() returns table(entity text, record_key text, row_data jsonb)
language plpgsql stable set search_path=pg_catalog as $$
declare t text;
begin
 foreach t in array array['pdufa_events','catalyst_events','crl_events'] loop
  if to_regclass('public.'||t) is not null then
   return query execute format('select distinct on (k) %L::text, k, j from (select to_jsonb(x) j, sc_lab.record_key(to_jsonb(x)) k from public.%I x) q order by k',t,t);
  end if;
 end loop;
end $$;
-- Puts every existing row in the review queue once. Safe to repeat. A source the
-- row already names is passed on as a lead, not as evidence.
create function sc_lab.queue_existing_records() returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
declare n_rec int; n_483 int;
begin
 insert into sc_lab.candidate(kind,origin,dedupe_key,payload,parser_version)
 select 'record','import','record|'||entity||'|'||record_key, jsonb_strip_nulls(jsonb_build_object('entity',entity,'entity_key',record_key,
  'ticker',row_data->>'ticker','drug',coalesce(row_data->>'drug',row_data->>'drug_name',row_data->>'event_description'),'indication',row_data->>'indication',
  'date',coalesce(row_data->>'date',row_data->>'event_date',row_data->>'crl_date'),'stated_source',coalesce(row_data->>'source_url',row_data->>'source'))),'existing-records/1'
 from sc_lab.existing_records() on conflict(dedupe_key) do nothing;
 get diagnostics n_rec = row_count;
 insert into sc_lab.candidate(kind,origin,dedupe_key,payload,parser_version)
 select 'field','import','483|'||entity||'|'||record_key, jsonb_build_object('entity',entity,'entity_key',record_key,'field','cmo_audit_flag','old_value',null,'new_value',true),'existing-records/1'
 from sc_lab.existing_records() where row_data->>'cmo_audit_flag'='true' on conflict(dedupe_key) do nothing;
 get diagnostics n_483 = row_count;
 return jsonb_build_object('records',n_rec,'form_483_claims',n_483);
end $$;

-- What the browser may ask for.
create function public.sc_my_access() returns text language sql stable security definer set search_path=pg_catalog as $$ select sc_lab.access() $$;
create function public.sc_has_access() returns boolean language sql stable security definer set search_path=pg_catalog as $$ select sc_lab.access() in ('paid','admin') $$;

create function public.sc_crl_records() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return (select coalesce(jsonb_agg(z.j order by z.d desc),'[]') from (
  select distinct on (r.crl_key) r.crl_date d, to_jsonb(r)-'evidence_id'-'candidate_id'-'note' ||
   jsonb_build_object('history',(select jsonb_agg(jsonb_build_object('note',h.note,'summary',h.summary,'url',e.url,'locator',e.locator,'published_at',e.published_at,'known_at',h.known_at) order by e.published_at)
    from sc_lab.crl_revision h join sc_lab.evidence e on e.id=h.evidence_id where h.crl_key=r.crl_key)) j
  from sc_lab.crl_revision r order by r.crl_key, r.known_at desc) z);
end $$;
-- verified | disputed per existing row. A row that is absent has not been checked.
create function public.sc_record_status() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return jsonb_build_object(
  'records',(select coalesce(jsonb_object_agg(entity||'|'||record_key,j),'{}') from (
   select v.entity,v.record_key,jsonb_build_object('state','verified','url',e.url,'locator',e.locator,'published_at',e.published_at) j
   from (select distinct on(entity,record_key) * from sc_lab.record_verification order by entity,record_key,known_at desc) v join sc_lab.evidence e on e.id=v.evidence_id
   union all
   select c.payload->>'entity',c.payload->>'entity_key',jsonb_build_object('state','disputed') from sc_lab.candidate c
   cross join lateral (select action from sc_lab.review_action a where a.candidate_id=c.id order by id desc limit 1) a where c.kind='record' and a.action in ('reject','dispute')) q),
  'form_483',(select coalesce(jsonb_agg(entity||'|'||entity_key),'[]') from (select distinct on(entity,entity_key) * from sc_lab.field_revision where field='cmo_audit_flag' order by entity,entity_key,known_at desc) f where f.new_value='true'));
end $$;
create function public.sc_verification_coverage() returns jsonb language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_admin();
 return (select coalesce(jsonb_agg(to_jsonb(q) order by q.entity),'[]') from (
  select x.entity, count(*) records, count(v.record_key) verified, count(c.id) filter(where v.record_key is null and a.action in ('reject','dispute')) disputed,
   count(*) filter(where c.id is null) not_queued,
   count(*) filter(where x.entity<>'catalyst_events' and not sc_lab.drug_named(x.row_data->>'drug')) no_drug_name
  from sc_lab.existing_records() x
  left join lateral (select record_key from sc_lab.record_verification r where r.entity=x.entity and r.record_key=x.record_key limit 1) v on true
  left join sc_lab.candidate c on c.dedupe_key='record|'||x.entity||'|'||x.record_key
  left join lateral (select action from sc_lab.review_action r where r.candidate_id=c.id order by id desc limit 1) a on true
  group by x.entity) q);
end $$;
-- The signed-out calendar. Names and dates only, so the tables behind it can be closed.
create function public.sc_public_calendar(p_ticker text default null) returns jsonb
language plpgsql stable security definer set search_path=pg_catalog as $$
declare out jsonb := '{}'; r record; v jsonb;
begin
 for r in select * from (values
  ('events','pdufa_events',array['ticker','drug','indication','type','date','company_name','market_cap_tier','event_type']),
  ('catalysts','catalyst_events',array['ticker','company_name','event_type','event_date','event_description','source','market_cap_tier']),
  ('companies','biotech_universe',array['ticker','company_name','market_cap_tier','sic_description','exchange','active']),
  ('drugs','drug_assets',array['drug_name','brand_name','parent_ticker'])) t(name,tbl,cols) loop
  v := '[]';
  if to_regclass('public.'||r.tbl) is not null and (p_ticker is null or r.name in ('events','companies')) then
   execute format('select coalesce(jsonb_agg((select jsonb_object_agg(k,j->k) from unnest($1) k)),''[]'') from (select to_jsonb(x) j from public.%I x) q where $2 is null or j->>''ticker''=upper($2)',r.tbl) into v using r.cols,p_ticker;
  end if;
  out := out || jsonb_build_object(r.name,v);
 end loop;
 return out;
end $$;

revoke all on all tables in schema sc_lab from public;
revoke all on function sc_lab.drug_named(text), sc_lab.names_483(sc_lab.candidate,sc_lab.evidence), sc_lab.publish_crl(sc_lab.candidate,sc_lab.evidence), sc_lab.publish_record(sc_lab.candidate,sc_lab.evidence),
 sc_lab.record_key(jsonb), sc_lab.existing_records(), sc_lab.queue_existing_records() from public;
revoke all on function public.sc_my_access(), public.sc_has_access(), public.sc_crl_records(), public.sc_record_status(), public.sc_verification_coverage(), public.sc_public_calendar(text) from public, anon;
grant execute on function public.sc_my_access(), public.sc_crl_records(), public.sc_record_status(), public.sc_verification_coverage() to authenticated;
grant execute on function public.sc_has_access(), public.sc_public_calendar(text) to anon, authenticated;
grant execute on function sc_lab.queue_existing_records() to sc_worker;
commit;
