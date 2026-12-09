// Fictional, deterministic test data only. No database, credentials or operational APIs.
const HOST = 'sandbox.ovicore.com.au';
// Public test value, deliberately NOT a real credential or security boundary.
const DEMO_BEARER = 'ovicore-demo-only';

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff' },
  });
}

export function demoResponse(request, scenario, environment, fixtures) {
  // Refuse production, local, generic preview URLs and non-sandbox hosts.
  if (environment !== 'preview' || request.headers.get('host')?.toLowerCase() !== HOST) {
    return json({ error: 'Not found' }, 404);
  }
  if (scenario === 'unavailable') return json({ error: 'Simulated unavailable API' }, 503);
  if (scenario === 'auth') {
    if (request.headers.get('authorization') !== `Bearer ${DEMO_BEARER}`) {
      return json({ error: 'Simulated unauthorized request' }, 401);
    }
    return json(fixtures.valid);
  }
  if (scenario === 'valid' || scenario === 'mixed') return json(fixtures[scenario]);
  return json({ error: 'Not found' }, 404);
}
