// ═══════════════════════════════════════════════════════════════════════════
// SC_CONTRACT — the one shared, typed reading of an event row.
//
// Loads as a classic script after js/config.js (window.SC_CONTRACT) and via
// require() in Node tests. No network access, no DOM access, no scoring.
//
// Rules
//   · Missing is null. It is never 0, false, a default grade or a guess.
//   · A verified zero stays zero. An explicit false stays false.
//   · Probabilities: the source declares its scale. poa_fraction is canonical,
//     poa is the display percent, poa_raw is the untouched input.
//   · Nothing here recomputes a score, a probability or an indication.
//     Corrections arrive as reviewed revisions from the server.
// ═══════════════════════════════════════════════════════════════════════════
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.SC_CONTRACT = api;
})(typeof self !== 'undefined' ? self : this, function () {
'use strict';

var VERSION = '1.0.0';
var UNAVAILABLE = 'Unavailable';

// Declared scale per source. An undeclared source yields no probability.
// "percent" for the legacy sources is established from the pages that render
// them (see backend/docs/CONTRACT.md); new sc_lab values are fractions.
var SCALE = {
  pdufa_events: 'percent',
  scanner_api: 'percent',
  track_record: 'percent',
  backtest: 'percent',
  sc_lab: 'fraction'
};

var PROBABILITY = ['poa', 'clinical_poa', 'operational_poa', 'poa_range_low', 'poa_range_high'];
var NUMERIC = ['score', 'net_edge_score', 'estimated_market_cap', 'market_cap', 'runway_months', 'rsi_14d',
  'tam_ratio', 'cmc_score', 'cmc_haircut_pct', 'price_change_5d', 'price_change_30d', 'price_change_90d',
  'stn_score', 'move_score', 'dilution_score', 'buyout_score', 'buyout_probability_pct',
  'buyout_timeline_months', 'revenue_m', 'innovation_score', 'innovation_factor', 'insider_net_buys',
  'months_since_approval', 'analyst_target_avg', 'analyst_target_proximity_pct',
  'analyst_recommendation_mean', 'leachable_risk_score', 'drug_tam_billions', 'drug_tam_estimate',
  'tam_expansion_pct', 'institutional_pct', 'relevance_score', 'realized_vol_30d', 'shakeout_score',
  'accumulation_score', 'catalyst_density_score', 'chart_setup_score', 'range_position', 'volume_ratio_10d',
  'ct_enrollment', 'ct_sites', 'short_interest'];
var BOOLEAN = ['runway_trustworthy', 'atm_active', 'shelf_active', 'partnership_detected', 'has_partnership',
  'volume_climax_flag', 'pdufa_is_friday_pm', 'is_nce', 'is_505b2', 'first_time_approver',
  'is_first_in_class', 'cmo_audit_flag', 'is_primary_ticker', 'ich_q3e_compliance'];
// Empty, dash and the server's own "don't know" words all mean unavailable.
var CATEGORY = ['grade', 'sell_news_risk', 'dilution_risk', 'buyout_risk', 'cmc_risk', 'runway_risk',
  'insider_signal', 'formulation_class', 'market_cap_tier', 'data_confidence', 'poa_confidence',
  'shakeout_risk', 'accumulation_signal', 'last_mile_risk', 'chart_setup', 'price_trend_30d'];
var LISTS = ['flags', 'move_flags', 'dilution_flags', 'buyout_flags', 'cmc_flags', 'innovation_flags',
  'appreciation_signals', 'news_items', 'catalyst_chain', 'price_history_30d'];
var NO_CATEGORY = /^(|—|-|unknown|n\/a|null|none|pending)$/i;

function number(x) {
  if (typeof x === 'number') return Number.isFinite(x) ? x : null;
  if (typeof x !== 'string' || !/^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/.test(x.trim())) return null;
  var n = Number(x);
  return Number.isFinite(n) ? n : null;
}
function bool(x) {
  if (x === true || x === 'true') return true;
  if (x === false || x === 'false') return false;
  return null;
}
function category(x) {
  if (typeof x !== 'string' || NO_CATEGORY.test(x.trim())) return null;
  return x.trim();
}
function text(x) {
  if (typeof x !== 'string') return null;
  var t = x.trim();
  return t && t !== '—' ? t : null;
}

// → {fraction, percent, quality}. quality: ok | missing | invalid |
//   out_of_range | unit_conflict | undeclared_scale
function probability(raw, scale) {
  function bad(q) { return { fraction: null, percent: null, quality: q }; }
  if (raw === null || raw === undefined || raw === '') return bad('missing');
  var n = number(raw);
  if (n === null) return bad('invalid');
  if (scale !== 'percent' && scale !== 'fraction') return bad('undeclared_scale');
  if (n < 0 || n > (scale === 'percent' ? 100 : 1)) return bad('out_of_range');
  // 0.85 in a percent field is either 0.85% or a mis-scaled 85%. Only a review
  // can tell, so it is withheld rather than shown as either.
  if (scale === 'percent' && n > 0 && n <= 1) return bad('unit_conflict');
  return scale === 'percent'
    ? { fraction: n / 100, percent: n, quality: 'ok' }
    : { fraction: n, percent: Math.round(n * 1e8) / 1e6, quality: 'ok' };
}

var ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
function validDay(s) {
  if (typeof s !== 'string' || !ISO_DAY.test(s)) return false;
  var d = new Date(s + 'T00:00:00Z');
  return !isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s;
}
function monthEnd(y, m) { return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10); }
// Exact day, or a window. A month or a quarter never becomes an invented day.
function when(row) {
  if (validDay(row.date_from) && validDay(row.date_to) && row.date_from < row.date_to)
    return { precision: 'window', from: row.date_from, to: row.date_to, label: row.date_label || row.date_from + ' to ' + row.date_to };
  var s = typeof row.date === 'string' ? row.date.trim() : '';
  if (/^\d{4}-\d{2}-\d{2}T/.test(s)) s = s.slice(0, 10);
  if (validDay(s)) return { precision: 'day', from: s, to: s, label: s };
  var m = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(s);
  if (m) return { precision: 'window', from: s + '-01', to: monthEnd(+m[1], +m[2]), label: s + ' (month)' };
  m = /^(?:Q([1-4])\s*(\d{4})|(\d{4})[- ]?Q([1-4]))$/i.exec(s);
  if (m) {
    var q = +(m[1] || m[4]), y = +(m[2] || m[3]), a = (q - 1) * 3 + 1;
    return { precision: 'window', from: y + '-' + String(a).padStart(2, '0') + '-01', to: monthEnd(y, a + 2), label: 'Q' + q + ' ' + y };
  }
  return { precision: 'unknown', from: null, to: null, label: null };
}
function todayLocal() {
  var n = new Date();
  return n.getFullYear() + '-' + String(n.getMonth() + 1).padStart(2, '0') + '-' + String(n.getDate()).padStart(2, '0');
}
// Whole calendar days between two ISO days; null when the day is unknown.
function daysUntil(day, today) {
  if (!validDay(day)) return null;
  return Math.round((Date.parse(day + 'T00:00:00Z') - Date.parse((today || todayLocal()) + 'T00:00:00Z')) / 864e5);
}

// Attach typed values to a copy of the row. Unknown extra columns pass through.
// Scraped page text and placeholders are not drug names. Same rule as
// sc_lab.drug_named in 005_verification.sql and intake.drug_named.
var NOT_A_DRUG = /needs update|pending resolution|name pending|drug pending|drug not identified|exhibit [0-9]|\.html?\b|pdufa date|^(drug|placeholder|tbd|unknown|pending|null|newsroom|contact us|investors?|press releases?|news releases?|forward-looking statements?)$|^ex-[0-9]|^§/i;
function drugNamed(s) { s = text(s); return !!s && !NOT_A_DRUG.test(s.trim()); }

// Same text as sc_lab.record_key in 005_verification.sql. It is built from the
// claims, so a changed row no longer matches its earlier source check.
function recordKey(row) {
  var first = function (ks) { for (var i = 0; i < ks.length; i++) if (row[ks[i]] !== null && row[ks[i]] !== undefined) return String(row[ks[i]]); return ''; };
  return [first(['ticker']), first(['drug', 'drug_name', 'event_description', 'title']), first(['indication']), first(['date', 'event_date', 'crl_date'])]
    .map(function (s) { return s.trim().replace(/\s+/g, ' '); }).join('|').toLowerCase();
}

function event(row, source) {
  var out = Object.assign({}, row), scale = SCALE[source], quality = {};
  NUMERIC.forEach(function (k) { out[k] = number(row[k]); });
  BOOLEAN.forEach(function (k) { out[k] = bool(row[k]); });
  CATEGORY.forEach(function (k) { out[k] = category(row[k]); });
  LISTS.forEach(function (k) { out[k] = Array.isArray(row[k]) ? row[k].slice() : []; });
  // The same claim can also sit in a list of flags.
  LISTS.forEach(function (k) {
    var keep = out[k].filter(function (x) { return !/\b483\b/.test(String(x)); });
    if (keep.length < out[k].length) { out[k] = keep; quality[k] = 'unverified_claim'; }
  });
  PROBABILITY.forEach(function (k) {
    var p = probability(row[k], scale);
    out[k] = p.percent;
    out[k + '_raw'] = row[k] === undefined ? null : row[k];
    if (p.quality !== 'missing') quality[k] = p.quality;
    if (k === 'poa') { out.poa_fraction = p.fraction; out.poa_quality = p.quality; }
  });
  // Pages used to guess that 1-25 meant a 0-25 scale and multiply by four, on
  // every render. The stored scale of such rows is unresolved: withhold them.
  out.innovation_score_raw = row.innovation_score === undefined ? null : row.innovation_score;
  if (out.innovation_score !== null && out.innovation_score > 0 && out.innovation_score <= 25) {
    out.innovation_score = null; quality.innovation_score = 'scale_unresolved';
  }
  if (out.partnership_detected === null) out.partnership_detected = out.has_partnership;
  // A Form 483 is a claim about a named facility. It is withheld until a reviewer
  // has matched it to a source (js/sc-verify.js puts it back).
  if (out.cmo_audit_flag === true) { out.cmo_audit_flag = null; quality.cmo_audit_flag = 'unverified_claim'; }
  if (text(row.cmo_audit_status) && !/^(clean|none|null)$/i.test(row.cmo_audit_status)) { out.cmo_audit_status = null; quality.cmo_audit_status = 'unverified_claim'; }
  out._entity = row._entity || (source === 'pdufa_events' || source === 'scanner_api' ? 'pdufa_events' : null);
  out._record_key = out._entity && row.type !== 'COMPANY' ? recordKey(row) : null;
  out.ticker = text(row.ticker) || '';
  out.drug = text(row.drug) || '';
  out.indication = category(row.indication);
  if (out.drug && !drugNamed(out.drug)) { // an indication without a drug cannot be checked either
    out.drug = 'Drug not identified'; out.indication = null; quality.drug = 'not_identified';
  }
  out.type = text(row.type) || text(row.event_type);
  out.model_version = text(row.model_version) || text(row.score_version);
  // Only a stored calibration statement may call this a probability estimate.
  out.poa_kind = row.poa_kind === 'calibrated' ? 'calibrated' : 'heuristic';
  var w = when(row);
  out.date_precision = w.precision; out.date_from = w.from; out.date_to = w.to; out.date_label = w.label;
  out.date = w.precision === 'day' ? w.from : null;
  out._source_name = source || null; out._quality = quality; out._contract = VERSION;
  return out;
}

// ── Display ───────────────────────────────────────────────────────────────
function has(x) { return x !== null && x !== undefined && !(typeof x === 'number' && !isFinite(x)); }
function fmt(x, digits, suffix, prefix) {
  return typeof x === 'number' && isFinite(x) ? (prefix || '') + x.toFixed(digits || 0) + (suffix || '') : UNAVAILABLE;
}
function pct(x, digits) { return fmt(x, digits === undefined ? 1 : digits, '%'); }
function outOf100(x) { return fmt(x, Number.isInteger(x) ? 0 : 1, '/100'); }
function signedPct(x, digits) { return has(x) ? (x > 0 ? '+' : '') + pct(x, digits) : UNAVAILABLE; }
function yesNo(x, yes, no) { return x === true ? (yes || 'Yes') : x === false ? (no || 'No') : UNAVAILABLE; }
function label(x) { return has(x) && x !== '' ? String(x) : UNAVAILABLE; }
function esc(s) {
  return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
// A copy of a row that is safe to join into page markup.
function escRow(row) {
  var out = {};
  Object.keys(row).forEach(function (k) {
    var v = row[k];
    out[k] = typeof v === 'string' ? esc(v) : Array.isArray(v) ? v.map(function (x) { return typeof x === 'string' ? esc(x) : x; }) : v;
  });
  return out;
}
function money(x) {
  if (!has(x) || x < 0) return UNAVAILABLE;
  return x >= 1e9 ? '$' + (x / 1e9).toFixed(1) + 'B' : x >= 1e6 ? '$' + (x / 1e6).toFixed(0) + 'M' : '$' + Math.round(x).toLocaleString('en-US');
}
// pick(value, [[75,'green'],[60,'cyan']], 'amber', 'muted') — the last argument is the unknown colour.
function pick(x, steps, below, unknown) {
  if (!has(x)) return unknown;
  for (var i = 0; i < steps.length; i++) if (x >= steps[i][0]) return steps[i][1];
  return below;
}
function stnTier(x) { return pick(x, [[65, 'HIGH'], [35, 'MED']], 'LOW', null); }
// Countdown text that respects windows: never counts down to an invented day.
function countdown(e, today) {
  if (e.date_precision === 'unknown' || !e.date_from) return { days: null, text: UNAVAILABLE, past: false };
  var a = daysUntil(e.date_from, today), b = daysUntil(e.date_to, today);
  if (b < 0) return { days: b, text: 'Date passed', past: true };
  if (e.date_precision === 'day') return { days: a, text: a + 'd', past: false };
  return { days: Math.max(a, 0), text: 'window', past: false };
}
// Does the event's day or window overlap the next n days?
function within(e, n, today) {
  if (!e.date_from) return false;
  return daysUntil(e.date_to, today) >= 0 && daysUntil(e.date_from, today) <= n;
}

// ── Sorting: unknowns always last, in either direction ────────────────────
function compare(a, b, dir) {
  var x = has(a) && a !== '', y = has(b) && b !== '';
  if (!x || !y) return x === y ? 0 : x ? -1 : 1;
  var c = typeof a === 'string' ? a.localeCompare(b) : a - b;
  return dir === 'desc' ? -c : c;
}
function by(key, dir) {
  var get = typeof key === 'function' ? key : function (r) { return r[key]; };
  return function (a, b) { return compare(get(a), get(b), dir); };
}
// Mean over known values, with its denominator.
function mean(rows, key) {
  var v = rows.map(function (r) { return r[key]; }).filter(has);
  return { value: v.length ? v.reduce(function (s, x) { return s + x; }, 0) / v.length : null, n: v.length, of: rows.length };
}

// ── Track-record provenance ───────────────────────────────────────────────
// "live" needs a stored issue time strictly before the decision day. Anything
// else is unverified; created_at is insertion time and proves nothing.
function provenance(row, decisionKey) {
  if (row.record_kind === 'reconstructed' || row.reconstructed === true) return 'reconstructed';
  var issued = row.issued_at || row.predicted_at || row.scored_at, day = String(row[decisionKey || 'pdufa_date'] || '').slice(0, 10);
  if (!issued || !validDay(day) || isNaN(Date.parse(issued))) return 'unverified';
  return new Date(issued).toISOString().slice(0, 10) < day ? 'live' : 'after_decision';
}

return { VERSION: VERSION, UNAVAILABLE: UNAVAILABLE, SCALE: SCALE,
  FIELDS: { probability: PROBABILITY, numeric: NUMERIC, boolean: BOOLEAN, category: CATEGORY, list: LISTS },
  number: number, bool: bool, category: category, text: text, probability: probability, when: when,
  validDay: validDay, daysUntil: daysUntil, countdown: countdown, within: within, event: event, recordKey: recordKey, drugNamed: drugNamed, has: has,
  fmt: fmt, pct: pct, outOf100: outOf100, signedPct: signedPct, yesNo: yesNo, label: label, money: money, esc: esc, escRow: escRow,
  pick: pick, stnTier: stnTier, compare: compare, by: by, mean: mean, provenance: provenance };
});
