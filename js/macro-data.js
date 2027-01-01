// Pure functions for the macro pages. No network, no DOM. Missing stays null.
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api; else root.SC_MACRO = api;
})(typeof self !== 'undefined' ? self : this, function () {
'use strict';
var EIA = 'Source: U.S. Energy Information Administration.';
var BOC = 'Exchange rate data comes from the Bank of Canada and is available free of charge on the Bank of Canada website.';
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
    about: 'Ratio of daily averages: USD/CAD divided by JPY/CAD on the same date. It is not a tradable quote.' }
};
function num(x) { if (x === null || x === undefined || x === '') return null; x = Number(x); return isFinite(x) ? x : null; }

// Matched dates only. A date missing on either side is left out, never filled.
function cross(top, bottom) {
  var b = new Map(bottom), out = [];
  top.forEach(function (p) {
    var x = num(p[1]), y = num(b.get(p[0]));
    if (x !== null && y !== null && y > 0) out.push([p[0], x / y]);
  });
  return out;
}
function build(id, data) {
  var it = ITEMS[id], got = it.series.map(function (s) { return data.series[s]; });
  var absent = it.series.filter(function (s, i) { return !got[i] || !got[i].points.length; });
  if (absent.length) return { id: id, item: it, points: [], absent: absent, missing: 0, parts: got.filter(Boolean) };
  var all = got.length === 2 ? cross(got[0].points, got[1].points)
    : got[0].points.map(function (p) { var v = num(p[1]); return [p[0], v === null ? null : v * (it.scale || 1)]; });
  var dates = new Set(); got.forEach(function (g) { g.points.forEach(function (p) { dates.add(p[0]); }); });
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
function fmt(x, digits) { return x === null || x === undefined ? 'Unavailable' : x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace('-', '−'); }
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
return { ITEMS: ITEMS, cross: cross, build: build, known: known, change: change, yearChange: yearChange, usual: usual, status: status, fmt: fmt, ticks: ticks, signed: signed };
});
