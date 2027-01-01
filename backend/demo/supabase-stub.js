// Local stand-in for supabase-js. Talks only to the demo server.
window.supabase = { createClient: function () {
  var KEY = 'sc-demo-session';
  async function post(path, body) {
    var s = JSON.parse(localStorage.getItem(KEY) || 'null');
    var r = await fetch('/__demo/' + path, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + (s ? s.access_token : '') }, body: JSON.stringify(body) });
    return r.json();
  }
  function from(table) {
    var q = { table: table, filters: [], order: [] }, b = {};
    b.select = function (c) { q.select = c || '*'; return b; };
    ['eq', 'neq', 'gt', 'gte', 'lt', 'lte', 'in', 'is'].forEach(function (op) { b[op] = function (c, v) { q.filters.push([c, op, v]); return b; }; });
    b.not = function (c, op, v) { q.filters.push([c, 'not.' + op, v]); return b; };
    b.match = function (o) { Object.keys(o).forEach(function (k) { b.eq(k, o[k]); }); return b; };
    b.order = function (c, o) { q.order.push([c, !(o && o.ascending === false)]); return b; };
    b.limit = function (n) { q.limit = n; return b; };
    b.single = b.maybeSingle = function () { q.single = true; return b; };
    b.then = function (ok, bad) { return post('query', q).then(ok, bad); };
    return b;
  }
  var auth = {
    getSession: async function () { return { data: { session: JSON.parse(localStorage.getItem(KEY) || 'null') }, error: null }; },
    getUser: async function () { var s = JSON.parse(localStorage.getItem(KEY) || 'null'); return { data: { user: s && s.user }, error: null }; },
    signInWithPassword: async function (c) { var r = await post('login', c); if (r.data) localStorage.setItem(KEY, JSON.stringify(r.data.session)); return r.data ? r : { data: {}, error: r.error }; },
    signUp: async function (c) { return post('signup', c); },
    signOut: async function () { localStorage.removeItem(KEY); return { error: null }; },
    resend: async function () { return { error: null }; }, resetPasswordForEmail: async function () { return { error: null }; }, updateUser: async function () { return { data: {}, error: null }; },
    onAuthStateChange: function () { return { data: { subscription: { unsubscribe: function () {} } } }; }
  };
  return { from: from, auth: auth, rpc: function (name, args) { return post('rpc', { name: name, args: args }); } };
} };
