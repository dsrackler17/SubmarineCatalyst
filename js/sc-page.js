// Shared start-up for the flagged pages: flag, sign-in, and one way to call the
// database. All text goes in through textContent, never as HTML.
(function () {
  'use strict';
  var app = document.getElementById('app');

  function h(tag, attrs) {
    var svg = /^(svg|path|line|text|circle|rect|g|title)$/.test(tag) && tag !== 'title';
    var el = svg ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v);
      else if (k === 'href') { if (/^(https:\/\/|\/(?!\/)|#)/.test(v)) el.setAttribute('href', v); }
      else el.setAttribute(k === 'cls' ? 'class' : k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) [].concat(arguments[i]).forEach(function (c) {
      if (c != null && c !== false) el.appendChild(c.nodeType ? c : document.createTextNode(String(c)));
    });
    return el;
  }
  function show() { app.replaceChildren.apply(app, [].slice.call(arguments).filter(Boolean)); app.removeAttribute('aria-busy'); }
  function state(title, text, link) {
    show(h('div', { cls: 'n-state', role: 'status' }, h('h1', {}, title), h('p', {}, text), link && h('a', { cls: 'n-btn', href: link[0] }, link[1])));
  }
  function when(ts, time) {
    if (!ts) return 'Unavailable';
    var d = new Date(String(ts).length === 10 ? ts + 'T00:00:00Z' : ts);
    if (isNaN(d)) return 'Unavailable';
    var s = d.toLocaleDateString('en-US', { timeZone: 'UTC', year: 'numeric', month: 'short', day: 'numeric' });
    return time ? s + ', ' + d.toISOString().slice(11, 16) + ' UTC' : s;
  }

  async function rpc(name, args) {
    var r = await getSupabase().rpc(name, args || {});
    if (r.error) { var e = new Error(r.error.message); e.code = r.error.code; throw e; }
    // Sample values may only ever appear on a developer's own machine.
    if (r.data && r.data.mode === 'sample' && !/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) throw new Error('Sample data refused');
    return r.data;
  }

  async function start(flag, run) {
    if (!window.SC_FLAGS || window.SC_FLAGS[flag] !== true) return state('Not available yet', 'This page is not open.', ['/dashboard.html', 'Go to the dashboard']);
    var session = await scGetSession();
    if (!session) return state('Sign in to continue', 'This page is for subscribers.', ['/login.html', 'Sign in']);
    try { await run(session); } catch (e) {
      if (e.code === '42501' && /Administrator/.test(e.message)) state('Administrators only', 'Your account cannot review records.', ['/dashboard.html', 'Go to the dashboard']);
      else if (e.code === '42501') state('Subscription needed', 'This page is part of the subscription.', ['/signup.html', 'See the plan']);
      else {
        console.error('[SC]', e);
        state('Data could not be loaded', 'Nothing is shown in its place. Try again in a few minutes.');
        app.firstChild.appendChild(h('button', { cls: 'n-btn', type: 'button', onclick: function () { location.reload(); } }, 'Try again'));
      }
    }
  }
  window.SC_PAGE = { h: h, show: show, state: state, when: when, rpc: rpc, start: start };
})();
