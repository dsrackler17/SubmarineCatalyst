(function () {
  'use strict';
  var P = window.SC_PAGE, h = P.h;
  var NAME = { new: 'New', extended: 'Extended', moved_earlier: 'Moved earlier', corrected: 'Corrected', disputed: 'Disputed', resolved: 'Resolved', withdrawn: 'Withdrawn' };
  var ICON = { new: '+', extended: '→', moved_earlier: '←', corrected: '✎', disputed: '?', resolved: '✓', withdrawn: '×' };
  var BASIS = { confirmed: 'Confirmed', company_guided: 'Company guidance', estimated: 'Estimate' };
  var TYPE = { pdufa: 'PDUFA date', fda_decision: 'FDA decision', primary_completion: 'Trial primary completion', adcom: 'Advisory committee' };
  function target(a, b) { return !a ? 'Date unavailable' : a === b ? P.when(a) : 'Window: ' + P.when(a) + ' to ' + P.when(b); }

  function item(r) {
    var days = r.last_verified_filing ? Math.floor((Date.now() - Date.parse(r.last_verified_filing)) / 864e5) : null;
    var moved = r.previous_from && (r.previous_from !== r.target_from || r.previous_to !== r.target_to);
    var msg = h('p', { cls: 'n-note', role: 'status' }), box = h('textarea', { id: 'why-' + r.event_key + r.known_at, rows: 3, minlength: 10, maxlength: 2000, required: true });
    var send = h('button', { cls: 'n-btn', type: 'submit' }, 'Send report');
    var form = h('form', { onsubmit: async function (e) {
      e.preventDefault(); send.disabled = true;
      try { await P.rpc('sc_report_issue', { p_event_key: r.event_key, p_reason: box.value }); msg.textContent = 'Report received. A reviewer will check it.'; box.value = ''; }
      catch (x) { msg.textContent = 'Report not sent: ' + x.message; }
      send.disabled = false;
    } }, h('label', { for: box.id }, 'What looks wrong?'), box, send, msg);
    return h('li', { cls: 'n-card' },
      h('header', {}, h('h2', {}, [r.ticker || 'Ticker unavailable', r.asset || 'Drug name unavailable'].join(' · ')), h('span', { cls: 'n-badge n-k-' + r.change_kind }, ICON[r.change_kind] + ' ' + NAME[r.change_kind])),
      h('p', { cls: 'n-kind' }, (TYPE[r.event_type] || r.event_type) + ' · ' + (r.indication || 'Indication unavailable') + ' · Cycle ' + r.cycle),
      h('p', { cls: 'n-when' }, target(r.target_from, r.target_to)),
      moved && h('p', { cls: 'n-note' }, 'Was: ' + target(r.previous_from, r.previous_to)), r.note && h('p', {}, r.note),
      h('dl', {}, h('div', {}, h('dt', {}, 'Basis'), h('dd', {}, BASIS[r.basis])), h('div', {}, h('dt', {}, 'Recorded'), h('dd', {}, P.when(r.known_at))),
        h('div', {}, h('dt', {}, 'Last verified filing'), h('dd', {}, days === null ? 'None' : P.when(r.last_verified_filing) + ' (' + days + ' days ago)')),
        h('div', {}, h('dt', {}, 'Evidence'), h('dd', {}, h('a', { href: r.url, target: '_blank', rel: 'noopener' }, 'Open source'), ' ', r.locator || ''))),
      h('details', {}, h('summary', {}, 'Report a problem'), form));
  }
  P.start('changes', async function () {
    var rows = await P.rpc('sc_event_changes', { p_limit: 200 }), list = h('ol', { cls: 'n-time' }), kind = 'all';
    var bar = h('div', { cls: 'n-ranges', role: 'group', 'aria-label': 'Kind of change' }, [['all', 'All']].concat(Object.keys(NAME).filter(function (k) { return rows.some(function (r) { return r.change_kind === k; }); }).map(function (k) { return [k, NAME[k]]; })).map(function (k) {
      return h('button', { type: 'button', 'data-k': k[0], onclick: function () { kind = k[0]; draw(); } }, k[1]);
    }));
    function draw() {
      [].forEach.call(bar.children, function (c) { c.setAttribute('aria-pressed', c.dataset.k === kind); });
      list.replaceChildren.apply(list, rows.filter(function (r) { return kind === 'all' || r.change_kind === kind; }).map(item));
    }
    draw();
    P.show(h('h1', {}, 'What changed?'), h('p', { cls: 'n-lead' }, 'Reviewed changes to regulatory dates, newest first. As of ' + P.when(new Date().toISOString(), true) + '.'),
      rows.length ? bar : h('p', { cls: 'n-state' }, 'No reviewed changes yet.'), list);
  });
})();
