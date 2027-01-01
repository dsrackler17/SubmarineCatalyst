// Live prices and news through the server, which holds the provider keys and checks
// the subscription. Returns a Response, like fetch().
(function () {
  'use strict';
  var closed = null;
  function none(status) { return new Response('{}', { status: status, headers: { 'Content-Type': 'application/json' } }); }
  window.SC_MARKET = {
    get: async function (provider, path) {
      if (closed) return none(closed);
      var session = await scGetSession();
      if (!session) return none(401);
      var r = await fetch(SC_CONFIG.supabaseUrl + '/functions/v1/market-data?provider=' + provider + '&path=' + encodeURIComponent(path), {
        headers: { Authorization: 'Bearer ' + session.access_token, apikey: SC_CONFIG.supabaseKey } });
      // Not deployed, not configured or not allowed: stop asking for this page view.
      if (r.status === 401 || r.status === 403 || r.status === 501 || r.status === 503 || (r.status === 404 && !/tickers\//.test(path))) closed = r.status;
      return r;
    }
  };
})();
