// Tests for api/refresh.js with GitHub faked. Run: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const handler = require('../api/refresh.js');

function call(method, runs, dispatchStatus = 204) {
  const sent = [];
  global.fetch = async (url, opts = {}) => {
    sent.push({ url, method: opts.method || 'GET' });
    if (url.endsWith('/dispatches')) return { status: dispatchStatus, ok: dispatchStatus < 300 };
    return { ok: true, status: 200, json: async () => ({ workflow_runs: runs }) };
  };
  return new Promise((resolve) => {
    const res = {
      code: 0, headers: {}, setHeader(k, v) { this.headers[k] = v; },
      status(c) { this.code = c; return this; },
      json(body) { resolve({ code: this.code, body, sent }); },
    };
    handler({ method, query: { app: 'groww' }, headers: { host: 'x.vercel.app', origin: 'https://x.vercel.app' } }, res);
  });
}
const ago = (h) => new Date(Date.now() - h * 3600e3).toISOString();

test('not configured without a token', async () => {
  delete process.env.GITHUB_TOKEN;
  const r = await call('GET', []);
  assert.deepStrictEqual(r.body, { configured: false });
});

test('starts a run when the last one is old', async () => {
  process.env.GITHUB_TOKEN = 't';
  const r = await call('POST', [{ status: 'completed', conclusion: 'success', created_at: ago(7), event: 'schedule' }]);
  assert.strictEqual(r.code, 202);
  assert.ok(r.sent.some((s) => s.url.endsWith('/dispatches') && s.method === 'POST'));
});

test('cooldown blocks a second refresh within 6 hours', async () => {
  const r = await call('POST', [{ status: 'completed', conclusion: 'success', created_at: ago(2), event: 'workflow_dispatch' }]);
  assert.strictEqual(r.code, 429);
  assert.ok(r.body.next_allowed_at);
  assert.ok(!r.sent.some((s) => s.url.endsWith('/dispatches')));
});

test('a running refresh is not started twice', async () => {
  const r = await call('POST', [{ status: 'in_progress', conclusion: null, created_at: ago(7), event: 'workflow_dispatch' }]);
  assert.strictEqual(r.code, 409);
});

test('daily cap of 10 manual runs', async () => {
  const runs = [{ status: 'completed', conclusion: 'success', created_at: ago(6.5), event: 'workflow_dispatch' }];
  for (let i = 0; i < 10; i++) runs.push({ status: 'completed', conclusion: 'success', created_at: ago(7 + i), event: 'workflow_dispatch' });
  const r = await call('POST', runs);
  assert.strictEqual(r.code, 429);
});

test('another site cannot start a refresh', async () => {
  global.fetch = async () => ({ ok: true, json: async () => ({ workflow_runs: [] }) });
  const r = await new Promise((resolve) => handler(
    { method: 'POST', query: {}, headers: { host: 'x.vercel.app', origin: 'https://evil.example' } },
    { setHeader() {}, status(c) { this.c = c; return this; }, json(b) { resolve(this.c); } }));
  assert.strictEqual(r, 403);
});
