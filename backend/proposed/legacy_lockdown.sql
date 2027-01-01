-- PROPOSED, NOT A MIGRATION. Closes direct reads of paid tables with the public key.
-- It changes access to existing tables, so run it only after:
--   1. sql/compat_check.sql has recorded the current grants and policies;
--   2. 005 is applied and the matching pages are live (they use sc_public_calendar);
--   3. score-events, get-scanner-data, admin-api and stripe-webhook are confirmed to
--      use the service role, which skips these rules.
-- The local test suite runs every page with this file applied.
begin;
do $$ declare t text; begin
 foreach t in array array['pdufa_events','catalyst_events','biotech_universe','drug_assets','crl_events','insider_scores','insider_transactions'] loop
  if to_regclass('public.'||t) is null then raise notice 'skipped: % does not exist',t; continue; end if;
  execute format('alter table public.%I enable row level security',t);
  -- "restrictive" also applies on top of any older, wider policy.
  execute format('create policy sc_paid_only on public.%I as restrictive for select to anon, authenticated using ((select public.sc_has_access()))',t);
  execute format('create policy sc_paid_read on public.%I for select to authenticated using (true)',t);
  execute format('revoke insert, update, delete, truncate on public.%I from anon, authenticated',t);
 end loop;
end $$;
-- Nobody may mark their own account as paid or admin. No page writes to profiles.
revoke insert, update, delete, truncate on public.profiles from anon, authenticated;
commit;
-- Rollback: for each table
--   drop policy sc_paid_only on public.<table>; drop policy sc_paid_read on public.<table>;
--   then restore row level security and the grants recorded in step 1.
