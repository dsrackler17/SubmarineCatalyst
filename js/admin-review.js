(function () {
  'use strict';
  var P = window.SC_PAGE, h = P.h;
  var ORIGIN = { llm: 'Read by a model', parser: 'Read by a parser', legacy_override: 'Old page override', subscriber_report: 'Subscriber report', import: 'Import' };
  var KIND = { field: 'One field', crl: 'CRL record', record: 'Existing row' };
  var field = function (id, label, attrs) { return h('div', {}, h('label', { for: id }, label), h('input', Object.assign({ id: id }, attrs))); };

  function title(c) {
    var p = c.payload;
    if (c.kind === 'crl') return 'CRL record: ' + (p.ticker ? p.ticker + ' · ' + p.drug + ' · ' + p.crl_date : p.crl_key);
    if (c.kind === 'record') return 'Existing row: ' + [p.ticker, p.drug, p.date].filter(Boolean).join(' · ');
    return c.kind === 'field' ? p.entity_key + ': ' + p.field : p.event_key;
  }

  function card(c) {
    var i = 'c' + c.id + '-', p = c.payload, msg = h('p', { cls: 'n-note', role: 'status' });
    var ok = c.url && c.locator && c.published_at;
    var evidence = h('details', { open: !ok }, h('summary', {}, ok ? 'Replace the evidence' : 'Add evidence (needed to approve)'),
      field(i + 'url', 'Source URL', { type: 'url', pattern: 'https://.*' }), field(i + 'loc', 'Where in the source', { type: 'text' }), field(i + 'pub', 'Published (UTC)', { type: 'datetime-local' }), field(i + 'quote', 'Exact quote', { type: 'text', maxlength: 500 }));
    var reason = h('textarea', { id: i + 'why', rows: 2, minlength: 5 });
    async function act(a) {
      var g = function (k) { return document.getElementById(i + k).value.trim(); }, ev = null;
      if (g('url') || g('loc') || g('pub')) ev = { url: g('url'), locator: g('loc'), published_at: g('pub') ? g('pub') + 'Z' : null, quote: g('quote') || null, confidence_reason: 'Checked by a reviewer' };
      [].forEach.call(acts.children, function (b) { b.disabled = true; });
      try { await P.rpc('sc_review_decide', { p_candidate: c.id, p_action: a, p_reason: reason.value, p_evidence: ev }); await load(); }
      catch (x) { msg.textContent = 'Not saved: ' + x.message; [].forEach.call(acts.children, function (b) { b.disabled = false; }); }
    }
    var acts = h('div', { cls: 'n-acts' }, [['approve', c.kind === 'record' ? 'Source matches every claim' : 'Approve and publish'], ['dispute', 'Mark disputed'], ['reject', 'Reject']].map(function (a) { return h('button', { type: 'button', cls: 'n-btn', onclick: function () { act(a[0]); } }, a[1]); }));
    return h('article', { cls: 'n-card' }, h('header', {}, h('h3', {}, title(c)), h('span', { cls: 'n-badge' }, ORIGIN[c.origin])),
      h('dl', {}, Object.keys(p).filter(function (k) { return p[k] !== null; }).map(function (k) { return h('div', {}, h('dt', {}, k.replace(/_/g, ' ')), h('dd', {}, typeof p[k] === 'object' ? JSON.stringify(p[k]) : p[k])); })),
      c.quoted_text && h('blockquote', {}, c.quoted_text),
      h('p', { cls: 'n-note' }, c.url ? h('a', { href: c.url, target: '_blank', rel: 'noopener' }, 'Open source') : 'No source recorded', c.locator ? ' · ' + c.locator : '', c.published_at ? ' · Published ' + P.when(c.published_at, true) : '', ' · ' + c.parser_version),
      evidence, h('label', { for: i + 'why' }, 'Reason'), reason, acts, msg);
  }
  function table(title, rows, cols) {
    return h('section', { cls: 'n-card' }, h('h2', {}, title), rows.length ? h('div', { cls: 'n-scroll', tabindex: '0', role: 'region', 'aria-label': title }, h('table', {}, h('thead', {}, h('tr', {}, cols.map(function (c) { return h('th', { scope: 'col' }, c[1]); }))),
      h('tbody', {}, rows.map(function (r) { return h('tr', {}, cols.map(function (c) { var v = r[c[0]]; return h('td', {}, v === null || v === undefined ? '—' : c[2] ? P.when(v, true) : v); })); })))) : h('p', { cls: 'n-note' }, 'None.'));
  }
  async function load() {
    var both = await Promise.all([P.rpc('sc_review_queue', { p_state: 'open', p_limit: 100 }), P.rpc('sc_verification_coverage', {}).catch(function () { return []; })]), q = both[0];
    P.show(h('h1', {}, 'Review queue'), h('p', { cls: 'n-lead' }, 'Nothing here is visible to subscribers until it is approved.'),
      h('h2', {}, 'Waiting (' + (q.candidates.length === 100 ? 'first 100' : q.candidates.length) + ')'), q.candidates.length ? h('div', { cls: 'n-queue' }, q.candidates.map(card)) : h('p', { cls: 'n-state' }, 'The queue is empty.'),
      table('Source check of existing rows', both[1], [['entity', 'Table'], ['records', 'Rows'], ['verified', 'Source checked'], ['disputed', 'Disputed'], ['not_queued', 'Not in the queue'], ['no_drug_name', 'No drug name']]),
      table('Sources', q.health, [['source', 'Source'], ['last_status', 'Last status'], ['last_success', 'Last success', 1], ['rows_rejected_30d', 'Rejected, 30 days'], ['failures_in_a_row', 'Failures in a row'], ['next_retry_at', 'Next retry', 1], ['last_error', 'Last error']]),
      table('Subscriber reports', q.disputes, [['event_key', 'Event'], ['reason', 'Report'], ['status', 'Status'], ['at', 'Received', 1]]),
      table('Quarantine', q.quarantine, [['source', 'Source'], ['reason', 'Reason'], ['rows', 'Rows'], ['at', 'Received', 1]]));
  }
  P.start('review', load);
})();
