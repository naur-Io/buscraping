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

test('Compact V (Voucher) formatting renders clean voucher badges and never shows R$ 0,00 for 50%', () => {
  const fmtMoneyMatch = appScript.match(/function fmtMoney\([^)]*\)\s*\{[\s\S]*?\n    \}/);
  const seatsMatch = appScript.match(/function formatSeatsLabel\(count\)\s*\{[\s\S]*?\n    \}/);
  const offerMatch = appScript.match(/function formatOfferBadgeText\([^)]*\)\s*\{[\s\S]*?\n    \}/);
  const titleMatch = appScript.match(/function formatOfferTitle\([^)]*\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(fmtMoneyMatch && seatsMatch && offerMatch && titleMatch);

  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(
    `${fmtMoneyMatch[0]}\n${seatsMatch[0]}\n${offerMatch[0]}\n${titleMatch[0]}\n` +
    `this.formatSeatsLabel = formatSeatsLabel; this.formatOfferBadgeText = formatOfferBadgeText; this.formatOfferTitle = formatOfferTitle;`,
    ctx
  );

  assert.equal(ctx.formatSeatsLabel(1), '1V');
  assert.equal(ctx.formatSeatsLabel(2), '2V');

  const freeText = ctx.formatOfferBadgeText(2, 0, true);
  assert.ok(freeText.includes('2V • Grátis'));

  const halfEstText = ctx.formatOfferBadgeText(2, 44.5, false, true);
  assert.ok(halfEstText.includes('2V • 50% (~'));

  const halfMissingPrice = ctx.formatOfferBadgeText(2, 0, false, true);
  assert.ok(halfMissingPrice.includes('Preço n/d'));
  assert.ok(!halfMissingPrice.includes('0,00'));
  assert.ok(ctx.formatOfferTitle(2, 44.5, false, true, 88.99).includes('Vouchers'));
});

test('Round-trip helpers identify ida vs volta and partner endpoint', () => {
  const dirMatch = appScript.match(/function getTripDirection\(r\)\s*\{[\s\S]*?\n    \}/);
  const partnerMatch = appScript.match(/function getTripPartner\(r\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(dirMatch && partnerMatch);

  const ctx = {
    currentOrigin: { slug: 'recife-pe-todos', uf: 'PE' },
    STATE_NAMES: { PE: 'Pernambuco', BA: 'Bahia' },
    FLAGS: { PE: 'https://example.com/pe.svg', BA: 'https://example.com/ba.svg' },
  };
  vm.createContext(ctx);
  vm.runInContext(
    `${dirMatch[0]}\n${partnerMatch[0]}\n` +
    `this.getTripDirection = getTripDirection; this.getTripPartner = getTripPartner;`,
    ctx
  );

  const idaTrip = {
    origin_slug: 'recife-pe-todos',
    destination_slug: 'salvador-ba',
    destination_label: 'Salvador, BA',
    uf: 'BA',
    state_name: 'Bahia',
  };
  const voltaTrip = {
    origin_slug: 'salvador-ba',
    origin_label: 'Salvador, BA',
    origin_uf: 'BA',
    origin_state_name: 'Bahia',
    destination_slug: 'recife-pe-todos',
    destination_label: 'Recife, PE',
    uf: 'PE',
    state_name: 'Pernambuco',
  };

  assert.equal(ctx.getTripDirection(idaTrip), 'ida');
  assert.equal(ctx.getTripPartner(idaTrip).uf, 'BA');
  assert.equal(ctx.getTripDirection(voltaTrip), 'volta');
  assert.equal(ctx.getTripPartner(voltaTrip).uf, 'BA');
  assert.equal(ctx.getTripPartner(voltaTrip).label, 'Salvador, BA');
});

test('getIdJovemStatus distinguishes confirmed, unverified, and sold_out trips', () => {
  const statusMatch = appScript.match(/function getIdJovemStatus\(trip\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(statusMatch, 'getIdJovemStatus must exist in index.html');

  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(`${statusMatch[0]}\nthis.getIdJovemStatus = getIdJovemStatus;`, ctx);

  assert.equal(
    ctx.getIdJovemStatus({ id_jovem_100_seats: 1, id_jovem_50_seats: 0, validation_status: 'verified', id_jovem_status: 'confirmed' }),
    'confirmed'
  );
  assert.equal(
    ctx.getIdJovemStatus({ id_jovem_100_seats: 0, id_jovem_50_seats: 2, validation_status: 'unverified', id_jovem_status: 'unverified' }),
    'unverified'
  );
  assert.equal(
    ctx.getIdJovemStatus({ id_jovem_100_seats: 0, id_jovem_50_seats: 0, validation_status: 'verified' }),
    'sold_out'
  );
  assert.equal(
    ctx.getIdJovemStatus({ id_jovem_100_seats: 1, id_jovem_50_seats: 2, _soldOutConfirmed: true }),
    'sold_out'
  );
  assert.equal(
    ctx.getIdJovemStatus({ id_jovem_100_seats: 1, id_jovem_50_seats: 2, id_jovem_status: 'sold_out' }),
    'sold_out'
  );
});

test('isTripDeparted excludes past dates and departed times on today', () => {
  const fnMatch = appScript.match(/function isTripDeparted\(trip, nowRef = new Date\(\)\)\s*\{[\s\S]*?\n    \}/);
  assert.ok(fnMatch, 'isTripDeparted must exist in index.html');

  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(`${fnMatch[0]}\nthis.isTripDeparted = isTripDeparted;`, ctx);

  const nowRef = new Date(2026, 11, 11, 14, 0, 0); // 2026-12-11 14:00
  assert.equal(ctx.isTripDeparted({ date: '2026-12-10', departure_time: '23:50' }, nowRef), true);
  assert.equal(ctx.isTripDeparted({ date: '2026-12-11', departure_time: '10:00' }, nowRef), true);
  assert.equal(ctx.isTripDeparted({ date: '2026-12-11', departure_time: '14:00' }, nowRef), true);
  assert.equal(ctx.isTripDeparted({ date: '2026-12-11', departure_time: '23:50' }, nowRef), false);
  assert.equal(ctx.isTripDeparted({ date: '2026-12-12', departure_time: '00:20' }, nowRef), false);
});
