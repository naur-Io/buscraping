import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import crypto from 'node:crypto';

const html = fs.readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const scriptMatch = html.match(/<script(?![^>]*src=)[^>]*>([\s\S]*?)<\/script>/);
assert.ok(scriptMatch, 'Inline application script must exist in index.html');
const appScript = scriptMatch[1];

test('Pure-JS SHA-256 matches Node/Python SHA-256 for ClickBus st-cb-px tokens', () => {
  // Extract sha256PureJs function from index.html script
  const fnMatch = appScript.match(/function sha256PureJs\(ascii\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(fnMatch, 'sha256PureJs must exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(`${fnMatch[0]}; this.sha256PureJs = sha256PureJs;`, ctx);

  const samplePayload = JSON.stringify({
    s: '2a8e4222-9c42-342e-efa5-9132c8ode00e',
    u: '/web/api/v6/trips?from=salvador-ba&to=recife-pe-todos&departureDate=2026-12-10&clientId=2',
    e: { 'fp-cb': 'SEARCH-MFE-SID-12345', 'user-agent': 'Mozilla/5.0 TestAgent' }
  });

  const expected = crypto.createHash('sha256').update(samplePayload, 'utf8').digest('hex');
  const utf8Binary = Buffer.from(samplePayload, 'utf8').toString('latin1');
  const actual = ctx.sha256PureJs(utf8Binary);
  assert.equal(actual, expected);
});

test('XSS sanitization and safeHttpUrl block script injection and javascript: URLs', () => {
  const escMatch = appScript.match(/function escHtml\(val\)\s*\{[\s\S]*?\n    \}/);
  const urlMatch = appScript.match(/function safeHttpUrl\(url,\s*fallback\s*=\s*'#'\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(escMatch && urlMatch);

  const ctx = { URL, window: { location: { origin: 'https://naur-io.github.io' } } };
  vm.createContext(ctx);
  vm.runInContext(`${escMatch[0]}\n${urlMatch[0]}\nthis.escHtml = escHtml; this.safeHttpUrl = safeHttpUrl;`, ctx);

  const dirty = `<img src=x onerror="alert('xss')"> & 'quotes'`;
  const clean = ctx.escHtml(dirty);
  assert.ok(!clean.includes('<img'));
  assert.ok(clean.includes('&lt;img'));
  assert.ok(clean.includes('&#39;quotes&#39;'));

  assert.equal(ctx.safeHttpUrl('javascript:alert(1)'), '#');
  assert.equal(ctx.safeHttpUrl('data:text/html,<script>alert(1)</script>'), '#');
  assert.equal(ctx.safeHttpUrl('https://www.clickbus.com.br/viagem?tripId=123'), 'https://www.clickbus.com.br/viagem?tripId=123');
});
