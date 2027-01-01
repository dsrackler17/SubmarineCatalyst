-- LOCAL FIXTURE ONLY. A stand-in for the real project, inferred from what the
-- pages request. Invented issuers and values. Grants and policies are the
-- permissive case the pages are written for; the real ones are unknown.
begin;
do $$ begin
 if not exists(select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
 if not exists(select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if;
end $$;
create schema auth;
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
grant usage on schema auth, public to anon, authenticated;
grant execute on function auth.uid() to anon, authenticated;
create table public.profiles(id uuid primary key, email text, is_paid boolean default false, is_admin boolean default false, paid_until timestamptz);
alter table public.profiles enable row level security;
create policy own on public.profiles for select to authenticated using (id=auth.uid());
grant select on public.profiles to authenticated;
insert into public.profiles values
 ('00000000-0000-4000-8000-000000000001','paid@example.test',true,false,null),
 ('00000000-0000-4000-8000-000000000002','expired@example.test',true,false,now()-interval '1 day'),
 ('00000000-0000-4000-8000-000000000003','free@example.test',false,false,null),
 ('00000000-0000-4000-8000-000000000004','admin@example.test',true,true,null);

create table public.pdufa_events(id bigint generated always as identity primary key, ticker text, drug text, indication text, type text, event_type text, date text,
 company_name text, market_cap_tier text, source text, grade text, poa numeric, score numeric, net_edge_score numeric, flags jsonb, notes text, sell_news_risk text, dilution_risk text,
 atm_active boolean, shelf_active boolean, partnership_detected boolean, estimated_market_cap numeric, tam_ratio numeric, formulation_class text, cmc_score numeric,
 clinical_poa numeric, operational_poa numeric, cmc_haircut_pct numeric, runway_trustworthy boolean, runway_months numeric, revenue_m numeric, rsi_14d numeric, price_change_30d numeric, price_change_90d numeric,
 volume_climax_flag boolean, analyst_target_avg numeric, analyst_target_proximity_pct numeric, analyst_recommendation_mean numeric, pdufa_is_friday_pm boolean, is_nce boolean,
 is_505b2 boolean, first_time_approver boolean, cmo_audit_flag boolean, stn_score numeric, move_score numeric, stn_flags jsonb, move_flags jsonb, innovation_score numeric,
 is_first_in_class boolean, tam_expansion_pct numeric, buyout_score numeric, buyout_risk text, insider_signal text, ticker_role text, primary_ticker text, scored_at timestamptz, updated_at timestamptz);
-- Dates move with the clock so the demo always has upcoming events.
insert into public.pdufa_events(ticker,drug,indication,type,event_type,date,company_name,market_cap_tier,source,grade,poa,score,net_edge_score,flags,sell_news_risk,dilution_risk,atm_active,shelf_active,runway_trustworthy,runway_months,stn_score,move_score,innovation_score,cmc_score,cmc_haircut_pct,clinical_poa,operational_poa,estimated_market_cap,buyout_score,scored_at,updated_at) values
 ('ZZTA','Fixture Alpha (sample)','Sample Indication A','NDA','PDUFA',(current_date+20)::text,'Sample Issuer A','SMALL','fixture','STRONG',77.5,64,70.2,'["Fixture flag"]','MODERATE','LOW',false,false,true,18,40,30,62,10,3,80,77.5,450000000,55,now()-interval '2 days',now()-interval '2 days'),
 ('ZZTA','Fixture Alpha Two (sample)','Sample Indication B','sNDA','PDUFA',(current_date+20)::text,'Sample Issuer A','SMALL','fixture','WATCH',60,50,51,null,null,'LOW',false,false,true,18,null,null,null,null,null,null,null,450000000,55,now()-interval '2 days',now()-interval '2 days'),
 ('ZZTB','Fixture Beta (sample)',null,'BLA','PDUFA',(current_date+41)::text,'Sample Issuer B','SMALL','fixture',null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,now()-interval '9 days'),
 ('ZZTC','Fixture Gamma (sample)','Sample Indication C','NDA Resubmission','PDUFA',(current_date+5)::text,'Sample Issuer C','MID','fixture','WEAK',0,0,0,'[]','HIGH','EXTREME',true,true,false,0,0,0,0,0,0,0,0,2500000000,0,now()-interval '1 day',now()-interval '1 day'),
 ('ZZTD','Fixture Delta (sample)','Sample Indication D','BLA','PDUFA',(current_date+70)::text,'Sample Issuer D','LARGE','fixture','WATCH',0.85,55,55,null,'LOW',null,null,true,null,30,20,null,12,null,null,null,null,90000000000,null,now()-interval '3 days',now()-interval '3 days'),
 ('ZZTE','Fixture Epsilon (sample)','Sample Indication E','NDA','PDUFA','Q3 '||extract(year from current_date+200)::text,'Sample Issuer E','SMALL',null,'ELITE',78,80,82,null,'VERY LOW','MINIMAL',false,true,true,40,12,20,80,null,null,null,null,1200000000,71,now()-interval '3 days',now()-interval '3 days');
create table public.catalyst_events(id bigint generated always as identity primary key, ticker text, company_name text, drug_name text, drug text, indication text, event_type text, date text, event_date text, title text, description text, event_description text, behavioral_pattern text, flags jsonb, market_cap_tier text, source text, source_url text, status text, relevance_score numeric, created_at timestamptz default now(), updated_at timestamptz);
insert into public.catalyst_events(ticker,company_name,drug_name,indication,event_type,date,event_date,title,source,source_url) values
 ('ZZTB','Sample Issuer B','Fixture Beta (sample)','Sample Indication B','primary_completion',to_char(current_date+60,'YYYY-MM'),to_char(current_date+60,'YYYY-MM'),'Sample primary completion','clinicaltrials.gov','https://example.org/fixture'),
 ('ZZTC',null,null,null,'conference',(current_date+12)::text,(current_date+12)::text,'Sample conference',null,null);
create table public.biotech_universe(ticker text primary key, company_name text, market_cap_tier text, active boolean default true, is_acquired boolean default false, estimated_market_cap numeric, tam_ratio numeric, drug_tam_billions numeric, buyout_score numeric, buyout_risk text, buyout_flags jsonb, revenue_m numeric, approved_drug text, approved_indication text, last_approval_date date, months_since_approval numeric, acquirer_urgency_top text, partner_name text, has_partnership boolean, buyout_timeline text, buyout_timeline_months numeric, buyout_probability_pct numeric, news_items jsonb, cmc_risk text, dilution_risk text, insider_signal text, runway_months numeric, price_change_30d numeric, short_interest numeric, chart_pattern text, current_price numeric, ct_nct_id text, ct_enrollment int, ct_sites int, cash_on_hand numeric, rsi_14d numeric, insider_cluster_score numeric, insider_cluster_count int, insider_cluster_total_usd numeric, patent_cliff_fit_score numeric, sic_description text, exchange text, has_approved_drug boolean, banker_hire_date date, banker_hire_advisors jsonb, insider_cluster_last_buy date, options_call_put_ratio numeric, options_unusual_detail text, patent_cliff_acquirers jsonb, patent_cliff_summary text, options_unusual_score numeric, banker_hire_active boolean);
insert into public.biotech_universe(ticker,company_name,market_cap_tier,estimated_market_cap,buyout_score,buyout_risk,approved_drug,last_approval_date) values
 ('ZZTA','Sample Issuer A','SMALL',450000000,55,'MODERATE',null,null),('ZZTF','Sample Issuer F',null,null,null,null,'Fixture Zeta (sample)',current_date-30),('ZZTG','Sample Issuer G','MID',3000000000,0,'LOW',null,null);
create table public.drug_assets(id bigint generated always as identity primary key, drug_name text, brand_name text, parent_ticker text, affected_tickers jsonb, pdufa_date text, indication text, fda_status text, licensee_tickers jsonb, partner_ticker text, royalty_tickers jsonb);
insert into public.drug_assets(drug_name,brand_name,parent_ticker,pdufa_date) values ('fixture alpha','ALPHAMOCK','ZZTA',(current_date+20)::text),('fixture alpha two',null,'ZZTA',(current_date+20)::text);
create table public.track_record(id bigint generated always as identity primary key, ticker text, drug text, pdufa_date date, scanner_poa numeric, scanner_grade text, scanner_call text, scanner_stn_risk text, actual_result text, return_pct numeric, call_correct boolean, trade_type text, issued_at timestamptz, record_kind text, created_at timestamptz default now());
insert into public.track_record(ticker,drug,pdufa_date,scanner_poa,scanner_grade,scanner_call,scanner_stn_risk,actual_result,return_pct,call_correct,trade_type,issued_at,record_kind) values
 ('ZZT1','Sample one','2026-03-10',80,'STRONG','APPROVE','LOW','APPROVED',5,true,'LONG','2026-02-01Z',null),
 ('ZZT2','Sample two','2026-04-10',72,'STRONG','APPROVE','HIGH','CRL',-40,false,'LONG','2026-04-12Z',null),
 ('ZZT3','Sample three','2026-05-10',0,'WEAK','CRL',null,'CRL',0,true,'SHORT',null,null),
 ('ZZT4','Sample four','2026-06-10',66,'WATCH','APPROVE','MODERATE','APPROVED',null,true,'LONG',null,'reconstructed');
create table public.backtest_events(id bigint generated always as identity primary key, ticker text, drug_name text, indication text, application_type text, decision_date date, scanner_poa numeric, scanner_call text, outcome text, poa_correct boolean, return_pct numeric);
insert into public.backtest_events(ticker,drug_name,indication,application_type,decision_date,scanner_poa,scanner_call,outcome,poa_correct) values
 ('ZZT5','Sample five','Sample','NDA','2024-05-01',84,'APPROVE','APPROVED',true),('PRIVATE','Sample six','Sample','BLA','2024-08-01',55,'WATCH','CRL',null);
create view public.v_backtest_public_rows as select * from public.backtest_events;
create view public.v_backtest_summary as select count(*) total_events,count(*) filter(where scanner_call<>'WATCH') total_calls_made,count(*) filter(where poa_correct) calls_correct,100.0 binary_accuracy_pct,count(*) filter(where scanner_call='APPROVE') approvals_called,0 crls_called,count(*) filter(where scanner_call='WATCH') total_watch,min(decision_date) window_start,max(decision_date) window_end from public.backtest_events;
create view public.v_backtest_calibration as select '80-89' bucket,2 bucket_order,1 n,1 approved_count union all select '<30',6,0,0;
-- Scraped page text in place of a drug name, as seen on the live site.
insert into public.pdufa_events(ticker,drug,indication,type,event_type,date,source,grade,poa) values ('ZZTY','Forward-Looking Statements','Infectious','PDUFA','PDUFA',(current_date+50)::text,'fixture','WATCH',50);
-- Markup in every text field. It must show as text on every page.
insert into public.pdufa_events(ticker,drug,indication,type,event_type,date,company_name,market_cap_tier,source,grade,poa,cmo_audit_flag)
 select 'ZZTX','<b class="xss">D</b>','<b class="xss">I</b>','NDA','PDUFA',(current_date+40)::text,'<b class="xss">C</b>','SMALL','fixture','WATCH',55,true;
insert into public.biotech_universe(ticker,company_name,market_cap_tier,estimated_market_cap,buyout_score,buyout_risk,approved_drug,last_approval_date) values ('ZZTX','<b class="xss">C</b>','SMALL',300000000,50,'MODERATE','<b class="xss">A</b>',current_date-60);
create table public.insider_scores(ticker text primary key, conviction_level text, conviction_score numeric, pdufa_date text, shelf_active boolean, atm_active boolean, poa numeric, grade text, net_value_90d numeric, total_bought_value_90d numeric, total_sold_value_90d numeric, unique_buyers_90d int, unique_sellers_90d int, is_cluster_buy boolean, cluster_insiders int, top_buyers jsonb, top_sellers jsonb);
insert into public.insider_scores(ticker,conviction_level,conviction_score,pdufa_date,poa,net_value_90d,total_bought_value_90d,total_sold_value_90d,unique_buyers_90d,unique_sellers_90d) values ('ZZTA','HIGH',70,(current_date+20)::text,77.5,120000,120000,0,2,0),('ZZTB',null,null,null,null,null,null,null,null,null);
create table public.insider_transactions(ticker text, insider_name text, transaction_date date, transaction_code text, share_change numeric, transaction_price numeric, total_value numeric);
insert into public.insider_transactions values ('ZZTA','Sample Insider',current_date-10,'P',1000,120,120000),('ZZTA','Sample Insider Two',current_date-12,'S',null,null,null);
create table public.crl_events(ticker text, company_name text, drug text, indication text, crl_date text, crl_type text, crl_type_category text, crl_number int, crl_details text, runway_months numeric, shelf_active boolean, atm_active boolean, estimated_market_cap numeric, revenue_m numeric, cash_m numeric, resub_status text, resub_pdufa text, fda_meeting text, notes text, cmo_audit_flag boolean, is_active boolean, resolution text, resolution_date date);
insert into public.crl_events(ticker,company_name,drug,crl_date,crl_type,crl_type_category,runway_months,estimated_market_cap,is_active,resolution,resolution_date) values ('ZZTK','Sample Issuer K','Sample K',(current_date-90)::text,'CMC','CMC',0,300000000,true,null,null),('ZZTL','Sample Issuer L','Sample L',null,null,null,null,null,true,null,null),('ZZTM','Sample Issuer M','Sample M',(current_date-500)::text,'EFFICACY','CLINICAL',null,null,false,'WITHDRAWN',current_date-20);
create table public.ai_research_usage(user_id uuid, created_at timestamptz);
insert into public.crl_events(ticker,company_name,drug,indication,crl_date,crl_type,crl_type_category,crl_details,cmo_audit_flag,is_active) values ('ZZTX','<b class="xss">C</b>','<b class="xss">D</b>','<b class="xss">I</b>',(current_date-30)::text,'CMC','CMC','<b class="xss">T</b>',true,true);
insert into public.insider_scores(ticker,conviction_level,conviction_score) values ('ZZTX','<b class="xss">L</b>',10);
grant select on public.insider_scores,public.insider_transactions,public.crl_events,public.ai_research_usage,public.pdufa_events,public.catalyst_events,public.biotech_universe,public.drug_assets,public.track_record,public.backtest_events,public.v_backtest_public_rows,public.v_backtest_summary,public.v_backtest_calibration to anon,authenticated;
commit;
