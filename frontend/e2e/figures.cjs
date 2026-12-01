// Renders every chart from a real trip and saves README images.
// Needs: API on :8000 (live data on, for real road distances) and `npx vite` on :5173.
// Run: node e2e/figures.cjs ../docs/images
const { chromium } = require('playwright');
const OUT = process.argv[2] || 'docs/images';
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1100, height: 1000 }, deviceScaleFactor: 2, locale: 'en-IN' });
  const p = await ctx.newPage(); const errs = [];
  p.on('pageerror', e => errs.push(e.message)); p.on('console', m => m.type() === 'error' && errs.push(m.text()));
  await p.goto('http://localhost:5173/');
  const tid = await p.evaluate(async () => {
    while (!localStorage.getItem('waypoint.token')) await new Promise(r => setTimeout(r, 100));
    const H = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('waypoint.token') };
    const post = (u, b) => fetch('/api' + u, { method: 'POST', headers: H, body: JSON.stringify(b) }).then(r => r.json());
    const t = await post('/trips', {});
    await post(`/trips/${t.id}/messages`, { text: '4 days in Kochi from Chennai, 2 adults, under ₹30,000' });
    const r = await post(`/trips/${t.id}/messages`, { action: { slot: 'start_date', value: { start_date: new Date(Date.now() + 40 * 864e5).toISOString().slice(0, 10), nights: 3 } } });
    await post(`/trips/${t.id}/plans/${r.trip.search.plans[0].id}/select`, {});
    return t.id;
  });
  await p.goto(`http://localhost:5173/figures/${tid}`);
  await p.waitForSelector('.figures[data-ready="1"]', { timeout: 60000 });
  await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(500);
  const figs = await p.locator('[data-fig]').all();
  for (const f of figs) {
    const name = await f.getAttribute('data-fig');
    await f.screenshot({ path: `${OUT}/${name}.png` }); console.log('saved', name);
  }
  console.log('errors:', errs); await b.close();
})().catch(e => { console.log('FAIL', e.message); process.exit(1); });
