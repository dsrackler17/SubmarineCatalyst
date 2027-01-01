-- Rollback for 001-006. Closes every new path and keeps all history.
-- sc_my_access, sc_has_access and sc_public_calendar stay open: the market-data
-- function, the paid-only policies and the public calendar depend on them.
begin;
revoke execute on function public.sc_event_changes(timestamptz,int), public.sc_macro_series(text[],date,timestamptz), public.sc_report_issue(text,text),
 public.sc_review_queue(text,int), public.sc_review_decide(bigint,text,text,jsonb),
 public.sc_crl_records(), public.sc_record_status(), public.sc_verification_coverage(), public.sc_recovery_status(), public.sc_reviewed_dates(), public.sc_release_model(text,boolean,text) from authenticated;
revoke usage on schema sc_lab from sc_worker;
commit;
