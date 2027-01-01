'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const ROOT = path.resolve(__dirname, '../..'), C = require(ROOT + '/js/sc-contract.js'), M = require(ROOT + '/js/macro-data.js');
const pages = fs.readdirSync(ROOT).filter(f => f.endsWith('.html')), read = f => fs.readFileSync(path.join(ROOT, f), 'utf8');

test('missing and invalid numbers are never zero', () => {
  for (const v of [null, '', true, 'N/A', undefined, Infinity, '  ', NaN, [], {}, '0x10', '1,000']) assert.equal(C.number(v), null, String(v));
  for (const v of [0, '0', '0.0', -0.5]) assert.equal(C.number(v), Number(v));
});
test('probability scale comes from the source, not the value', () => {
  assert.deepEqual(C.probability('77.5', 'percent'), { fraction: .775, percent: 77.5, quality: 'ok' });
  assert.equal(C.probability(.81, 'fraction').percent, 81);
  assert.equal(C.probability(0, 'percent').percent, 0);
  for (const [v, s, q] of [[.85, 'percent', 'unit_conflict'], [85, 'fraction', 'out_of_range'], [101, 'percent', 'out_of_range'], [50, undefined, 'undeclared_scale'], ['', 'percent', 'missing'], ['x', 'percent', 'invalid']]) {
    const p = C.probability(v, s); assert.equal(p.quality, q); assert.equal(p.percent, null);
  }
});
test('75, 77.5 and 78 pass through untouched', () => {
  for (const v of [75, 77.5, 78]) { const e = C.event({ poa: v, indication: 'X' }, 'scanner_api'); assert.equal(e.poa, v); assert.equal(e.poa_raw, v); assert.equal(e.indication, 'X'); }
});
test('event keeps the input, unknowns and explicit false', () => {
  const row = Object.freeze({ ticker: 'A', poa: 0, runway_trustworthy: null, atm_active: false, net_edge_score: 0, grade: 'UNKNOWN', stn_score: '' });
  const e = C.event(row, 'pdufa_events');
  assert.deepEqual([e.poa, e.runway_trustworthy, e.atm_active, e.net_edge_score, e.grade, e.stn_score, e.indication, e.poa_kind], [0, null, false, 0, null, null, null, 'heuristic']);
  assert.equal(C.event({ poa: 50 }, 'mystery').poa, null);
});
test('windows stay windows', () => {
  assert.deepEqual(C.when({ date: 'Q3 2026' }), { precision: 'window', from: '2026-07-01', to: '2026-09-30', label: 'Q3 2026' });
  assert.equal(C.when({ date: '2026-02-30' }).precision, 'unknown');
  assert.equal(C.countdown(C.event({ date: '2026-10' }, 'pdufa_events'), '2026-09-20').text, 'window');
  assert.equal(C.countdown(C.event({ date: null }, 'pdufa_events'), '2026-09-20').text, 'Unavailable');
  assert.equal(C.daysUntil('2026-03-09', '2026-03-08'), 1);
});
test('unknowns sort last both ways and leave averages', () => {
  const r = [{ v: null }, { v: 0 }, { v: 9 }];
  assert.deepEqual([...r].sort(C.by('v')).map(x => x.v), [0, 9, null]); assert.deepEqual([...r].sort(C.by('v', 'desc')).map(x => x.v), [9, 0, null]);
  assert.deepEqual(C.mean(r, 'v'), { value: 4.5, n: 2, of: 3 }); assert.equal(C.mean([{ v: null }], 'v').value, null);
});
test('display: zero, unknown and markup', () => {
  assert.deepEqual([C.pct(0), C.pct(null), C.yesNo(null), C.yesNo(false), C.money(null), C.money(0), C.esc('<b a="1">')], ['0.0%', 'Unavailable', 'Unavailable', 'No', 'Unavailable', '$0', '&lt;b a=&quot;1&quot;&gt;']);
});
test('track record needs an issue time before the decision', () => {
  const p = (o) => C.provenance({ pdufa_date: '2026-04-10', ...o });
  assert.deepEqual([p({}), p({ issued_at: '2026-04-01Z' }), p({ issued_at: '2026-04-10T01:00Z' }), p({ issued_at: '2026-04-12Z' }), p({ record_kind: 'reconstructed', issued_at: '2026-04-01Z' }), p({ created_at: '2026-01-01Z' })], ['unverified', 'live', 'after_decision', 'after_decision', 'reconstructed', 'unverified']);
});

test('parity: no page ever loaded the old rewrite script, so removing it changes nothing', () => {
  for (const f of pages) assert.doesNotMatch(read(f), /sc-data-fix|SC_patchAll|patchEvent|apply_sc_patches|05_catalyst_detail/, f);
  assert.equal(fs.existsSync(ROOT + '/js/sc-data-fix.js'), false);
});
test('the old script did rewrite values, so it must not return', () => {
  const ctx = { console: { log() {}, warn() {}, error() {} }, setTimeout() {}, setInterval() {}, document: { addEventListener() {}, readyState: 'loading', querySelectorAll: () => [] } }; ctx.window = ctx; ctx.addEventListener = () => {};
  vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'backend/legacy/sc-data-fix.js'), 'utf8'), ctx);
  ctx.SCANNER_DATA = [{ ticker: 'ZZTA', drug: 'x', indication: 'Multiple Sclerosis', poa: 77.5 }];
  ctx.SC_patchAll();
  const r = ctx.SCANNER_DATA[0]; assert.equal(r.indication, 'Neurology'); assert.notEqual(r.poa, 77.5);
});
test('pages hold no override tables and no default probabilities', () => {
  for (const f of ['dashboard', 'calendar', 'catalyst-detail', 'scanner', 'compare', 'buyout-scanner', 'options', 'insider-conviction', 'crl-recovery', 'pipeline-concentration']) {
    const t = read(f + '.html');
    assert.match(t, /sc-contract\.js/, f); assert.doesNotMatch(t, /MANUAL_STN_OVERRIDES|function deriveStnScore|function computeNetEdge|function normalizeInnovation|poa\s*\|\|\s*0|poa\s*\|\|\s*\d/, f);
  }
});
test('no service credential reaches the browser', () => {
  for (const f of [...pages, ...fs.readdirSync(ROOT + '/js').map(x => 'js/' + x)]) {
    const t = read(f); assert.doesNotMatch(t, /sb_secret_|sk_live_|sk_test_|EIA_API_KEY|FRED_API_KEY|SUPABASE_SERVICE/, f);
    for (const m of t.matchAll(/eyJ[\w-]+\.(eyJ[\w-]+)\.[\w-]+/g)) assert.notEqual(JSON.parse(Buffer.from(m[1], 'base64url')).role, 'service_role', f);
  }
});
test('served files hold no provider key, provider address or private email', () => {
  const ignore = read('.assetsignore').split('\n'), served = [...pages, ...fs.readdirSync(ROOT + '/js').map(x => 'js/' + x)].filter(f => !ignore.includes(f));
  for (const f of served) assert.doesNotMatch(read(f), /api\.polygon\.io|finnhub\.io\/api|polygonApiKey|finnhubApiKey|apiKey=|adminEmails/, f);
  assert.ok(!served.includes('login-debug.html'));
});
test('no promise of returns and no personal advice', () => {
  const bad = /conviction siz|best risk\/reward|optimal (setup|entry|window|risk)|exit liquidity|easy money|skip or play|avoid the trade|strong buy|clearest sell|size accordingly|massive upside|take profits before|make you money|(?<!not |n't |cannot )guaranteed? (returns?|profits?|gains?)|real edge|edge lives/i;
  for (const f of pages) assert.doesNotMatch(read(f), bad, f);
  assert.match(read('pipeline-concentration.html'), /not a recommendation for any company/); assert.match(read('options.html'), /Long Call|Straddle|Spread/i);
});
test('a Form 483 claim is withheld until it has a source', () => {
  const e = C.event({ ticker: 'A', drug: 'd', cmo_audit_flag: true, cmo_audit_status: 'Warning Letter' }, 'pdufa_events');
  assert.equal(e.cmo_audit_flag, null); assert.equal(e.cmo_audit_status, null); assert.equal(e._quality.cmo_audit_flag, 'unverified_claim');
  assert.deepEqual(C.event({ flags: ['🚨 Form 483 at CMO', 'Low cash'] }, 'pdufa_events').flags, ['Low cash']);
  assert.equal(C.event({ cmo_audit_flag: false }, 'pdufa_events').cmo_audit_flag, false);
  assert.doesNotMatch(read('crl-recovery.html'), /MANUAL_CRL_SEEDS|GRCE/);
});
test('a paying user keeps access when is_admin cannot be read', async () => {
  const run = async (row, adminReadable) => {
    const sb = { from: () => { let cols; const q = { select: c => { cols = c; return q; }, eq: () => q, single: async () => !adminReadable && /is_admin/.test(cols) ? { data: null, error: { message: 'no column' } } : { data: row, error: null } }; return q; } };
    const ctx = { supabase: { createClient: () => sb }, console: { warn() {}, error() {} }, setTimeout, window: { location: {} } };
    vm.runInNewContext(read('js/config.js') + ';globalThis.out = scGetProfile("u");', ctx); return (await ctx.out).is_paid;
  };
  assert.deepEqual([await run({ is_paid: true }, false), await run({ is_paid: false }, false), await run({ is_paid: false, is_admin: true }, true), await run({ is_paid: false, is_admin: false }, true)], [true, false, true, false]);
});
test('an approved date replaces a stored one only on one exact match', async () => {
  const go = async (dates, row) => {
    const w = { SC_CONTRACT: C, SC_FLAGS: { verification: true } };
    vm.runInNewContext(read('js/sc-verify.js'), { window: w, getSupabase: () => ({ rpc: async n => ({ data: n === 'sc_reviewed_dates' ? dates : { records: {}, form_483: [] } }) }) });
    await w.SC_VERIFY.load(); const r = C.event({ ticker: 'T', drug: 'Alpha', type: 'PDUFA', date: '2026-03-01', ...row }, 'pdufa_events'); w.SC_VERIFY.apply([r]); return [r.date_label, r.date, /was 2026-03-01/.test(w.SC_VERIFY.badge(r))];
  };
  const d = { event_type: 'pdufa', from: '2026-06-01', to: null, tickers: ['T'], names: ['alpha', 'alphanib'], url: 'https://x' }, same = ['2026-03-01', '2026-03-01', false];
  assert.deepEqual(await go([d]), ['2026-06-01', '2026-06-01', true]); assert.deepEqual(await go([d], { type: 'NDA Resubmission' }), ['2026-06-01', '2026-06-01', true]);
  assert.deepEqual(await go([{ ...d, to: '2026-06-30' }]), ['2026-06-01 to 2026-06-30', null, true]);
  for (const [x, row] of [[[d, d]], [[{ ...d, tickers: ['U'] }]], [[{ ...d, tickers: null }]], [[{ ...d, names: ['beta'] }]], [[{ ...d, event_type: 'readout' }]], [[d], { type: 'CONFERENCE' }], [[]], [[{ ...d, from: '2026-03-01', to: null }]], [[{ ...d, from: 'soon' }]]]) assert.deepEqual(await go(x, row), same);
});
test('no recovery score is made from judgment weights, and an estimate needs a released model', () => {
  const s = read('crl-recovery.html'); assert.doesNotMatch(s, /score \+=|scoreCRL|recovery_score|30 pts/);
  const pick = n => s.slice(s.indexOf('function ' + n + '('), s.indexOf('\n}', s.indexOf('function ' + n + '(')) + 2);
  const est = (E, d) => vm.runInNewContext('var ESTIMATES=' + JSON.stringify(E) + ';' + pick('estimate') + ';estimate(' + JSON.stringify(d) + ')', {}), d = { application_number: 'NDA1' }, e = { NDA1: { probability: 0.4, low: 0.3, high: 0.5 } };
  assert.equal(est({ status: 'published', estimates: e }, d), '30%–50%');
  for (const [E, x] of [[{ status: 'insufficient_data', estimates: e }, d], [{ status: 'published', estimates: {} }, d], [{ status: 'published', estimates: e }, {}], [{ status: 'published', estimates: { NDA1: { probability: 0.4, low: null, high: 0.5 } } }, d]]) assert.equal(est(E, x), 'Insufficient data');
});
test('both GitHub deploys leave out the same files', () => {
  const a = read('.assetsignore').split('\n').filter(x => x && !/^[#.]/.test(x) && x !== '_config.yml').sort();
  const b = read('_config.yml').split('\n').filter(x => /^ {2}- /.test(x)).map(x => x.slice(4)).sort();
  assert.ok(a.includes('backend')); assert.deepEqual(a, b); assert.ok(!fs.existsSync(ROOT + '/.nojekyll'));
});
test('customer pages use the support address', () => {
  for (const f of fs.readdirSync(ROOT).filter(f => f.endsWith('.html')).concat(fs.readdirSync(ROOT + '/js').map(f => 'js/' + f))) assert.doesNotMatch(read(f), /@gmail\.com/, f);
});
test('macro calculations keep gaps and never fill them', () => {
  const g = M.build('ust-slope', data({ 'ust.10y': s([['2026-01-02', 4.2], ['2026-01-05', null], ['2026-01-06', 4]]), 'ust.2y': s([['2026-01-02', 3.5], ['2026-01-05', 3.5], ['2026-01-06', 4.5]]) }));
  assert.deepEqual(g.points.map(p => [p[0], +p[1].toFixed(2)]), [['2026-01-02', 0.7], ['2026-01-06', -0.5]]); assert.equal(g.missing, 1);
  const k = 'cftc.futonly.067651.', n = M.build('wti-positioning', data({ [k + 'm_money_positions_long_all']: s([['2026-01-06', 10], ['2026-01-13', 10]]), [k + 'm_money_positions_short_all']: s([['2026-01-06', 30], ['2026-01-13', 5]]), [k + 'open_interest_all']: s([['2026-01-06', 200], ['2026-01-13', 0]]) }));
  assert.deepEqual(n.points, [['2026-01-06', -10]]);
  const c = M.build('cpi', data({ 'bls.CUUR0000SA0': s([['2025-09-01', 100], ['2025-10-01', null], ['2026-09-01', 103], ['2026-10-01', 104], ['2026-12-01', 105]]) }));
  assert.deepEqual(c.points.map(p => [p[0], p[1] === null ? null : +p[1].toFixed(1)]), [['2026-09-01', 3], ['2026-10-01', null]]);
  for (const id of Object.keys(M.ITEMS)) { assert.ok(fs.existsSync(ROOT + M.href(id).split('?')[0]), id); assert.ok(M.steps(M.ITEMS[id].every), id); }
});
test('new pages are off by default', () => {
  const ctx = { window: {}, document: { querySelector: () => null, getElementById: () => null } }; vm.runInNewContext(read('js/sc-flags.js'), ctx);
  assert.deepEqual({ ...ctx.window.SC_FLAGS }, { macro: false, changes: false, review: false, verification: false });
});

const data = (o) => ({ series: o, health: {} }), s = (points, source = 'x') => ({ points, source, units: 'u', url: 'https://x', retrieved_at: '2026-01-01' });
test('crosses use matched dates and the right direction', () => {
  const b = M.build('eurusd', data({ 'boc.FXEURCAD': s([['2026-01-02', 1.5], ['2026-01-05', 1.6]]), 'boc.FXUSDCAD': s([['2026-01-02', 1.25], ['2026-01-06', 1.3]]) }));
  assert.deepEqual([b.points, b.offered, b.missing], [[['2026-01-02', 1.2]], 3, 2]);
  const j = M.build('usdjpy', data({ 'boc.FXUSDCAD': s([['2026-01-02', 1.5]]), 'boc.FXJPYCAD': s([['2026-01-02', 0.01]]) })); assert.equal(j.points[0][1], 150);
  assert.deepEqual(M.cross([['d', 1]], [['d', 0]]), []);
});
test('negative and missing prices', () => {
  const p = [['2020-04-17', 18.31], ['2020-04-20', -36.98], ['2020-04-21', null], ['2020-04-22', 13.64]];
  assert.equal(M.change(p.slice(0, 2), 1, 'abs').value.toFixed(2), '-55.29'); assert.equal(M.change(p.slice(1), 1, 'pct'), null);
  assert.equal(M.change(p, 1, 'abs').from, '2020-04-20'); assert.equal(M.fmt(-36.98, 2), '−36.98'); assert.equal(M.fmt(null, 2), 'Unavailable'); assert.equal(M.fmt(0, 2), '0.00');
  assert.equal(M.usual(p, 1, 'abs'), null);
});
test('states', () => {
  const now = Date.parse('2026-01-10'), st = (b, h) => M.status(b, h || {}, now).code, one = pts => M.build('wti', data({ 'eia.RWTC': s(pts) }));
  assert.equal(st(M.build('wti', data({}))), 'missing'); assert.equal(st(M.build('eurusd', data({ 'boc.FXEURCAD': s([['2026-01-02', 1]]) }))), 'partial');
  assert.equal(st(one([['2026-01-08', 60]])), 'ok'); assert.equal(st(one([['2025-12-01', 60]])), 'delayed');
  assert.equal(st(one([['2026-01-08', 60]]), { x: { last_status: 'failed' } }), 'delayed'); assert.equal(st(one([['2026-01-08', 60], ['2026-01-09', null]])), 'partial');
});
test('axis values are round', () => {
  assert.deepEqual(M.ticks(55, 81), { at: [60, 70, 80], digits: 0 }); const f = M.ticks(1.35, 1.46); assert.equal(f.digits, 2); assert.ok(f.at.length >= 3 && f.at.length <= 6);
  assert.ok(M.ticks(-40, 125).at.includes(0));
});
