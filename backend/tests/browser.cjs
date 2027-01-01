// Browser tests against the local demo server. Any request that leaves the
// machine is blocked and counted, except fonts and the sanitizer library.
//   node backend/tests/browser.cjs [base-url] [screenshot-folder]
'use strict';
const { chromium } = require('playwright'), assert = require('node:assert/strict'), fs = require('node:fs');
const BASE = process.argv[2] || 'http://127.0.0.1:8787', SHOTS = process.argv[3], LOCKED = process.env.SC_LOCKED === '1';
const OLD = ['/', '/calendar.html', '/track-record.html', '/how-institutions-trade.html', '/beginners-guide.html', '/behavior-patterns.html', '/chart-timing-biotech-pdufa.html', '/contact.html', '/fda-approval-rates-by-indication.html', '/fda-complete-response-letter.html', '/sec-dilution-signals-biotech.html', '/privacy.html', '/terms.html', '/login.html', '/signup.html', '/forgot-password.html'];
const PAID = ['/crl-recovery.html', '/dashboard.html', '/scanner.html', '/compare.html', '/buyout-scanner.html', '/catalyst-detail.html?ticker=ZZTA', '/options.html', '/insider-conviction.html', '/pipeline-concentration.html', '/research.html'];
const NEW = ['/macro.html', '/commodity.html?id=wti', '/commodity.html?id=crude-stocks', '/currency.html?id=usdcad', '/currency.html?id=eurusd', '/currency.html?id=usdjpy', '/currency.html?id=gbpusd', '/commodity.html?id=wti-positioning', '/indicator.html?id=ust-slope', '/indicator.html?id=cpi', '/changes.html'];
let pass = 0, fail = 0;
async function t(name, fn) { try { await fn(); pass++; console.log('ok   ' + name); } catch (e) { fail++; console.log('FAIL ' + name + '\n     ' + String(e.message).split('\n').slice(0, 6).join('\n     ')); } }

(async () => {
  const ready = await fetch(BASE + '/__demo/rpc', { method: 'POST', body: JSON.stringify({ name: 'sc_public_calendar', args: {} }) }).then(r => r.json()).then(r => ({ data: r.data?.events })).catch(e => ({ error: e }));
  if (!ready.data?.length) { console.error('Demo server or its database is not running. Start backend/demo/demo.sh first.'); process.exit(2); }
  const browser = await chromium.launch();
  async function open(who, opt = {}) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, ...opt }), escaped = [], errors = [];
    await ctx.route('**/*', r => { const u = new URL(r.request().url()); if (u.origin === BASE) return r.continue(); if (!/fonts\.g|cdnjs\.cloudflare\.com/.test(u.hostname)) escaped.push(u.hostname); return /cdnjs/.test(u.hostname) ? r.fulfill({ contentType: 'text/javascript', body: 'window.DOMPurify={sanitize:function(s){return s}}' }) : r.abort(); });
    ctx.setDefaultTimeout(6000); const page = await ctx.newPage(); page.on('pageerror', e => errors.push(e.message));
    const go = async (u) => { await page.goto(BASE + u, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(opt.wait || 900); return page.innerText('body'); };
    if (who) { await go('/login.html'); await page.fill('input[type=email]', who + '@example.test'); await page.fill('input[type=password]', 'demo-password'); await page.click('#login-form button[type=submit]'); await page.waitForURL('**/dashboard.html'); }
    return { ctx, page, go, errors, escaped };
  }
  const shot = async (p, n) => SHOTS && (fs.mkdirSync(SHOTS, { recursive: true }), p.screenshot({ path: `${SHOTS}/${n}.png` }));
  const noScroll = p => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);

  const seen = [];
  const signedOut = async () => {
  const a = await open(); seen.push(a);
  for (const u of OLD) await t('signed out: ' + u, async () => { a.errors.length = 0; const s = await a.go(u); assert.ok(s.length > 100); assert.deepEqual(a.errors, []); assert.doesNotMatch(s, /\b(NaN|undefined)\b|\[object/); });
  await t('signed out: calendar and detail show names and dates, no scores', async () => { const s = await a.go('/calendar.html'); assert.match(s, /ZZTA/); assert.doesNotMatch(s, /77\.5/); await a.go('/catalyst-detail.html?ticker=ZZTA'); await a.page.waitForURL('**/login.html'); });
  await t('navigation links resolve', async () => {
    await a.go('/'); const hrefs = await a.page.$$eval('a[href^="/"]', x => [...new Set(x.map(e => e.getAttribute('href').split('#')[0]))].filter(Boolean));
    for (const h of hrefs) assert.equal((await a.ctx.request.get(BASE + h)).status(), 200, h);
  });
  await t('flags off: new pages are closed and not linked', async () => {
    await a.page.route('**/js/sc-flags.js*', r => r.fulfill({ contentType: 'text/javascript', body: fs.readFileSync(require('node:path').join(__dirname, '../../js/sc-flags.js')) }));
    for (const u of [...NEW, '/admin-review.html']) assert.match(await a.go(u), /Not available yet/, u);
    assert.doesNotMatch(await a.go('/calendar.html'), /What Changed/i);
    await a.go('/signup.html'); assert.equal(await a.page.isVisible('#macro-notice'), false); await a.page.unroute('**/js/sc-flags.js*');
  });
  await t('track record labels provenance', async () => { const s = await a.go('/track-record.html'); assert.match(s, /Reconstructed/i); assert.match(s, /Unverified/i); });
  for (const u of [...NEW, '/admin-review.html']) await t('signed out is asked to sign in: ' + u, async () => assert.match(await a.go(u), /Sign in to continue/));
  await t('login: wrong password is refused', async () => { await a.go('/login.html'); await a.page.fill('input[type=email]', 'paid@example.test'); await a.page.fill('input[type=password]', 'nope-nope'); await a.page.click('#login-form button[type=submit]'); await a.page.waitForTimeout(500); assert.match(a.page.url(), /login/); });
  await t('signup goes to the test checkout with the user id', async () => {
    await a.go('/signup.html'); assert.ok(await a.page.isVisible('#macro-notice'), 'Bank of Canada notice before purchase'); await a.page.fill('input[type=email]', 'new@example.test');
    const pw = a.page.locator('input[type=password]'); await pw.nth(0).fill('demo-password'); await pw.nth(1).fill('demo-password');
    for (const c of await a.page.$$('input[type=checkbox]')) await c.check({ force: true });
    await a.page.click('form button[type=submit]'); await a.page.waitForURL('**/__demo/stripe**'); assert.match(a.page.url(), /client_reference_id=.*0ff&prefilled_email=new/);
  });

  };
  const paid = async () => {
  const p = await open('paid'); seen.push(p);
  for (const u of PAID) await t('paid: ' + u, async () => { p.errors.length = 0; const s = await p.go(u); assert.ok(s.length > 100); assert.deepEqual(p.errors, []); assert.doesNotMatch(s, /\b(NaN|undefined)\b|\[object/); await shot(p.page, 'paid' + u.replace(/\W+/g, '-')); });
  const detail = async k => (await p.go('/catalyst-detail.html?ticker=' + k)).replace(/\s+/g, ' ');
  await t('same event, same value on every page', async () => {
    for (const u of ['/dashboard.html', '/calendar.html', '/catalyst-detail.html?ticker=ZZTA', '/options.html']) assert.match(await p.go(u), /77\.5/, u);
    for (const [k, want] of [['ZZTA', /77\.5/], ['ZZTB', /Unavailable/], ['ZZTC', /\b0(\.0)?%/]]) {
      await p.go('/scanner.html'); await p.page.locator('main input[type=text], input[type=text]').first().fill(k); await p.page.keyboard.press('Enter'); await p.page.waitForTimeout(700);
      assert.match(await p.page.innerText('body'), want, 'scanner ' + k); assert.match(await detail(k), want, 'detail ' + k);
    }
  });
  await t('0.85 in a percent field is withheld', async () => { const s = await detail('ZZTD'); assert.doesNotMatch(s, /0\.85?%|85(\.0)?%/); assert.match(s, /Unavailable/); });
  await t('quarter guidance shows as a quarter', async () => { assert.match(await p.go('/dashboard.html'), /Q3 20\d\d/); });
  await t('scores with a missing input are unavailable', async () => {
    const c = await p.go('/crl-recovery.html'); assert.match(c, /Insufficient data/); assert.doesNotMatch(c, /Score unavailable|recovery score/i); assert.match(c, /Source not checked/); assert.match(c, /GRCE/); assert.match(c, /leachables/i); assert.match(c, /2026-07-28/); assert.match(c, /CMC \+ nonclinical/); assert.match(c, /Cash runway to 2028-12-31 is management guidance, published 2026-11-12/); assert.match(c, /names a Form 483 at a facility/); assert.equal(await p.page.innerText('#stat-cmc'), '2'); assert.match(c, /Resolved: WITHDRAWN/); assert.match(c, /\b0mo\b/);
    assert.match(await p.go('/pipeline-concentration.html'), /Score unavailable: no stored/);
  });
  await t('CRL history links to the SEC documents', async () => {
    await p.go('/crl-recovery.html'); const l = await p.page.$$eval('.crl-history a', x => x.map(a => a.href)); assert.equal(l.length, 4); for (const u of l) assert.match(u, /^https:\/\/(www\.sec\.gov\/Archives\/edgar\/data\/0*1444192\/|download\.open\.fda\.gov\/crl\/CRL_NDA220304)/);
    const g = p.page.locator('.crl-history').first(); await g.scrollIntoViewIfNeeded(); await shot(p.page, 'crl-grce');
  });
  await t('unsourced Form 483 flags are not shown', async () => { for (const u of ['/calendar.html', '/dashboard.html']) assert.doesNotMatch(await p.go(u), /483 FLAG/, u); assert.match(await p.go('/catalyst-detail.html?ticker=ZZTX'), /withheld until it has a source/); });
  await t('rows say whether the source was checked', async () => { await p.go('/calendar.html'); await p.page.waitForSelector('.sc-verify'); assert.match(await p.page.innerText('body'), /Source not checked/); });
  await t('an approved date shows on every old page', async () => {
    const day = n => { const d = new Date(Date.now() + n * 864e5); return d.toISOString().slice(0, 10); };
    for (const u of ['/calendar.html', '/dashboard.html', '/catalyst-detail.html?ticker=ZZTC']) { await p.go(u); await p.page.waitForSelector('a.sc-verify:text-is("✓ Date from source")', { state: 'attached' }); const s = await p.page.textContent('body'); assert.ok(s.includes('was ' + day(5)) && s.includes(day(9)), u); }
  });
  await t('live prices come through the server', async () => { const r = []; p.page.on('request', q => r.push(q.url())); await p.go('/dashboard.html'); await p.page.waitForTimeout(600); assert.ok(r.some(u => u.includes('/functions/v1/market-data')), 'no market request'); assert.match(await p.page.innerText('body'), /20\.5/); });
  await t('markup in stored text stays text', async () => { for (const u of ['/crl-recovery.html', '/calendar.html', '/dashboard.html', '/catalyst-detail.html?ticker=ZZTX', '/buyout-scanner.html', '/options.html', '/insider-conviction.html', '/pipeline-concentration.html', '/scanner.html?ticker=ZZTX', '/compare.html']) { await p.go(u); assert.equal(await p.page.locator('b.xss').count(), 0, u); } });
  await t('scraped text is not shown as a drug', async () => { for (const u of ['/calendar.html', '/dashboard.html', '/catalyst-detail.html?ticker=ZZTY']) { const s = await p.go(u); assert.match(s, /Drug not identified/i, u); assert.doesNotMatch(s, /Forward-Looking|has not publicly named/, u); } });
  await t('billing opens the test portal', async () => { await p.go('/dashboard.html'); const r = await p.page.evaluate(async () => (await fetch(SC_CONFIG.supabaseUrl + '/functions/v1/create-portal-session', { method: 'POST', headers: { Authorization: 'Bearer ' + (await scGetSession()).access_token }, body: '{}' })).json()); assert.match(r.url, /__demo\/stripe/); });
  for (const u of NEW) await t('paid: ' + u, async () => { p.errors.length = 0; const s = await p.go(u); assert.deepEqual(p.errors, []); assert.doesNotMatch(s, /\b(NaN|undefined)\b|could not be loaded/); if (!/changes/.test(u)) { assert.match(s, /SAMPLE DATA/); assert.match(s, /Delayed|Unavailable/); } await shot(p.page, 'paid' + u.replace(/\W+/g, '-')); });
  await t('macro: units, dates and kinds are shown', async () => { const s = await p.go('/macro.html'); for (const w of ['USD per barrel', 'million barrels', 'CAD per USD', 'USD per EUR', 'JPY per USD', 'Synthetic cross', 'Spot price', 'Reference rate', 'Retrieved', 'Dec 31, 2025']) assert.ok(s.includes(w), w); });
  await t('macro: keyboard readout, range and table', async () => {
    await p.go('/commodity.html?id=wti'); await p.page.click('button:text-is("All")'); await p.page.focus('.n-chart'); const x = await p.page.innerText('.n-tip'); await p.page.keyboard.press('ArrowLeft'); assert.notEqual(await p.page.innerText('.n-tip'), x);
    assert.match(await p.page.textContent('.n-chart'), /Zero/); await p.page.click('summary'); assert.ok(await p.page.locator('.n-scroll tbody tr').count() > 100);
  });
  await t('macro: unknown id', async () => assert.match(await p.go('/commodity.html?id=constructor'), /Page not found/));
  await t('macro: outage shows an error, not old numbers', async () => { await p.page.route('**/__demo/rpc', r => r.abort()); const s = await p.go('/macro.html'); assert.match(s, /could not be loaded/); assert.doesNotMatch(s, /USD per barrel/); await p.page.unroute('**/__demo/rpc'); });
  await t('changes: history, window and evidence', async () => { const s = await p.go('/changes.html'); for (const w of ['Extended', 'Resolved', 'Disputed', 'New', 'Window: Jul 1', 'Was:', 'Item 8.01', 'Last verified filing']) assert.ok(s.includes(w), w); assert.doesNotMatch(s, /Aug 14/); });
  await t('changes: report a problem', async () => { await p.page.click('.n-time > li:first-child summary'); await p.page.fill('.n-time > li:first-child textarea', 'The filing gives another date.'); await p.page.click('.n-time > li:first-child button[type=submit]'); await p.page.waitForTimeout(500); assert.match(await p.page.innerText('.n-time > li:first-child'), /Report received/); });
  await t('paid is not an admin', async () => assert.match(await p.go('/admin-review.html'), /Administrators only/));

  };
  const refused = async () => {
  for (const who of ['free', 'expired']) {
    const f = await open(who);
    for (const u of NEW) await t(who + ' is refused: ' + u, async () => assert.match(await f.go(u), /Subscription needed/));
    await t(who + ': market data is refused', async () => { await f.go('/calendar.html'); assert.equal(await f.page.evaluate(async () => (await SC_MARKET.get('polygon', '/v3/reference/tickers/AAPL')).status), 403); });
    await t(who + ': the calendar works without scores', async () => { const s = await f.go('/calendar.html'); assert.match(s, /ZZTA/); assert.doesNotMatch(s, /77\.5/); });
    if (LOCKED) await t(who + ': the database gives no paid rows', async () => { assert.equal(await f.page.evaluate(async () => (await getSupabase().from('pdufa_events').select('*')).data.length), 0); });
    if (who === 'free') await t('free: detail page hides paid values', async () => { const s = await f.go('/catalyst-detail.html?ticker=ZZTA'); assert.doesNotMatch(s, /77\.5/); });
    await f.ctx.close();
  }
  const d = await open('admin'); seen.push(d);
  await t('admin: approval needs evidence, then publishes', async () => {
    assert.match(await d.go('/admin-review.html'), /No source recorded/); await shot(d.page, 'admin-review');
    assert.match(await d.page.innerText('body'), /Source check of existing rows/); assert.match(await d.page.innerText('body'), /cmo_audit_flag|Form 483/);
    const c = d.page.locator('.n-queue article', { hasNotText: 'Existing row' }).filter({ hasNotText: 'cmo_audit_flag' }).filter({ hasNotText: 'CRL record' }).last(), n = await d.page.locator('.n-queue article').count();
    await c.locator('textarea').fill('Checked against the filing'); await c.getByText('Approve and publish').click(); await d.page.waitForTimeout(500); assert.match(await c.innerText(), /Approval needs/);
    await c.locator('input[type=url]').fill('https://example.org/fixture/8k-8'); await c.locator('input[id$=-loc]').fill('Item 8.01'); await c.locator('input[type=datetime-local]').fill('2026-12-01T12:00');
    await c.getByText('Approve and publish').click(); await d.page.waitForTimeout(800); assert.equal(await d.page.locator('.n-queue article').count(), n - 1);
  });
  await t('admin: table of sources', async () => assert.match(await d.page.innerText('body'), /sample_boc/));

  };
  const mobile = async () => {
  const m = await open('paid', { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }); seen.push(m);
  for (const u of ['/calendar.html', '/track-record.html', ...PAID, ...NEW]) await t('mobile fits: ' + u, async () => { await m.go(u); await shot(m.page, 'mobile' + u.replace(/\W+/g, '-')); assert.ok(await noScroll(m.page), 'page scrolls sideways'); });
  await t('mobile menu opens with the new links', async () => { await m.go('/macro.html'); await m.page.click('nav button'); assert.match(await m.page.innerText('nav'), /What Changed/i); });

  };
  await Promise.all([signedOut(), paid(), refused(), mobile()]);
  await t('nothing left this machine', async () => assert.deepEqual([...new Set(seen.flatMap(x => x.escaped))], []));
  await browser.close(); console.log(`\n${pass} passed, ${fail} failed`); process.exit(fail ? 1 : 0);
})();
