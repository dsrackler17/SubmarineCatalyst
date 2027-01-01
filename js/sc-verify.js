// Which stored rows a reviewer has matched to a primary source. Without an answer
// from the server no label is shown, so silence is never read as "checked".
(function () {
  'use strict';
  var C = window.SC_CONTRACT, known = null, dates = [];
  // An approved date replaces the stored one only when exactly one reviewed event has
  // this ticker, drug name and event type. Anything less certain is left alone.
  function reviewedDate(r) {
    // The site stores an application type (NDA, sBLA, NDA Resubmission) for an FDA action date.
    var type = String(r.type || '').toLowerCase(); if (/^s?(nda|bla)\b/.test(type)) type = 'pdufa';
    var name = String(r.drug || '').trim().toLowerCase(), hit = dates.filter(function (d) {
      return type === d.event_type && (d.tickers || []).indexOf(r.ticker) >= 0 && (d.names || []).indexOf(name) >= 0;
    });
    if (!name || r._date_was !== undefined || hit.length !== 1 || (hit[0].from === r.date_from && (hit[0].to || hit[0].from) === r.date_to)) return;
    var d = hit[0], to = d.to || d.from, w = C.when(to === d.from ? { date: d.from } : { date_from: d.from, date_to: to });
    if (w.precision === 'unknown') return;
    r._date_was = r.date_label; r._date_source = d;
    r.date_precision = w.precision; r.date_from = w.from; r.date_to = w.to; r.date_label = w.label; r.date = w.precision === 'day' ? w.from : null;
  }
  function link(v, words, colour) {
    var css = 'font-family:var(--mono);font-size:0.62rem;color:' + colour + ';text-decoration:none;white-space:nowrap;';
    return v.url && /^https:\/\//.test(v.url) ? '<a class="sc-verify" style="' + css + 'text-decoration:underline;" target="_blank" rel="noopener" href="' + C.esc(v.url) + '" title="' + C.esc(v.locator) + '" onclick="event.stopPropagation()">' + words + '</a>'
      : '<span class="sc-verify" style="' + css + '">' + words + '</span>';
  }
  window.SC_VERIFY = {
    load: async function () {
      if (!window.SC_FLAGS || window.SC_FLAGS.verification !== true) return false;
      var sb = getSupabase(), r = sb && await sb.rpc('sc_record_status', {});
      known = r && !r.error && r.data ? r.data : null;
      r = sb && await sb.rpc('sc_reviewed_dates', {});
      dates = r && !r.error && r.data || [];
      return !!known;
    },
    apply: function (rows) {
      if (known) rows.forEach(function (r) {
        if (!r._record_key) return;
        var k = r._entity + '|' + r._record_key;
        r._verified = known.records[k] || { state: 'unverified' };
        if (known.form_483.indexOf(k) >= 0) r.cmo_audit_flag = true;
        reviewedDate(r);
      });
      return rows;
    },
    badge: function (r) {
      var v = r._verified, s = r._date_source;
      if (!v) return '';
      if (s) return link(s, '✓ Date from source', 'var(--accent2)') + '<span class="sc-verify" style="font-family:var(--mono);font-size:0.62rem;color:var(--muted);"> · was ' + C.esc(r._date_was || 'not stored') + '</span>';
      var look = { verified: ['✓ Source checked', 'var(--accent2)'], disputed: ['Disputed', 'var(--red)'], unverified: ['Source not checked', 'var(--muted)'] }[v.state];
      return link(v, look[0], look[1]);
    }
  };
})();
