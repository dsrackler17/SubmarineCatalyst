-- Rollback for 001-004. Closes every new path and keeps all history.
begin;
revoke execute on function public.sc_event_changes(timestamptz,int), public.sc_macro_series(text[],date,timestamptz), public.sc_report_issue(text,text),
 public.sc_review_queue(text,int), public.sc_review_decide(bigint,text,text,jsonb) from authenticated;
revoke usage on schema sc_lab from sc_worker;
commit;
