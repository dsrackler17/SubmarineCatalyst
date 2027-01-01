// Supabase Edge Function. Set POLYGON_API_KEY, FINNHUB_API_KEY and SITE_ORIGINS as
// function secrets. SUPABASE_URL and SUPABASE_ANON_KEY are supplied by the platform.
import { makeHandler } from './handler.mjs';
Deno.serve(makeHandler(Deno.env.toObject()));
