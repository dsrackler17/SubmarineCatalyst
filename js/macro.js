// Renders macro.html, commodity.html, currency.html and indicator.html.
(function () {
  'use strict';
  var P = window.SC_PAGE, M = window.SC_MACRO, h = P.h, page = document.getElementById('app').dataset.page;
  var ICON = { ok: '●', delayed: '▲', partial: '◐', missing: '○' };
  var badge = function (s) { return h('span', { cls: 'n-badge n-' + s.code }, ICON[s.code] + ' ' + s.text); };
  // Monthly values carry a month, not a day.
  function day(it, d) { return it.every === 'month' ? new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' }) : P.when(d); }
  function retrieved(b) { return b.parts.map(function (p) { return p.retrieved_at; }).sort().pop(); }
  function banner(data) {
    return data.mode === 'sample' && h('p', { cls: 'n-sample', role: 'note' }, 'SAMPLE DATA. Local demo only. These are old public values from the research kit, not a live feed.');
  }
  // Paths break where a value is missing. Nothing is drawn across the gap.
  function path(points, x, y) {
    var d = '', pen = false;
    points.forEach(function (p, i) { if (p[1] === null) { pen = false; return; } d += (pen ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[1]).toFixed(1); pen = true; });
    return d;
  }
  function scale(points, height, top, bottom) {
    var v = M.known(points).map(function (p) { return p[1]; }), lo = Math.min.apply(null, v), hi = Math.max.apply(null, v), pad = (hi - lo || Math.abs(hi) || 1) * 0.06;
    lo -= pad; hi += pad;
    return { lo: lo, hi: hi, y: function (q) { return top + (hi - q) / (hi - lo) * (height - top - bottom); } };
  }
  function spark(points, name) {
    var s = scale(points, 48, 3, 3), n = points.length;
    return h('svg', { viewBox: '0 0 240 48', cls: 'n-spark', role: 'img', 'aria-label': name + ', last year of values', preserveAspectRatio: 'none' },
      h('path', { d: path(points, function (i) { return i / Math.max(1, n - 1) * 240; }, s.y), cls: 'n-line', 'vector-effect': 'non-scaling-stroke' }));
  }
  function lastYear(points) {
    var k = M.known(points), end = k.length && Date.parse(k[k.length - 1][0]);
    return points.filter(function (p) { return Date.parse(p[0]) >= end - 366 * 864e5; });
  }

  function card(id, data) {
    var b = M.build(id, data), it = b.item, s = M.status(b, data.health, Date.now()), k = M.known(b.points), last = k[k.length - 1];
    return h('article', { cls: 'n-card' },
      h('header', {}, h('h2', {}, h('a', { href: M.href(id) }, it.title)), badge(s)),
      h('p', { cls: 'n-kind' }, it.kind),
      h('p', { cls: 'n-value' }, last ? M.fmt(last[1], it.digits) : 'Unavailable', last && h('span', {}, it.units)),
      last ? spark(lastYear(b.points), it.title) : h('p', { cls: 'n-note' }, 'No stored values for ' + b.absent.join(' and ') + '.'),
      last && h('dl', {},
        h('div', {}, h('dt', {}, 'Since previous ' + it.every), h('dd', {}, M.signed(M.change(b.points, 1, it.change), it))),
        h('div', {}, h('dt', {}, 'Over one year'), h('dd', {}, M.signed(M.yearChange(b.points, it.change), it))),
        h('div', {}, h('dt', {}, M.dated(it)), h('dd', {}, day(it, last[0]))),
        h('div', {}, h('dt', {}, 'Retrieved'), h('dd', {}, P.when(retrieved(b))))),
      s.detail && h('p', { cls: 'n-note' }, s.detail));
  }

  function chart(points, it) {
    var W = Math.max(320, Math.min(1100, document.getElementById('app').clientWidth - 34)), H = W < 500 ? 240 : 320, L = 8, R = 64, T = 14, B = 26, n = points.length;
    var s = scale(points, H, T, B), x = function (i) { return L + (n < 2 ? 0.5 : i / (n - 1)) * (W - L - R); };
    var svg = h('svg', { viewBox: '0 0 ' + W + ' ' + H, cls: 'n-chart', tabindex: '0', role: 'img', 'aria-label': it.title + ' in ' + it.units + '. Use the arrow keys to read values. The full table is below.' });
    var axis = M.ticks(s.lo, s.hi);
    axis.at.forEach(function (v) {
      svg.append(h('line', { x1: L, x2: W - R, y1: s.y(v), y2: s.y(v), cls: 'n-grid' }), h('text', { x: W - R + 8, y: s.y(v) + 4, cls: 'n-tick' }, M.fmt(v, axis.digits)));
    });
    if (s.lo < 0 && s.hi > 0) svg.append(h('line', { x1: L, x2: W - R, y1: s.y(0), y2: s.y(0), cls: 'n-zero' }), h('text', { x: L + 4, y: s.y(0) - 5, cls: 'n-tick' }, 'Zero'));
    [0, 0.5, 1].forEach(function (f) {
      svg.append(h('text', { x: L + f * (W - L - R), y: H - 6, cls: 'n-tick', 'text-anchor': f === 0 ? 'start' : f === 1 ? 'end' : 'middle' }, day(it, points[Math.round(f * (n - 1))][0])));
    });
    svg.append(h('path', { d: path(points, x, s.y), cls: 'n-line' }));
    var hair = h('line', { y1: T, y2: H - B, cls: 'n-hair' }), dot = h('circle', { r: 4, cls: 'n-dot' }), tip = h('div', { cls: 'n-tip', role: 'status', hidden: true }), at = n - 1;
    hair.style.display = dot.style.display = 'none';
    svg.append(hair, dot);
    function read(i) {
      at = Math.max(0, Math.min(n - 1, i));
      var p = points[at], ok = p[1] !== null;
      hair.style.display = ''; dot.style.display = ok ? '' : 'none';
      hair.setAttribute('x1', x(at)); hair.setAttribute('x2', x(at));
      if (ok) { dot.setAttribute('cx', x(at)); dot.setAttribute('cy', s.y(p[1])); }
      tip.hidden = false; tip.replaceChildren(h('strong', {}, M.fmt(p[1], it.digits)), h('span', {}, day(it, p[0])));
      tip.style.left = Math.min(Math.max(x(at) / W * 100, 12), 82) + '%';
    }
    function hide() { hair.style.display = dot.style.display = 'none'; tip.hidden = true; }
    svg.addEventListener('pointermove', function (e) { var r = svg.getBoundingClientRect(); read(Math.round(((e.clientX - r.left) / r.width * W - L) / (W - L - R) * (n - 1))); });
    svg.addEventListener('pointerleave', hide); svg.addEventListener('blur', hide);
    svg.addEventListener('focus', function () { read(n - 1); });
    svg.addEventListener('keydown', function (e) { var d = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20 }[e.key]; if (d) { e.preventDefault(); read(at + d); } });
    return h('div', { cls: 'n-plot' }, svg, tip);
  }

  function detail(id, data) {
    var b = M.build(id, data), it = b.item, s = M.status(b, data.health, Date.now()), k = M.known(b.points), last = k[k.length - 1];
    document.title = it.title + ' — Submarine Catalyst';
    var head = [banner(data), h('a', { cls: 'n-back', href: '/macro.html' }, '← All macro data'), h('div', { cls: 'n-head' }, h('h1', {}, it.title), badge(s)), h('p', { cls: 'n-lead' }, it.kind + '. ' + it.about)];
    if (!last) return P.show.apply(null, head.concat(h('div', { cls: 'n-state' }, h('h2', {}, 'Unavailable'), h('p', {}, 'No stored values for ' + b.absent.join(' and ') + '. Nothing is estimated in their place.'))));
    var box = h('section', { cls: 'n-card', 'aria-label': 'Chart' }), ranges = [['1Y', 366], ['5Y', 1827], ['All', 1e6]], end = Date.parse(last[0]);
    var bar = h('div', { cls: 'n-ranges', role: 'group', 'aria-label': 'Date range' }, ranges.map(function (r, i) { return h('button', { type: 'button', onclick: function () { draw(i); } }, r[0]); }));
    function draw(i) {
      [].forEach.call(bar.children, function (c, j) { c.setAttribute('aria-pressed', i === j); });
      var pts = b.points.filter(function (p) { return Date.parse(p[0]) >= end - ranges[i][1] * 864e5; }), rows = pts.slice(-400).reverse();
      box.replaceChildren(h('p', { cls: 'n-note' }, it.units), chart(pts, it),
        h('details', {}, h('summary', {}, 'Show values as a table'), pts.length > rows.length && h('p', { cls: 'n-note' }, 'Newest ' + rows.length + ' of ' + pts.length + ' rows.'),
          h('div', { cls: 'n-scroll', tabindex: '0', role: 'region', 'aria-label': 'Table of values' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Date'), h('th', { scope: 'col' }, it.units))),
            h('tbody', {}, rows.map(function (p) { return h('tr', {}, h('td', {}, p[0]), h('td', {}, M.fmt(p[1], it.digits))); }))))));
    }
    var step = M.steps(it.every), span = step.span, u = M.usual(b.points, span, it.change), pct = it.change === 'pct' ? '%' : ' ' + it.units, dg = it.change === 'pct' ? 2 : it.digits;
    var row = function (a, v) { return h('div', {}, h('dt', {}, a), h('dd', {}, v)); };
    P.show.apply(null, head.concat([
      h('p', { cls: 'n-value n-big' }, M.fmt(last[1], it.digits), h('span', {}, it.units)), s.detail && h('p', { cls: 'n-note' }, s.detail), bar, box,
      h('div', { cls: 'n-grid2' },
        h('section', { cls: 'n-card' }, h('h2', {}, 'Changes'), h('dl', {}, step.at.map(function (n) { return row(n === 1 ? 'Since previous ' + it.every : 'Over ' + n + ' ' + step.word, M.signed(M.change(b.points, n, it.change), it)); }),
          row('Over one year', M.signed(M.yearChange(b.points, it.change), it)))),
        h('section', { cls: 'n-card' }, h('h2', {}, 'Usual range'), h('p', {}, u ? 'Eight in ten past changes over ' + span + ' ' + step.word + ' were between ' + M.fmt(u.low, dg) + pct + ' and ' + (u.high > 0 ? '+' : '') + M.fmt(u.high, dg) + pct + '.' : 'Not enough history to show a range.'),
          h('p', { cls: 'n-note' }, (u ? 'Based on ' + u.n.toLocaleString('en-US') + ' overlapping periods. ' : '') + 'This describes the past. It is not a forecast, and no forecast is published.')),
        h('section', { cls: 'n-card' }, h('h2', {}, 'Coverage'), h('dl', {}, row('Values', k.length.toLocaleString('en-US') + ' of ' + b.offered.toLocaleString('en-US') + ' dates'), row(it.series.length > 1 || it.calc ? 'Dates without a match' : 'Dates without a value', b.missing.toLocaleString('en-US')), row('First', day(it, k[0][0])), row('Latest: ' + M.dated(it).toLowerCase(), day(it, last[0])))),
        h('section', { cls: 'n-card' }, h('h2', {}, 'Source'), h('dl', {}, row('Retrieved', P.when(retrieved(b), true)), b.parts.map(function (p, i) { return row(it.series[i], h('a', { href: p.url, rel: 'noopener', target: '_blank' }, 'Original source')); })), h('p', { cls: 'n-note' }, it.notice)))]));
    draw(0);
  }

  P.start('macro', async function () {
    var id = new URLSearchParams(location.search).get('id');
    if (page !== 'macro' && !(Object.prototype.hasOwnProperty.call(M.ITEMS, id) && M.href(id).indexOf('/' + page + '.html?') === 0)) return P.state('Page not found', 'There is no series with that name.', ['/macro.html', 'All macro data']);
    var ids = page === 'macro' ? Object.keys(M.ITEMS) : [id], series = Array.from(new Set(ids.reduce(function (a, i) { return a.concat(M.ITEMS[i].series); }, [])));
    // The server answers at most 12 series a call.
    var parts = [];
    for (var i = 0; i < series.length; i += 12) parts.push(P.rpc('sc_macro_series', { p_series: series.slice(i, i + 12), p_from: page === 'macro' ? new Date(Date.now() - 3 * 366 * 864e5).toISOString().slice(0, 10) : null }));
    parts = await Promise.all(parts);
    var data = Object.assign({}, parts[0], { series: Object.assign.apply(null, [{}].concat(parts.map(function (p) { return p.series; }))) });
    if (page !== 'macro') return detail(id, data);
    P.show.apply(null, [banner(data), h('h1', {}, 'Macro data'), h('p', { cls: 'n-lead' }, 'Energy, currency, interest rate and economic reference data. Descriptive only.')].concat(M.GROUPS.map(function (g) {
      return h('section', { 'aria-label': g[1] }, h('h2', { cls: 'n-group' }, g[1]), h('div', { cls: 'n-cards' }, ids.filter(function (i) { return M.ITEMS[i].group === g[0]; }).map(function (i) { return card(i, data); })));
    })));
  });
})();
