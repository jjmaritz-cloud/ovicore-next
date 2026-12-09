import fixtures from '../fixtures.json';
import { demoResponse } from '../simulator.mjs';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export function GET(request, { params }) {
  return demoResponse(request, params.scenario, process.env.VERCEL_ENV, fixtures);
}
