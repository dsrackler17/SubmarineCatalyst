-- Reopens the paths closed by disable.sql.
begin;
grant usage on schema sc_lab to sc_worker;
grant execute on function public.sc_event_changes(timestamptz,int), public.sc_macro_series(text[],date,timestamptz), public.sc_report_issue(text,text),
 public.sc_review_queue(text,int), public.sc_review_decide(bigint,text,text,jsonb),
 public.sc_crl_records(), public.sc_record_status(), public.sc_verification_coverage(), public.sc_recovery_status(), public.sc_reviewed_dates(), public.sc_release_model(text,boolean,text) to authenticated;
commit;
