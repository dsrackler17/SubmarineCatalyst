// Local demo of the site. Binds to 127.0.0.1 only. Serves the public files as the
// host would, with a local database, test accounts and a fake checkout. No request
// reaches Supabase, Stripe, Polygon or Finnhub.
//   node backend/demo/server.mjs [port]      (PG* set by db.sh; flags on unless SC_FLAGS=off)
import http from 'node:http';
import { execFile } from 'node:child_process';
import { readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { makeHandler } from '../functions/market-data/handler.mjs';
import { fakeProvider } from './market.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.resolve(HERE, '../..'), PORT = Number(process.argv[2] || 8787), SELF = `http://127.0.0.1:${PORT}`;
if (!(process.env.PGHOST || '').startsWith('/')) { console.error('Set PG* from backend/demo/db.sh start. Only a local socket is accepted.'); process.exit(2); }
const USERS = { 'paid@example.test': 1, 'expired@example.test': 2, 'free@example.test': 3, 'admin@example.test': 4 };
const id = n => `00000000-0000-4000-8000-00000000000${n}`;
const IGNORE = (await readFile(path.join(ROOT, '.assetsignore'), 'utf8')).split('\n').filter(l => l && !l.startsWith('#'));
const TYPES = { html: 'text/html; charset=utf-8', js: 'text/javascript', css: 'text/css', svg: 'image/svg+xml', png: 'image/png', jpg: 'image/jpeg', xml: 'text/xml', txt: 'text/plain' };
const CSP = `default-src 'self'; script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; form-action 'self'`;
const lit = v => v === null || v === undefined ? 'null' : typeof v === 'number' || typeof v === 'boolean' ? String(v) : `'${String(v).replaceAll("'", "''")}'`;
const ident = s => { if (!/^[a-z_][a-z0-9_]*$/.test(s)) throw new Error('bad identifier'); return `"${s}"`; };

// Every query runs as the same role and user the real API would use.
function psql(sql, user, service) {
  const pre = `set role ${service ? 'sc_owner' : user ? 'authenticated' : 'anon'};\nselect set_config('request.jwt.claim.sub',${lit(user || '')},false) \\gset x\n\\set VERBOSITY verbose\n`;
  return new Promise((ok, bad) => {
    const p = execFile('psql', ['-XqAt', '-v', 'ON_ERROR_STOP=1', '-f', '-'], { maxBuffer: 64e6 }, (e, out, err) => {
      if (!e) return ok(out.trim());
      const m = /ERROR:\s+(\w{5}): (.*)/.exec(err) || []; bad(Object.assign(new Error(m[2] || 'database error'), { code: m[1] }));
    });
    p.stdin.end(pre + sql);
  });
}
const OPS = { eq: '=', neq: '<>', gt: '>', gte: '>=', lt: '<', lte: '<=' };
function toSql(q) {
  const cols = q.select.trim() === '*' ? '*' : q.select.split(',').map(c => ident(c.trim())).join(',');
  const where = q.filters.map(([c, op, v]) => OPS[op] ? `${ident(c)} ${OPS[op]} ${lit(v)}` : op === 'in' ? (v.length ? `${ident(c)} in (${v.map(lit)})` : 'false') : op === 'is' ? `${ident(c)} is ${v === null ? 'null' : Boolean(v)}` : op === 'not.is' ? `${ident(c)} is not null` : (() => { throw new Error('unsupported filter'); })());
  return `select coalesce(json_agg(t),'[]') from (select ${cols} from public.${ident(q.table)}${where.length ? ' where ' + where.join(' and ') : ''}${q.order.length ? ' order by ' + q.order.map(([c, a]) => ident(c) + (a ? ' asc' : ' desc')) : ''}${q.limit ? ' limit ' + Number(q.limit) : ''}) t;`;
}
// The real market-data function, with the database and the providers replaced.
const market = makeHandler({ SUPABASE_URL: SELF, SUPABASE_ANON_KEY: 'demo', POLYGON_API_KEY: 'demo-polygon', FINNHUB_API_KEY: 'demo-finnhub', SITE_ORIGINS: SELF }, async (url, o) => {
  if (!url.startsWith(SELF)) return fakeProvider(url);
  const user = userOf({ headers: { authorization: o.headers.Authorization } });
  return new Response(user ? await psql('select to_json(public.sc_my_access());', user) : '"anonymous"');
});
const body = req => new Promise(r => { let s = ''; req.on('data', d => s += d); req.on('end', () => r(s ? JSON.parse(s) : {})); });
const userOf = req => { const m = /^Bearer demo-([1-4])$/.exec(req.headers.authorization || ''); return m ? id(m[1]) : null; };

async function api(req, url) {
  const user = userOf(req), b = req.method === 'POST' ? await body(req) : {};
  if (url.pathname === '/__demo/login') {
    const n = USERS[b.email];
    if (!n || b.password !== 'demo-password') return [200, { error: { message: 'Invalid login credentials' } }];
    return [200, { data: { session: { access_token: 'demo-' + n, user: { id: id(n), email: b.email } } }, error: null }];
  }
  if (url.pathname === '/__demo/signup') return [200, { data: { user: { id: '00000000-0000-4000-8000-0000000000ff', email: b.email, identities: USERS[b.email] ? [] : [{}] } }, error: null }];
  try {
    if (url.pathname === '/__demo/query') { const rows = JSON.parse(await psql(toSql(b), user)); return [200, { data: b.single ? rows[0] || null : rows, error: null }]; }
    if (url.pathname === '/__demo/rpc') {
      if (!/^sc_[a-z_]+$/.test(b.name)) throw new Error('unknown function');
      const args = Object.entries(b.args || {}).map(([k, v]) => `${ident(k)} => ${Array.isArray(v) ? `array[${v.map(lit)}]::text[]` : v && typeof v === 'object' ? lit(JSON.stringify(v)) + '::jsonb' : lit(v)}`);
      const out = await psql(`select to_json(r) from public.${ident(b.name)}(${args}) r;`, user), data = out ? JSON.parse(out) : null;
      if (b.name === 'sc_macro_series') data.mode = 'sample'; // the demo never claims to be live
      return [200, { data, error: null }];
    }
  } catch (e) { if (process.env.SC_DEBUG) console.log('query error', b.table || b.name, e.message); return [200, { data: null, error: { message: e.message, code: e.code } }]; }
  if (url.pathname === '/functions/v1/get-scanner-data') {
    if (!user) return [401, { error: 'Unauthorized' }];
    const paid = ['1', '4'].includes(user.at(-1)), t = url.searchParams.get('ticker');
    let rows = JSON.parse(await psql(`select coalesce(json_agg(t),'[]') from (select * from public.pdufa_events ${t ? 'where ticker=' + lit(t.toUpperCase()) : ''} order by id) t;`, user, true)); // the real function uses the service role
    if (!paid) rows = rows.map(({ ticker, drug, indication, type, date }) => ({ ticker, drug, indication, type, date }));
    return [200, t ? { event: rows[0] || null, isPaid: paid } : { events: rows, isPaid: paid }];
  }
  if (url.pathname === '/functions/v1/create-portal-session') return user ? [200, { url: SELF + '/__demo/stripe?portal=1' }] : [401, { error: 'Unauthorized' }];
  return [501, { error: 'Not part of the local demo' }];
}
async function file(url) {
  let p = decodeURIComponent(url.pathname); if (p.endsWith('/')) p += 'index.html';
  const full = path.resolve(ROOT, '.' + p), parts = path.relative(ROOT, full).split(path.sep);
  if (parts[0] === '..' || parts.some(x => IGNORE.includes(x) || x.startsWith('.'))) return null;
  try { if (!(await stat(full)).isFile()) return null; } catch { return null; }
  let data = await readFile(full);
  if (p === '/js/config.js') data = String(data).replace(/supabaseUrl:\s*'[^']*'/, `supabaseUrl: '${SELF}'`).replace(/supabaseKey:\s*'[^']*'/, "supabaseKey: 'demo'").replace(/stripePaymentLink:\s*'[^']*'/, `stripePaymentLink: '${SELF}/__demo/stripe'`)
    .replace(/stripePortalUrl:\s*'[^']*'/, `stripePortalUrl: '${SELF}/__demo/stripe?portal=1'`);
  if (p === '/js/sc-flags.js' && process.env.SC_FLAGS !== 'off') data = String(data).replaceAll(': false', ': true');
  if (p.endsWith('.html')) data = String(data).replace(/https:\/\/cdn\.jsdelivr\.net\/npm\/@supabase\/[^"']+/g, '/__demo/supabase.js').replace(/<script[^>]*googletagmanager[^>]*><\/script>/g, '');
  return [data, TYPES[p.split('.').pop()] || 'application/octet-stream'];
}
http.createServer(async (req, res) => {
  const url = new URL(req.url, SELF), send = (code, type, data) => { res.writeHead(code, { 'Content-Type': type, 'Cache-Control': 'no-store', 'Content-Security-Policy': CSP }); res.end(data); };
  try {
    if (url.pathname === '/__demo/supabase.js') return send(200, TYPES.js, await readFile(path.join(HERE, 'supabase-stub.js')));
    if (url.pathname === '/__demo/stripe') return send(200, TYPES.html, '<!DOCTYPE html><title>Test checkout</title><h1>Test checkout</h1><p>Local stand-in. No payment is possible here.</p>');
    if (url.pathname === '/functions/v1/market-data') { const r = await market(new Request(url, { method: req.method, headers: req.headers })); res.writeHead(r.status, Object.fromEntries(r.headers)); return res.end(Buffer.from(await r.arrayBuffer())); }
    if (url.pathname.startsWith('/__demo/') || url.pathname.startsWith('/functions/')) { const [code, out] = await api(req, url); return send(code, 'application/json', JSON.stringify(out)); }
    const f = await file(url); if (f) return send(200, f[1], f[0]);
    send(404, TYPES.html, await readFile(path.join(ROOT, '404.html')));
  } catch (e) { console.error(e); send(500, 'text/plain', 'Demo server error'); }
}).listen(PORT, '127.0.0.1', () => console.log(`Demo on ${SELF}  accounts: ${Object.keys(USERS).join(', ')}  password: demo-password`));
