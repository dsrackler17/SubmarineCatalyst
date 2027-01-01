// Which stored rows a reviewer has matched to a primary source. Without an answer
// from the server no label is shown, so silence is never read as "checked".
(function () {
  'use strict';
  var C = window.SC_CONTRACT, known = null;
  window.SC_VERIFY = {
    load: async function () {
      if (!window.SC_FLAGS || window.SC_FLAGS.verification !== true) return false;
      var sb = getSupabase(), r = sb && await sb.rpc('sc_record_status', {});
      known = r && !r.error && r.data ? r.data : null;
      return !!known;
    },
    apply: function (rows) {
      if (known) rows.forEach(function (r) {
        if (!r._record_key) return;
        var k = r._entity + '|' + r._record_key;
        r._verified = known.records[k] || { state: 'unverified' };
        if (known.form_483.indexOf(k) >= 0) r.cmo_audit_flag = true;
      });
      return rows;
    },
    badge: function (r) {
      var v = r._verified;
      if (!v) return '';
      var look = { verified: ['✓ Source checked', 'var(--accent2)'], disputed: ['Disputed', 'var(--red)'], unverified: ['Source not checked', 'var(--muted)'] }[v.state];
      var css = 'font-family:var(--mono);font-size:0.62rem;color:' + look[1] + ';text-decoration:none;white-space:nowrap;';
      return v.url && /^https:\/\//.test(v.url) ? '<a class="sc-verify" style="' + css + 'text-decoration:underline;" target="_blank" rel="noopener" href="' + C.esc(v.url) + '" title="' + C.esc(v.locator) + '" onclick="event.stopPropagation()">' + look[0] + '</a>'
        : '<span class="sc-verify" style="' + css + '">' + look[0] + '</span>';
    }
  };
})();
