// Pure functions for the macro pages. No network, no DOM. Missing stays null.
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api; else root.SC_MACRO = api;
})(typeof self !== 'undefined' ? self : this, function () {
'use strict';
var EIA = 'Source: U.S. Energy Information Administration.';
var BOC = 'Exchange rate data comes from the Bank of Canada and is available free of charge on the Bank of Canada website.';
var UST = 'Source: U.S. Department of the Treasury.';
var BLS = 'Source: U.S. Bureau of Labor Statistics. BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.';
var COT = 'Source: CFTC Commitments of Traders.';
var ITEMS = {
  'wti': { title: 'WTI crude oil', kind: 'Spot price', group: 'commodity', series: ['eia.RWTC'], units: 'USD per barrel', digits: 2, change: 'abs', age: 8, every: 'day', notice: EIA,
    about: 'Cushing, Oklahoma spot price. This is not a futures price.' },
  'crude-stocks': { title: 'US commercial crude stocks', kind: 'Weekly stocks', group: 'commodity', series: ['eia.WCESTUS1'], units: 'million barrels', scale: 0.001, digits: 1, change: 'abs', age: 14, every: 'week', notice: EIA,
    about: 'Commercial crude oil stocks, without the Strategic Petroleum Reserve. Each date is the end of the reporting week, not the release date.' },
  'usdcad': { title: 'USD/CAD', kind: 'Reference rate', group: 'currency', series: ['boc.FXUSDCAD'], units: 'CAD per USD', digits: 4, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Daily average rate. It is not a tradable quote.' },
  'eurusd': { title: 'EUR/USD', kind: 'Synthetic cross', group: 'currency', series: ['boc.FXEURCAD', 'boc.FXUSDCAD'], units: 'USD per EUR', digits: 4, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Ratio of daily averages: EUR/CAD divided by USD/CAD on the same date. It is not a tradable quote.' },
  'usdjpy': { title: 'USD/JPY', kind: 'Synthetic cross', group: 'currency', series: ['boc.FXUSDCAD', 'boc.FXJPYCAD'], units: 'JPY per USD', digits: 2, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Ratio of daily averages: USD/CAD divided by JPY/CAD on the same date. It is not a tradable quote.' },
  'gbpusd': { title: 'GBP/USD', kind: 'Synthetic cross', group: 'currency', series: ['boc.FXGBPCAD', 'boc.FXUSDCAD'], units: 'USD per GBP', digits: 4, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Ratio of daily averages: GBP/CAD divided by USD/CAD on the same date. It is not a tradable quote.' },
  'audusd': { title: 'AUD/USD', kind: 'Synthetic cross', group: 'currency', series: ['boc.FXAUDCAD', 'boc.FXUSDCAD'], units: 'USD per AUD', digits: 4, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Ratio of daily averages: AUD/CAD divided by USD/CAD on the same date. It is not a tradable quote.' },
  'usdchf': { title: 'USD/CHF', kind: 'Synthetic cross', group: 'currency', series: ['boc.FXUSDCAD', 'boc.FXCHFCAD'], units: 'CHF per USD', digits: 4, change: 'pct', age: 6, every: 'day', notice: BOC,
    about: 'Ratio of daily averages: USD/CAD divided by CHF/CAD on the same date. It is not a tradable quote.' },
  'ust-2y': { title: 'US 2-year Treasury yield', kind: 'Par yield', group: 'rates', series: ['ust.2y'], units: 'percent', digits: 2, change: 'abs', age: 6, every: 'day', notice: UST,
    about: 'Treasury par yield at the market close. It is not the yield on one bond.' },
  'ust-10y': { title: 'US 10-year Treasury yield', kind: 'Par yield', group: 'rates', series: ['ust.10y'], units: 'percent', digits: 2, change: 'abs', age: 6, every: 'day', notice: UST,
    about: 'Treasury par yield at the market close. It is not the yield on one bond.' },
  'ust-slope': { title: '10-year minus 2-year yield', kind: 'Calculated spread', group: 'rates', series: ['ust.10y', 'ust.2y'], calc: 'difference', units: 'percentage points', digits: 2, change: 'abs', age: 6, every: 'day', notice: UST,
    about: '10-year par yield minus 2-year par yield on the same date. Below zero, the 2-year yield is higher.' },
  'ust-real-10y': { title: 'US 10-year real yield', kind: 'Par real yield', group: 'rates', series: ['ust.real10y'], units: 'percent', digits: 2, change: 'abs', age: 6, every: 'day', notice: UST,
    about: 'Par yield on inflation-protected Treasury securities at the market close.' },
  'cpi': { title: 'US consumer prices', kind: '12-month change', group: 'economy', series: ['bls.CUUR0000SA0'], calc: 'year', units: 'percent', digits: 1, change: 'abs', age: 80, every: 'month', notice: BLS,
    about: 'Calculated from the all-items index for urban consumers, not seasonally adjusted. Each date is the month measured, not the release date. A month with no index, such as October 2025, leaves a gap there and a year later.' },
  'unemployment': { title: 'US unemployment rate', kind: 'Monthly rate', group: 'economy', series: ['bls.LNS14000000'], units: 'percent', digits: 1, change: 'abs', age: 80, every: 'month', notice: BLS,
    about: 'Seasonally adjusted. Each date is the month measured, not the release date. Past months can be revised.' },
  'payrolls': { title: 'US nonfarm payrolls', kind: 'Monthly level', group: 'economy', series: ['bls.CES0000000001'], units: 'million jobs', scale: 0.001, digits: 3, change: 'abs', age: 80, every: 'month', notice: BLS,
    about: 'Seasonally adjusted number of jobs. The two newest months are preliminary and are revised later.' },
  'wti-positioning': { title: 'Managed money, WTI futures', kind: 'Net share of open interest', group: 'commodity', series: ['cftc.futonly.067651.m_money_positions_long_all', 'cftc.futonly.067651.m_money_positions_short_all', 'cftc.futonly.067651.open_interest_all'],
    calc: 'netshare', units: 'percent of open interest', digits: 1, change: 'abs', age: 20, every: 'week', dated: 'Positions on', notice: COT,
    about: 'Long minus short futures positions of managed money, divided by all open futures. Options are not included. Each date is the position date; the report usually comes out three days later.' },
  'gasoline-stocks': { title: 'US gasoline stocks', kind: 'Weekly stocks', group: 'commodity', series: ['eia.WGTSTUS1'], units: 'million barrels', scale: 0.001, digits: 1, change: 'abs', age: 14, every: 'week', notice: EIA,
    about: 'Total motor gasoline stocks. Each date is the end of the reporting week, not the release date.' },
  'distillate-stocks': { title: 'US distillate stocks', kind: 'Weekly stocks', group: 'commodity', series: ['eia.WDISTUS1'], units: 'million barrels', scale: 0.001, digits: 1, change: 'abs', age: 14, every: 'week', notice: EIA,
    about: 'Distillate fuel oil stocks, such as diesel and heating oil. Each date is the end of the reporting week, not the release date.' },
  'henry-hub': { title: 'Henry Hub natural gas', kind: 'Spot price', group: 'commodity', series: ['eia.RNGWHHD'], units: 'USD per million Btu', digits: 2, change: 'abs', age: 8, every: 'day', notice: EIA,
    about: 'Henry Hub spot price. This is not a futures price.' },
  'gas-storage': { title: 'US natural gas in storage', kind: 'Weekly stocks', group: 'commodity', series: ['eia.NW2_EPG0_SWO_R48_BCF'], units: 'billion cubic feet', digits: 0, change: 'abs', age: 14, every: 'week', notice: EIA,
    about: 'Working gas in underground storage, lower 48 states. Each date is the end of the reporting week, not the release date.' }
};
var GROUPS = [['commodity', 'Energy', '/commodity.html'], ['currency', 'Currencies', '/currency.html'], ['rates', 'US interest rates', '/indicator.html'], ['economy', 'US economy', '/indicator.html']];
function href(id) { return GROUPS.filter(function (g) { return g[0] === ITEMS[id].group; })[0][2] + '?id=' + id; }
// What a date stands for on each item.
function dated(it) { return it.dated || { week: 'Week ending', month: 'Month' }[it.every] || 'Observed'; }
// Steps for the change table, and the number of values that make one usual period.
function steps(every) { return { day: { at: [1, 5, 20], word: 'observations', span: 20 }, week: { at: [1, 4, 13], word: 'weeks', span: 4 }, month: { at: [1, 3, 6], word: 'months', span: 1 } }[every]; }
function num(x) { if (x === null || x === undefined || x === '') return null; x = Number(x); return isFinite(x) ? x : null; }

// Matched dates only. A date missing in any part is left out, never filled.
function join(parts, f) {
  var rest = parts.slice(1).map(function (p) { return new Map(p); }), out = [];
  parts[0].forEach(function (p) {
    var v = [num(p[1])].concat(rest.map(function (m) { return num(m.get(p[0])); }));
    if (v.some(function (x) { return x === null; })) return;
    var y = f.apply(null, v);
    if (y !== null) out.push([p[0], y]);
  });
  return out;
}
function cross(top, bottom) { return join([top, bottom], function (x, y) { return y > 0 ? x / y : null; }); }
// Percent change from the same month a year earlier. Either month missing: no value.
function yearly(points) {
  var m = new Map(points);
  return points.filter(function (p) { return m.has((+p[0].slice(0, 4) - 1) + p[0].slice(4)); }).map(function (p) {
    var a = num(m.get((+p[0].slice(0, 4) - 1) + p[0].slice(4))), b = num(p[1]);
    return [p[0], a === null || b === null || a <= 0 ? null : 100 * (b / a - 1)];
  });
}
var CALC = {
  difference: function (p) { return join(p, function (a, b) { return a - b; }); },
  netshare: function (p) { return join(p, function (l, s, all) { return all > 0 ? 100 * (l - s) / all : null; }); },
  year: function (p) { return yearly(p[0]); }
};
function build(id, data) {
  var it = ITEMS[id], got = it.series.map(function (s) { return data.series[s]; });
  var absent = it.series.filter(function (s, i) { return !got[i] || !got[i].points.length; });
  if (absent.length) return { id: id, item: it, points: [], absent: absent, missing: 0, parts: got.filter(Boolean) };
  var all = it.calc ? CALC[it.calc](got.map(function (g) { return g.points; })) : got.length === 2 ? cross(got[0].points, got[1].points)
    : got[0].points.map(function (p) { var v = num(p[1]); return [p[0], v === null ? null : v * (it.scale || 1)]; });
  var dates = new Set(); (it.calc === 'year' ? [{ points: all }] : got).forEach(function (g) { g.points.forEach(function (p) { dates.add(p[0]); }); });
  return { id: id, item: it, points: all, absent: [], parts: got, offered: dates.size, missing: dates.size - all.filter(function (p) { return p[1] !== null; }).length };
}
function known(points) { return points.filter(function (p) { return p[1] !== null; }); }
// Change over n known observations. A percent needs a positive starting value.
function change(points, n, kind) {
  var k = known(points), a = k[k.length - 1 - n], b = k[k.length - 1];
  if (!a || !b) return null;
  if (kind === 'pct') return a[1] > 0 ? { value: 100 * (b[1] / a[1] - 1), from: a[0] } : null;
  return { value: b[1] - a[1], from: a[0] };
}
// Against the last known value on or before the same day a year earlier, within 10 days.
function yearChange(points, kind) {
  var k = known(points), b = k[k.length - 1];
  if (!b) return null;
  var day = (+b[0].slice(0, 4) - 1) + b[0].slice(4);
  if (/02-29$/.test(day)) day = day.slice(0, 8) + '28';
  var a = k.filter(function (p) { return p[0] <= day; }).pop();
  if (!a || (Date.parse(day) - Date.parse(a[0])) / 864e5 > 10) return null;
  return change([a, b], 1, kind);
}
// Middle 80% of past n-observation changes. Describes history; not a forecast.
function usual(points, n, kind) {
  var k = known(points), out = [];
  for (var i = n; i < k.length; i++) { var c = change([k[i - n], k[i]], 1, kind); if (c) out.push(c.value); }
  if (out.length < 250) return null;
  out.sort(function (a, b) { return a - b; });
  return { low: out[Math.floor(0.1 * out.length)], high: out[Math.floor(0.9 * out.length)], n: out.length };
}
function status(b, health, now) {
  if (b.absent.length === b.item.series.length) return { code: 'missing', text: 'Unavailable' };
  if (b.absent.length) return { code: 'partial', text: 'Partial' };
  var k = known(b.points), last = k[k.length - 1];
  if (!last) return { code: 'missing', text: 'Unavailable' };
  var failed = b.parts.some(function (p) { var s = health && health[p.source]; return s && s.last_status === 'failed'; });
  var age = Math.floor((now - Date.parse(last[0])) / 864e5);
  if (age > b.item.age) return { code: 'delayed', text: 'Delayed', detail: 'Latest value is ' + age + ' days old.' };
  if (failed) return { code: 'delayed', text: 'Delayed', detail: 'The last update failed. This is the last good value.' };
  if (b.points[b.points.length - 1][1] === null) return { code: 'partial', text: 'Partial', detail: 'The newest date has no value.' };
  return { code: 'ok', text: 'Current' };
}
function fmt(x, digits) { if (typeof x === 'number' && Number(x.toFixed(digits)) === 0) x = 0; return x === null || x === undefined ? 'Unavailable' : x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace('-', '−'); }
// Round axis values inside the range: steps of 1, 2 or 5 times a power of ten.
function ticks(lo, hi) {
  var raw = (hi - lo) / 5, p = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 5, 10].map(function (m) { return m * p; }).filter(function (s) { return s >= raw; })[0], out = [];
  for (var i = Math.ceil(lo / step); i * step <= hi; i++) out.push(i * step + 0);
  return { at: out, digits: Math.max(0, -Math.floor(Math.log10(step) + 1e-9)) };
}
function signed(c, it) {
  if (!c) return 'Unavailable';
  var d = it.change === 'pct' ? 2 : it.digits, v = Number(c.value.toFixed(d));
  return (v > 0 ? '+' : '') + fmt(v === 0 ? 0 : v, d) + (it.change === 'pct' ? '%' : '');
}
return { ITEMS: ITEMS, GROUPS: GROUPS, href: href, steps: steps, dated: dated, cross: cross, yearly: yearly, build: build, known: known, change: change, yearChange: yearChange, usual: usual, status: status, fmt: fmt, ticks: ticks, signed: signed };
});
