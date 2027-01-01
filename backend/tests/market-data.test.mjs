import test from 'node:test';
import assert from 'node:assert/strict';
import { makeHandler } from '../functions/market-data/handler.mjs';

const SNAP = '/v2/snapshot/locale/us/markets/stocks/tickers?tickers=ZZTA,BRK.B';
function setup(level, env = {}) {
  const calls = []; let clock = 1e12;
  const h = makeHandler({ SUPABASE_URL: 'https://db.test', SUPABASE_ANON_KEY: 'anon', POLYGON_API_KEY: 'POLY-SECRET', FINNHUB_API_KEY: 'FIN-SECRET', SITE_ORIGINS: 'https://site.test', ...env }, async (url, o) => {
    calls.push({ url, o }); if (url.includes('/rpc/sc_my_access')) return new Response(JSON.stringify(level));
    return new Response('{"tickers":[]}');
  }, () => clock);
  const ask = (provider, path, { token = 'tok.en-1', origin, method = 'GET' } = {}) => h(new Request('https://fn.test/?' + new URLSearchParams({ provider, path }), { method, headers: { ...(token && { authorization: 'Bearer ' + token }), ...(origin && { origin }) } }));
  return { ask, calls, outside: () => calls.filter(c => !c.url.startsWith('https://db.test')), tick: ms => { clock += ms; } };
}
test('only subscribers reach a provider', async () => {
  for (const [level, want] of [['anonymous', 401], ['free', 403], ['expired', 403], ['paid', 200], ['admin', 200]]) {
    const s = setup(level); assert.equal((await s.ask('polygon', SNAP)).status, want, level); assert.equal(s.outside().length, want === 200 ? 1 : 0);
  }
  const s = setup('paid'); assert.equal((await s.ask('polygon', SNAP, { token: null })).status, 401); assert.equal(s.calls.length, 0);
});
test('only the listed requests pass', async () => {
  const s = setup('paid');
  for (const [p, path] of [['polygon', '/v2/last/trade/AAPL'], ['polygon', '//evil.test/'], ['polygon', '/v3/reference/tickers/A?x=1'], ['polygon', '/v3/reference/tickers/../../v1'], ['finnhub', SNAP], ['finnhub', '/api/v1/company-news?symbol=A&from=2026-01-01&to=2026-01-02&token=x'], ['other', SNAP], ['polygon', SNAP + '\n']]) assert.equal((await s.ask(p, path)).status, 400, path);
  assert.equal(s.calls.length, 0);
});
test('the key stays out of addresses, answers and errors', async () => {
  const s = setup('paid'), r = await s.ask('polygon', SNAP), x = s.outside()[0];
  assert.doesNotMatch(x.url, /SECRET/); assert.equal(x.o.headers.Authorization, 'Bearer POLY-SECRET'); assert.doesNotMatch(await r.text() + JSON.stringify([...r.headers]), /SECRET/);
  assert.equal((await setup('paid', { POLYGON_API_KEY: '' }).ask('polygon', SNAP)).status, 503);
});
test('cache, origins and method', async () => {
  const s = setup('paid'); await s.ask('polygon', SNAP); await s.ask('polygon', SNAP); assert.equal(s.outside().length, 1); s.tick(16_000); await s.ask('polygon', SNAP); assert.equal(s.outside().length, 2);
  assert.equal((await s.ask('polygon', SNAP, { origin: 'https://site.test' })).headers.get('access-control-allow-origin'), 'https://site.test');
  assert.equal((await s.ask('polygon', SNAP, { origin: 'https://evil.test' })).headers.get('access-control-allow-origin'), null);
  assert.equal((await s.ask('polygon', SNAP, { method: 'POST' })).status, 405);
});
test('a lapsed subscription is noticed within a minute, and use is capped', async () => {
  const s = setup('paid'); await s.ask('polygon', SNAP); const before = s.calls.length; s.tick(61_000); await s.ask('polygon', SNAP); assert.ok(s.calls.slice(before).some(c => /sc_my_access/.test(c.url)));
  let last; for (let i = 0; i < 1502; i++) last = await s.ask('polygon', SNAP); assert.equal(last.status, 429);
});
test('every request the pages make is on the list', async () => {
  const fs = await import('node:fs'), s = setup('paid'), day = '2026-01-02', seen = [];
  for (const f of ['calendar', 'dashboard', 'catalyst-detail', 'buyout-scanner']) for (const m of fs.readFileSync(new URL(`../../${f}.html`, import.meta.url), 'utf8').matchAll(/=\s*(["'])(\/(?:v2|v3|api\/v1)\/.*?);/g)) {
    const path = m[0].replace(/^=\s*/, '').replace(/;$/, '').split(/\s*\+\s*/).map(x => /^['"]/.test(x) ? x.slice(1, -1) : /^(ch\b|chunk\.)|ticker|tk|symbol/i.test(x) ? 'ZZTA' : day).join('');
    seen.push(path); assert.equal((await s.ask(path.startsWith('/api') ? 'finnhub' : 'polygon', path)).status, 200, f + ' ' + path);
  }
  assert.ok(seen.length >= 10, String(seen.length));
});
