// Tests for the analyst engine inside frontend/index.html.   Run:  node tests/analyst.test.js
const assert = require('assert'), { A, S, H, clean } = require('../tools/analyse.js');
const { headers, rows, V } = clean(), R = A.roles(headers, rows, H), fr = A.frame(rows, R, H), x = A.analyse(fr);
let n = 0; const t = (name, fn) => { try { fn(); n++; } catch (e) { e.message = name + ': ' + e.message; throw e; } };
const near = (a, b, e = 1e-6) => assert.ok(Math.abs(a - b) <= e, `${a} != ${b}`);

t('recognises the columns', () => {
  assert.deepStrictEqual([R.date, R.value, R.profit, R.qty, R.discount, R.customer, R.order, R.flag, R.product], ['Order Date', 'Sales', 'Profit', 'Quantity', 'Discount %', 'Customer ID', 'Order ID', 'Returned', 'Product']);
  const r2 = A.roles(['Invoice Date', 'Ship Date', 'Client Name', 'Amount', 'COGS'], [{ 'Client Name': 'a' }, { 'Client Name': 'b' }], { type: h => (/Date/.test(h) ? 'date' : /Amount|COGS/.test(h) ? 'num' : 'cat'), isId: () => false, num: () => null });
  assert.deepStrictEqual([r2.date, r2.value, r2.profit], ['Invoice Date', 'Amount', A.PROFIT]); // profit = amount - cost
});
t('leaves the unfinished month out', () => { assert.ok(fr.partialLast); assert.strictEqual(A.mLabel(fr.lastFull), '2026-11'); assert.strictEqual(x.win.mode, 'q_yoy'); });
t('finds the four planted problems', () => {
  assert.deepStrictEqual(x.why.star.where, [['City', 'Surat'], ['Channel', 'Dealer']]);
  assert.deepStrictEqual(x.odd.map(o => o.label), ['2026-03']); assert.deepStrictEqual(x.odd[0].why.where, [['Category', 'Electronics']]);
  assert.deepStrictEqual(x.disc.best.where, [['Category', 'Furniture']]);
  assert.deepStrictEqual([x.basket[0].a, x.basket[0].b], ['Laptop', 'Laptop Bag']);
});
t('does not invent reasons: shuffled periods give a "main reason" about 5% of the time', () => {
  const ia = A.inMonths(fr, ...x.win.a), ib = A.inMonths(fr, ...x.win.b), m = new Map(); [...ia, ...ib].forEach(i => { const o = rows[i]['Order ID']; (m.get(o) || m.set(o, []).get(o)).push(i); });
  const O = [...m.values()], N = 60; let seed = 99, hit = 0; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  for (let k = 0; k < N; k++) { for (let i = O.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [O[i], O[j]] = [O[j], O[i]]; } const h = O.length >> 1; if (A.drivers(fr, O.slice(0, h).flat(), O.slice(h).flat(), { k: 'sum', col: 'Sales' }, R.dims).star) hit++; }
  assert.ok(hit / N <= 0.12, `${hit} of ${N}`);
});
t('spelling variants', () => { assert.ok(V.same.some(v => v.to === 'Surat' && v.from.includes('SURAT'))); assert.deepStrictEqual(V.maybe.map(v => [v.from[0], v.to]), [['Ahemdabad', 'Ahmedabad']]);
  assert.strictEqual(A.variants([...Array(20).fill({ c: 'Size 10' }), { c: 'Size 11' }], ['c']).maybe.length, 0); }); // numbers are never "typos"
t('actions are ranked by yearly profit', () => { const a = x.actions; assert.ok(a.length >= 5); for (let i = 1; i < a.length; i++) assert.ok((a[i - 1].lo ?? a[i - 1].impact) >= (a[i].lo ?? a[i].impact)); });
t('forecast', () => { assert.strictEqual(x.fc.y.length, 6); x.fc.y.forEach((v, i) => assert.ok(x.fc.lo[i] < v && v < x.fc.hi[i])); assert.strictEqual(A.forecast([1, 2, 3], 6), null);
  const f = A.forecast(Array.from({ length: 12 }, (_, i) => 100 + 10 * i), 3); f.y.forEach((v, i) => near(v, 220 + 10 * i, 3)); });
t('unusual months: none in smooth data, found in broken data', () => { const s = Array.from({ length: 30 }, (_, i) => ({ m: 24000 + i, label: A.mLabel(24000 + i), v: 100 + i })); assert.strictEqual(A.anomalies(s).length, 0); s[15].v = 50; assert.deepStrictEqual(A.anomalies(s).map(o => o.m), [24015]); });
t('pivot adds up', () => { const p = A.pivot(fr, 'Category', '@quarter', { k: 'sum', col: 'Sales' }); near(p.colTotals.reduce((a, b) => a + b, 0), p.total); near(p.rows.reduce((a, r) => a + r.total, 0), p.total); assert.strictEqual(p.cols[0], '2024 Q1'); });
t('questions in English, Gujarati and Gujarati in Latin letters', () => {
  const q = s => { const a = A.ask(s, fr); return [a.metric.id, a.dim, a.intent, a.top, a.filters.map(f => f.v.join('|')).join('&'), a.from === null ? '' : A.mLabel(a.from) + '/' + A.mLabel(a.to)]; };
  assert.deepStrictEqual(q('top 5 products by profit'), ['profit', 'Product', 'value', 5, '', '']);
  assert.deepStrictEqual(q('kaya city ma sauthi vadhu sales che?'), ['value', 'City', 'value', 1, '', '']);
  assert.deepStrictEqual(q('કયા શહેરમાં સૌથી વધુ વેચાણ છે?'), ['value', 'City', 'value', 1, '', '']);
  assert.deepStrictEqual(q('Why did sales drop in March 2026'), ['value', null, 'why', 0, '', '2026-03/2026-03']);
  assert.deepStrictEqual(q('furniture profit by channel in october 2026'), ['profit', 'Channel', 'value', 0, 'Furniture', '2026-10/2026-10']);
  assert.deepStrictEqual(q('surat vs rajkot profit').slice(0, 2), ['profit', 'City']);
  assert.deepStrictEqual(q('how many orders in 2026')[0], 'orders'); assert.deepStrictEqual(q('average order value by channel')[0], 'aov');
  assert.deepStrictEqual(A.ask('banana sales by moon', fr).unknown, ['banana', 'moon']); // says what it did not understand
  const a = A.answer(fr, A.ask('why did sales drop in march 2026', fr)); assert.deepStrictEqual(a.why.star.where, [['Category', 'Electronics']]);
});
t('survives small and odd data', () => {
  const h2 = { type: h => (h === 'v' ? 'num' : h === 'd' ? 'date' : 'cat'), isId: () => false, num: H.num, date: H.date };
  for (const rs of [[{ c: 'a', v: 1 }], [{ c: 'a', v: '' }, { c: 'b', v: '' }], [{ c: 'a' }, { c: 'b' }], [{ d: '2026-01-05', c: 'a', v: 5 }, { d: '2026-02-05', c: 'b', v: -5 }], Array.from({ length: 40 }, (_, i) => ({ d: `2025-${String(i % 12 + 1).padStart(2, '0')}-10`, c: 'x' + i % 3, v: 0 }))]) {
    const hs = Object.keys(rs[0]), r = A.roles(hs, rs, h2); assert.doesNotThrow(() => A.analyse(A.frame(rs, r, h2)));
  }
});
console.log(n + ' analyst test groups passed');
