// Full browser journey + two tampering attacks. Needs: backend on :8000, `npx vite` on :5173, Playwright.
// Run: node e2e/trust-flow.cjs <screenshot-dir>
const { chromium } = require('playwright');
const S = process.argv[2] || ".", log = (...a) => console.log(...a);
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('console', m => m.type() === 'error' && errs.push(m.text()));
  const shot = (n) => p.screenshot({ path: `${S}/${n}.png` });
  await p.goto('http://localhost:5173/');
  await p.fill('.composer-hero input', '4 days in Kochi from Chennai, under ₹30,000, no early flights');
  await p.click('.composer-hero .btn'); await p.waitForURL(/trips/);
  await p.locator('.choice', { hasText: '2 adults' }).first().click();
  await p.locator('.choice').filter({ hasText: '–' }).first().click({ timeout: 15000 });
  await p.waitForSelector('.plan', { timeout: 20000 }); log('plans', await p.locator('.plan').count());
  await p.locator('.plan .btn.ghost').first().click(); await p.waitForTimeout(800);
  log('after select tab:', await p.locator('[role=tab][aria-selected=true]').textContent());
  await shot('1-selected');
  await p.locator('[role=tab]', { hasText: 'Compare' }).click();
  await p.locator('.plan .btn', { hasText: 'Verify prices' }).click(); await p.waitForTimeout(800);
  await p.locator('[role=tab]', { hasText: 'Verify' }).click();
  await p.waitForSelector('.seal.ok', { timeout: 5000 }); log('seal:', await p.locator('.seal').first().textContent());
  log('clock:', await p.locator('.quoteclock').textContent());
  log('approve enabled:', await p.locator('.pricebox .btn').first().isEnabled());
  await shot('2-verify');
  await p.locator('.pricebox .btn').first().click();
  await p.waitForSelector('.status.confirmed', { timeout: 15000 }).catch(() => log('no confirmed yet'));
  await p.waitForTimeout(1500);
  log('tab now:', await p.locator('[role=tab][aria-selected=true]').textContent(), 'statuses:', await p.locator('.ticket .status').allTextContents());
  await p.locator('.lab .btn', { hasText: 'Delay' }).click(); await p.waitForSelector('.option', { timeout: 8000 });
  await p.waitForSelector('.option .seal.ok', { timeout: 5000 });
  log('option seals:', await p.locator('.option .seal').allTextContents());
  await shot('3-disruption');
  await p.locator('.option.rec .btn').click().catch(e => log('no rec option', e.message)); await p.waitForTimeout(1200);
  log('open disruptions after apply:', await p.locator('.alert').count());
  await p.locator('.ledger-mini .linkish').click(); log('ledger:', (await p.locator('.ledger-mini > div').allTextContents()).join(' | '), 'events', await p.locator('.chain li').count());
  await shot('4-ledger');
  const url = p.url();
  // Attack 1: a proxy alters one historic audit summary.
  await p.route('**/api/trips/*/ledger', async (r) => { const res = await r.fetch(); const j = await res.json(); j.events[2].summary += ' (edited)'; r.fulfill({ response: res, json: j }); });
  await p.goto(url); await p.waitForSelector('.ledger-mini .bad', { timeout: 8000 });
  log('TAMPER ledger ->', (await p.locator('.ledger-mini').textContent()).replace(/\s+/g, ' ').slice(0, 160));
  await shot('5-tamper-ledger'); await p.unroute('**/api/trips/*/ledger');
  // Attack 2: displayed price inflated/deflated while digest kept: the seal must block approval.
  const tid = url.split('/').pop();
  await p.route(`**/api/trips/${tid}`, async (r) => { const res = await r.fetch(); const j = await res.json(); if (j.checkout) { j.checkout.scope.items[0].amount_minor -= 100000; j.workflow = 'await_approval'; } r.fulfill({ response: res, json: j }); });
  await p.goto(url); await p.locator('[role=tab]', { hasText: 'Verify' }).click();
  await p.waitForSelector('.seal.bad', { timeout: 8000 });
  log('TAMPER scope -> seal:', await p.locator('.seal.bad').textContent(), '| approve enabled:', await p.locator('.pricebox .btn').first().isEnabled());
  await shot('6-tamper-scope');
  log('page errors:', errs);
  await b.close();
})().catch(e => { console.log('FAIL', e.message); process.exit(1); });
