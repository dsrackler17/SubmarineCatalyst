-- PROPOSED, NOT A MIGRATION. This changes access to an existing table. Do not run
-- it until sql/compat_check.sql shows the current grants and policies, and the
-- score-events, get-scanner-data and admin-api functions are confirmed to use a
-- service role. Rehearse on a branch database.
--
-- Why: several pages ask pdufa_events for paid columns with the publishable key,
-- and hide them in the page. Whether the database already refuses them is unknown.
begin;
revoke select on public.pdufa_events from anon, authenticated;
grant select(ticker,drug,indication,type,date,company_name,market_cap_tier,event_type) on public.pdufa_events to anon, authenticated;
create function public.sc_paid_events(p_ticker text default null) returns setof public.pdufa_events
language plpgsql stable security definer set search_path=pg_catalog as $$
begin
 perform sc_lab.require_paid();
 return query select * from public.pdufa_events where p_ticker is null or ticker=upper(p_ticker) order by date;
end $$;
revoke all on function public.sc_paid_events(text) from public, anon;
grant execute on function public.sc_paid_events(text) to authenticated;
commit;
-- Rollback:
-- begin; drop function public.sc_paid_events(text);
-- grant select on public.pdufa_events to anon, authenticated;  -- or the grants recorded beforehand
-- commit;
