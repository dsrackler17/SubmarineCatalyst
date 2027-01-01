-- Read-only. Run against the real project before any migration. Reads the
-- catalogue only: no customer, payment or event rows.
begin read only;
\echo '1. Columns the migrations and pages need (missing = true blocks the named user)'
with need(t,c,used_by) as (values
 ('profiles','id','004_api'),('profiles','is_paid','004_api'),('profiles','is_admin','004_api'),
 ('pdufa_events','ticker','pages'),('pdufa_events','drug','pages'),('pdufa_events','indication','pages'),('pdufa_events','date','pages'),
 ('pdufa_events','type','pages'),('pdufa_events','event_type','pages'),('pdufa_events','poa','pages'),('pdufa_events','net_edge_score','pages'),
 ('pdufa_events','stn_score','pages'),('pdufa_events','runway_months','pages'),('pdufa_events','runway_trustworthy','pages'),
 ('pdufa_events','shelf_active','pages'),('pdufa_events','atm_active','pages'),('pdufa_events','company_name','proposed/legacy_lockdown'),('pdufa_events','market_cap_tier','proposed/legacy_lockdown'),
 ('catalyst_events','event_type','00_audit'),('catalyst_events','source','00_audit'),('track_record','scanner_poa','pages'),('track_record','pdufa_date','pages'),
 ('track_record','issued_at','provenance label; absent means every row stays Unverified'))
select t "table",c "column",used_by,x.data_type,(x.column_name is null) missing
from need left join information_schema.columns x on x.table_schema='public' and x.table_name=t and x.column_name=c order by 5 desc,1,2;
\echo '2. Probability columns: text or integer storage needs a cast decision'
select table_name,column_name,data_type from information_schema.columns where table_schema='public' and column_name ~ '(poa|probability)' order by 1,2;
\echo '3. Optional expiry columns on profiles'
select column_name from information_schema.columns where table_schema='public' and table_name='profiles' and column_name in ('paid_until','access_expires_at');
\echo '4. Who can read the event tables now'
select table_name,grantee,privilege_type from information_schema.role_table_grants where table_schema='public'
 and table_name in ('pdufa_events','catalyst_events','track_record','biotech_universe','drug_assets','profiles') and grantee in ('anon','authenticated') order by 1,2,3;
select c.relname,c.relrowsecurity rls_on,p.polname,p.polcmd,pg_get_expr(p.polqual,p.polrelid) using_expr
from pg_class c join pg_namespace n on n.oid=c.relnamespace left join pg_policy p on p.polrelid=c.oid
where n.nspname='public' and c.relname in ('pdufa_events','catalyst_events','track_record','biotech_universe','drug_assets','profiles') order by 1;
\echo '5. Backtest view definitions: do they recompute PoA?'
select viewname,definition from pg_views where schemaname='public' and viewname like 'v_backtest%';
\echo '6. Triggers and functions that write PoA (names only)'
select c.relname,t.tgname,p.proname from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace join pg_proc p on p.oid=t.tgfoid
where n.nspname='public' and not t.tgisinternal and c.relname in ('pdufa_events','track_record') order by 1,2;
\echo '7. Name clashes (must be empty)'
select nspname from pg_namespace where nspname='sc_lab';
select proname from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and proname like 'sc\_%';
\echo '8. Required roles and extensions'
select rolname from pg_roles where rolname in ('anon','authenticated','sc_worker');
select name,installed_version from pg_available_extensions where name='btree_gist';
commit;
