// Invented provider answers for the demo, in the providers' own shape.
export function fakeProvider(url) {
  const u = new URL(url), p = u.pathname, day = n => new Date(Date.now() - n * 864e5);
  const bar = i => ({ t: +day(i), c: 20 + Math.sin(i) , h: 21.5, l: 18.5, o: 20, v: 1e6 });
  const snap = t => ({ ticker: t, todaysChangePerc: 1.5, lastTrade: { p: 20.5 }, prevDay: { c: 20.2 } });
  const known = t => t.startsWith('ZZT') || ['AAPL', 'REGN', 'BMY', 'GILD'].includes(t);
  let m, out = {};
  if (p.endsWith('/stocks/tickers')) out = { tickers: u.searchParams.get('tickers').split(',').filter(known).map(snap) };
  else if ((m = /tickers\/([^/]+)$/.exec(p)) && p.startsWith('/v2')) out = { ticker: snap(m[1]) };
  else if (/\/aggs\//.test(p)) out = { resultsCount: 30, results: Array.from({ length: 30 }, (_, i) => bar(30 - i)) };
  else if (/\/v3\/reference/.test(p)) out = { results: { market_cap: 4.1e8, weighted_shares_outstanding: 2e7 } };
  else if (/earnings$/.test(p)) out = { earningsCalendar: [{ symbol: 'ZZTA', date: u.searchParams.get('to'), hour: 'bmo', quarter: 1, year: 2027 }] };
  else if (/company-news$/.test(p)) out = [{ id: 1, headline: 'Sample headline: phase 3 met primary endpoint', summary: 'Invented.', datetime: Math.floor(+day(1) / 1000), source: 'Sample', url: 'https://example.org/n' }];
  return new Response(JSON.stringify(out), { status: 200 });
}
