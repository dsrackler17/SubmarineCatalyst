-- 002 · Stable identities. Keys are opaque and never reused. Tickers, names and
-- rights are dated facts about them. Additive.
begin;
create extension if not exists btree_gist;
create table sc_lab.issuer(issuer_key text primary key check(issuer_key ~ '^iss_[a-z0-9_]+$'), cik text unique check(cik ~ '^[0-9]{10}$'), created_at timestamptz not null default now());
create table sc_lab.asset(asset_key text primary key check(asset_key ~ '^ast_[a-z0-9_]+$'), created_at timestamptz not null default now());
create table sc_lab.indication(indication_key text primary key check(indication_key ~ '^ind_[a-z0-9_]+$'), name text not null, created_at timestamptz not null default now());

-- A ticker may be reused by another issuer later, never at the same time on one exchange.
create table sc_lab.issuer_alias(
 issuer_key text not null references sc_lab.issuer, kind text not null check(kind in ('ticker','name','former_name')),
 alias text not null, exchange text not null default 'US', valid daterange not null check(not isempty(valid)),
 evidence_id bigint not null references sc_lab.evidence,
 primary key(issuer_key,kind,alias,exchange,valid),
 exclude using gist(alias with =, exchange with =, valid with &&) where (kind='ticker'));
create table sc_lab.asset_alias(
 asset_key text not null references sc_lab.asset, kind text not null check(kind in ('generic','brand','code')),
 alias text not null, valid daterange not null default '[,)', evidence_id bigint not null references sc_lab.evidence,
 primary key(asset_key,kind,alias));
-- Several companies can hold rights to one asset, each for a territory and a time.
create table sc_lab.asset_right(
 asset_key text not null references sc_lab.asset, issuer_key text not null references sc_lab.issuer,
 role text not null check(role in ('sponsor','owner','licensee','royalty','marketing','co_developer')),
 territory text not null, valid daterange not null check(not isempty(valid)),
 evidence_id bigint not null references sc_lab.evidence,
 primary key(asset_key,issuer_key,role,territory,valid));
-- NDA/BLA number, or the supplement within it. An original and its supplements never merge.
create table sc_lab.application(
 application_key text primary key, asset_key text not null references sc_lab.asset,
 agency text not null, number text not null, kind text not null check(kind in ('original','supplement')),
 supplement text, sponsor_key text references sc_lab.issuer, evidence_id bigint not null references sc_lab.evidence,
 check((kind='supplement') = (supplement is not null)), unique nulls not distinct (agency,number,supplement));
-- One review cycle per submission or resubmission, per indication.
create table sc_lab.review_cycle(
 application_key text not null references sc_lab.application, indication_key text not null references sc_lab.indication,
 cycle smallint not null check(cycle>=1), submission_class text check(submission_class in ('original','class_1','class_2','supplement')),
 submitted date, evidence_id bigint not null references sc_lab.evidence,
 primary key(application_key,indication_key,cycle));

do $$ declare t text; begin
 foreach t in array array['issuer','asset','indication','issuer_alias','asset_alias','asset_right','application','review_cycle'] loop
  execute format('alter table sc_lab.%I enable row level security',t);
  execute format('create trigger sc_keep before delete or truncate on sc_lab.%I for each statement execute function sc_lab.immutable()',t);
 end loop;
end $$;
-- Alias end dates may be closed. Nothing else about an alias may change.
create function sc_lab.close_only() returns trigger language plpgsql set search_path=pg_catalog as $$
begin
 if (to_jsonb(new)-'valid') is distinct from (to_jsonb(old)-'valid') or lower(new.valid) is distinct from lower(old.valid)
  or not upper_inf(old.valid) then raise exception 'Only an open end date may be closed'; end if;
 return new;
end $$;
do $$ declare t text; begin
 foreach t in array array['issuer_alias','asset_alias','asset_right'] loop
  execute format('create trigger close_only before update on sc_lab.%I for each row execute function sc_lab.close_only()',t);
 end loop;
 foreach t in array array['issuer','asset','indication','application','review_cycle'] loop
  execute format('create trigger sc_freeze before update on sc_lab.%I for each row execute function sc_lab.immutable()',t);
 end loop;
end $$;
create function sc_lab.issuer_for_ticker(p_ticker text, p_on date, p_exchange text default 'US') returns text
language sql stable set search_path=pg_catalog as $$
 select issuer_key from sc_lab.issuer_alias where kind='ticker' and alias=upper(trim(p_ticker)) and exchange=p_exchange and valid @> p_on
$$;
revoke all on all tables in schema sc_lab from public;
revoke all on all functions in schema sc_lab from public;
commit;
