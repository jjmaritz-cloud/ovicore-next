import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { demoResponse } from '../src/app/integration-demo/poultry/simulator.mjs';
const fixtures = JSON.parse(readFileSync(new URL('../src/app/integration-demo/poultry/fixtures.json', import.meta.url), 'utf8'));
const request = (host = 'sandbox.ovicore.com.au', auth) => new Request('https://' + host + '/integration-demo/poultry/valid', { headers: { host, ...(auth ? {authorization:auth} : {}) } });
const get = (scenario, req = request(), env = 'preview') => demoResponse(req, scenario, env, fixtures);
test('valid fixture: JSON, two rows, no caching', async () => {
  const r = get('valid'); assert.equal(r.status, 200); assert.equal(r.headers.get('cache-control'), 'no-store'); assert.equal(r.headers.get('content-type'), 'application/json'); assert.deepEqual(await r.json(), fixtures.valid);
});
test('mixed fixture: seven rows', async () => { assert.equal((await get('mixed').json()).records.length, 7); });
test('dummy authentication: missing and wrong rejected, correct accepted', async () => {
  assert.equal(get('auth').status,401); assert.equal(get('auth',request(undefined,'Bearer wrong')).status,401); assert.deepEqual(await get('auth',request(undefined,'Bearer ovicore-demo-only')).json(),fixtures.valid);
});
test('service unavailable and unknown scenario', () => { assert.equal(get('unavailable').status,503); assert.equal(get('constructor').status,404); });
test('deny all non-preview environments', () => { for (const env of ['production','development','',null]) assert.equal(get('valid',request(),env).status,404); });
test('deny non-sandbox host even in preview', () => { for (const host of ['app.ovicore.com.au','localhost','other.vercel.app','sandbox.ovicore.com.au.example.com']) assert.equal(get('valid',request(host)).status,404); });
