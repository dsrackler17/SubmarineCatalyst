// Market data for subscribers. Keeps the Polygon and Finnhub keys on the server.
// GET /functions/v1/market-data?provider=polygon&path=/v2/...   Authorization: Bearer <user token>
// Only the six read-only requests the site makes are allowed.
const T = '[A-Z]{1,6}(?:[.-][A-Z]{1,2}|\\d)?', D = '\\d{4}-\\d{2}-\\d{2}';
export const ROUTES = [
  ['polygon', new RegExp(`^/v2/snapshot/locale/us/markets/stocks/tickers\\?tickers=${T}(?:,${T}){0,249}$`), 15],
  ['polygon', new RegExp(`^/v2/snapshot/locale/us/markets/stocks/tickers/${T}$`), 15],
  ['polygon', new RegExp(`^/v2/aggs/ticker/${T}/range/1/day/${D}/${D}\\?adjusted=true&sort=asc&limit=(?:40|50)$`), 600],
  ['polygon', new RegExp(`^/v3/reference/tickers/${T}$`), 3600],
  ['finnhub', new RegExp(`^/api/v1/calendar/earnings\\?from=${D}&to=${D}$`), 3600],
  ['finnhub', new RegExp(`^/api/v1/company-news\\?symbol=${T}&from=${D}&to=${D}$`), 600],
];
const HOST = { polygon: 'https://api.polygon.io', finnhub: 'https://finnhub.io' };

export function makeHandler(env, fetcher = fetch, now = Date.now) {
  const cache = new Map(), access = new Map(), used = new Map();
  const origins = (env.SITE_ORIGINS || '').split(',').map(s => s.trim()).filter(Boolean);
  const remember = (map, k, v, max) => { if (map.size >= max) map.delete(map.keys().next().value); map.set(k, v); };

  // Asks the database as the caller, so the one rule in sc_lab.access() decides.
  async function accessOf(token) {
    const hit = access.get(token);
    if (hit && hit.until > now()) return hit.value;
    const r = await fetcher(`${env.SUPABASE_URL}/rest/v1/rpc/sc_my_access`, { method: 'POST', headers: { apikey: env.SUPABASE_ANON_KEY, Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: '{}' });
    const value = r.ok ? await r.json() : 'anonymous';
    remember(access, token, { value, until: now() + 60_000 }, 5000);
    return value;
  }
  return async function handle(req) {
    const origin = req.headers.get('origin'), cors = { Vary: 'Origin' };
    if (origin && origins.includes(origin)) Object.assign(cors, { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'authorization, apikey, content-type', 'Access-Control-Allow-Methods': 'GET' });
    const reply = (status, body) => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status, headers: { ...cors, 'Content-Type': 'application/json', 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff' } });
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (req.method !== 'GET') return reply(405, { error: 'Method not allowed' });
    const q = new URL(req.url).searchParams, provider = q.get('provider'), path = q.get('path') || '';
    const route = ROUTES.find(r => r[0] === provider && r[1].test(path));
    if (!route) return reply(400, { error: 'Unknown request' });
    const token = /^Bearer ([\w.-]{5,4096})$/.exec(req.headers.get('authorization') || '')?.[1];
    if (!token) return reply(401, { error: 'Sign in' });
    try {
      const level = await accessOf(token);
      if (level === 'anonymous') return reply(401, { error: 'Sign in' });
      if (level !== 'paid' && level !== 'admin') return reply(403, { error: 'Subscription required' });
      const u = used.get(token), fresh = !u || u.until <= now();
      if (fresh) remember(used, token, { n: 1, until: now() + 600_000 }, 5000);
      else if (++u.n > 1500) return reply(429, { error: 'Too many requests' });
      const key = provider + path, hit = cache.get(key);
      if (hit && hit.until > now()) return reply(200, hit.body);
      const secret = provider === 'polygon' ? env.POLYGON_API_KEY : env.FINNHUB_API_KEY;
      if (!secret) return reply(503, { error: 'Not configured' });
      // The key goes in a header, never in an address that could be logged.
      const r = await fetcher(HOST[provider] + path, { headers: provider === 'polygon' ? { Authorization: `Bearer ${secret}` } : { 'X-Finnhub-Token': secret }, redirect: 'error', signal: AbortSignal.timeout(10_000) });
      if (!r.ok) return reply(r.status === 429 ? 429 : r.status === 404 ? 404 : 502, { error: 'Provider did not answer' });
      const body = await r.text();
      remember(cache, key, { body, until: now() + route[2] * 1000 }, 2000);
      return reply(200, body);
    } catch { return reply(502, { error: 'Provider did not answer' }); }
  };
}
