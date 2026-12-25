// Tests for the formula engine that lives inside frontend/index.html.   Run:  node tests/formula.test.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const a = html.indexOf('// <formula-engine>'), b = html.indexOf('// </formula-engine>');
assert.ok(a > 0 && b > a, 'engine markers not found in index.html');
const D = new Function(html.slice(a, b) + '\nreturn DWFormula;')();

const rows = [
  { Date: '2024-01-15', City: 'Surat',    Product: 'Pen',  Sales: '₹1,000', Profit: 200, Qty: 2 },
  { Date: '2024-02-10', City: 'Surat',    Product: 'Book', Sales: '3000',   Profit: 900, Qty: 3 },
  { Date: '2024-02-20', City: 'Rajkot',   Product: 'Pen',  Sales: 2000,     Profit: 400, Qty: 4 },
  { Date: '2024-04-05', City: 'Rajkot',   Product: 'Book', Sales: 4000,     Profit: '',  Qty: 5 },
  { Date: '2024-05-01', City: 'Vadodara', Product: 'Pen',  Sales: 500,      Profit: 50,  Qty: 1 },
];
const headers = Object.keys(rows[0]);
const num = v => { if (typeof v === 'number') return v; const s = String(v).replace(/[₹,\s]/g, ''); return s !== '' && !isNaN(+s) ? +s : null; };
const date = v => { const d = new Date(String(v)); return isNaN(d) ? null : d; };
const isNum = h => ['Sales', 'Profit', 'Qty'].includes(h);
const colIndex = new Map(headers.map(h => [h.toLowerCase(), h]));
function mk(measureDefs = {}) {
  const measures = new Map();
  const env = D.newEnv({ colIndex, measures, full: rows, num, date, isNum });
  for (const [name, f] of Object.entries(measureDefs)) measures.set(name.toLowerCase(), { name, ast: D.compile(f, env).ast });
  return env;
}
const M = (f, defs, rs = rows, filters = []) => { const env = mk(defs); return D.evalMeasure(D.compile(f, env), env, rs, filters); };
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);
let n = 0; const t = (name, fn) => { fn(); n++; };

t('basic aggregates', () => {
  assert.strictEqual(M('SUM([Sales])'), 10500);
  near(M('AVERAGE([Sales])'), 2100);
  assert.strictEqual(M('MIN([Sales])'), 500); assert.strictEqual(M('MAX([Sales])'), 4000);
  assert.strictEqual(M('MEDIAN([Sales])'), 2000);
  assert.strictEqual(M('COUNT([Profit])'), 4);        // blank profit is not counted
  assert.strictEqual(M('COUNTA([Profit])'), 4);
  assert.strictEqual(M('COUNTROWS()'), 5);
  assert.strictEqual(M('DISTINCTCOUNT([City])'), 3);
  near(M('STDEV([Qty])'), Math.sqrt(2.5));
});
t('arithmetic + precedence', () => {
  assert.strictEqual(M('1 + 2 * 3'), 7); assert.strictEqual(M('(1 + 2) * 3'), 9);
  assert.strictEqual(M('2 ^ 3 ^ 2'), 512); assert.strictEqual(M('-2 ^ 2'), -4);
  assert.strictEqual(M('10 / 4'), 2.5); assert.strictEqual(M('10 / 0'), null);
  assert.strictEqual(M('SUM([Sales]) / SUM([Qty])'), 10500 / 15);
  assert.strictEqual(M('-SUM([Qty])'), -15);
});
t('DIVIDE / IF / SWITCH / logic', () => {
  near(M('DIVIDE(SUM([Profit]), SUM([Sales]))'), 1550 / 10500);
  assert.strictEqual(M('DIVIDE(1, 0)'), null); assert.strictEqual(M('DIVIDE(1, 0, -1)'), -1);
  assert.strictEqual(M('IF(SUM([Sales]) > 10000, "big", "small")'), 'big');
  assert.strictEqual(M('IF(1 = 2, 1)'), null);
  assert.strictEqual(M('SWITCH(2, 1, "a", 2, "b", "z")'), 'b'); assert.strictEqual(M('SWITCH(9, 1, "a", "z")'), 'z');
  assert.strictEqual(M('SWITCH(TRUE(), 5 < 3, "x", 5 < 9, "y", "z")'), 'y');
  assert.strictEqual(M('AND(1 = 1, 2 > 1)'), true); assert.strictEqual(M('OR(1 = 2, 2 > 1)'), true); assert.strictEqual(M('NOT(1 = 1)'), false);
  assert.strictEqual(M('1 = 1 && 2 = 3 || 4 = 4'), true);
  assert.strictEqual(M('COALESCE(BLANK(), 7)'), 7); assert.strictEqual(M('ISBLANK(BLANK())'), true);
});
t('CALCULATE replaces filters / ALL / IN', () => {
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [City] = "Surat")'), 4000);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [City] = "surat")'), 4000);                       // case-insensitive
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [City] = "Surat", [Product] = "Pen")'), 1000);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [Sales] > 1500)'), 9000);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [City] IN {"Surat", "Vadodara"})'), 4500);
  assert.strictEqual(M('CALCULATE(COUNTROWS(), [Product] <> "Pen")'), 2);
  // inside a visible subset: CALCULATE on the same column REPLACES the existing filter, ALL removes it
  const surat = rows.filter(r => r.City === 'Surat'), fl = [{ cols: new Set(['City']), test: r => r.City === 'Surat' }];
  assert.strictEqual(M('SUM([Sales])', {}, surat, fl), 4000);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), ALL())', {}, surat, fl), 10500);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), ALL([City]))', {}, surat, fl), 10500);
  assert.strictEqual(M('CALCULATE(SUM([Sales]), ALL([Product]))', {}, surat, fl), 4000);          // other column: Surat stays
  assert.strictEqual(M('CALCULATE(SUM([Sales]), [City] = "Rajkot")', {}, surat, fl), 6000);          // replaces Surat
  near(M('DIVIDE(SUM([Sales]), CALCULATE(SUM([Sales]), ALL()))', {}, surat, fl), 4000 / 10500);     // % of total
});
t('measures referencing measures', () => {
  const defs = { 'Total Sales': 'SUM([Sales])', 'Total Profit': 'SUM([Profit])', 'Margin': 'DIVIDE([Total Profit], [Total Sales])' };
  near(M('[Margin]', defs), 1550 / 10500);
  near(M('[Total Sales] * 2', defs), 21000);
  const surat = rows.filter(r => r.City === 'Surat');
  assert.strictEqual(M('[Total Sales]', defs, surat, [{ cols: new Set(['City']), test: r => r.City === 'Surat' }]), 4000);
  assert.strictEqual(M('CALCULATE([Total Sales], [City] = "Rajkot")', defs), 6000);
});
t('circular reference is caught', () => {
  const measures = new Map(); const env = D.newEnv({ colIndex, measures, full: rows, num, date, isNum });
  measures.set('a', { name: 'A', ast: D.parse('[B] + 1') }); measures.set('b', { name: 'B', ast: D.parse('[A] + 1') });
  assert.throws(() => D.evalMeasure(D.compile('[A]', env), env, rows, []), e => e instanceof D.FormulaError && /ircular/.test(e.en));
});
t('iterators SUMX etc', () => {
  assert.strictEqual(M('SUMX([Qty] * 10)'), 150);
  assert.strictEqual(M('SUMX([Sales] - [Profit])'), (1000 - 200) + (3000 - 900) + (2000 - 400) + 4000 + (500 - 50));
  near(M('AVERAGEX([Qty] * 2)'), 6); assert.strictEqual(M('MAXX([Qty] * 2)'), 10); assert.strictEqual(M('MINX([Qty])'), 1);
  assert.strictEqual(M('SUMX(IF([City] = "Surat", [Sales], 0))'), 4000);
});
t('text & date functions', () => {
  assert.strictEqual(M('UPPER("abc") & "-" & LEN("hello")'), 'ABC-5');
  assert.strictEqual(M('LEFT("Surat", 3)'), 'Sur'); assert.strictEqual(M('RIGHT("Surat", 2)'), 'at');
  assert.strictEqual(M('CONCATENATE("a", 1, "b")'), 'a1b'); assert.strictEqual(M('TRIM("  a   b ")'), 'a b');
  assert.strictEqual(M('SELECTEDVALUE([City], "All")'), 'All');
  assert.strictEqual(M('SELECTEDVALUE([City], "All")', {}, rows.filter(r => r.City === 'Surat')), 'Surat');
  assert.strictEqual(M('ROUND(2.5)'), 3); assert.strictEqual(M('ROUND(-2.5)'), -3); assert.strictEqual(M('ROUND(3.14159, 2)'), 3.14);
  assert.strictEqual(M('INT(-1.5)'), -2); assert.strictEqual(M('MOD(7, 3)'), 1); assert.strictEqual(M('POWER(2, 10)'), 1024); assert.strictEqual(M('SQRT(-1)'), null);
  assert.strictEqual(M('MAX(3, 9, 4)'), 9); assert.strictEqual(M('MIN(3, 9, 4)'), 3);
});
t('calculated columns (row level)', () => {
  const env = mk(); const col = f => D.evalColumn(D.compile(f, env), env, rows);
  assert.deepStrictEqual(col('[Sales] - [Profit]'), [800, 2100, 1600, 4000, 450]);
  assert.deepStrictEqual(col('IF([Qty] > 3, "Bulk", "Single")'), ['Single', 'Single', 'Bulk', 'Bulk', 'Single']);
  assert.deepStrictEqual(col('YEAR([Date])'), [2024, 2024, 2024, 2024, 2024]);
  assert.deepStrictEqual(col('MONTHNAME([Date])'), ['Jan', 'Feb', 'Feb', 'Apr', 'May']);
  assert.deepStrictEqual(col('QUARTER([Date])'), [1, 1, 1, 2, 2]);
  assert.deepStrictEqual(col('[City] & " / " & [Product]')[0], 'Surat / Pen');
  const share = col('DIVIDE([Sales], SUM([Sales]))'); near(share.reduce((a, b) => a + b, 0), 1);
  assert.deepStrictEqual(col('COALESCE([Profit], 0)')[3], 0);
});
t('helpful errors', () => {
  const env = mk(); const err = f => { try { D.compile(f, env); } catch (e) { return e; } return null; };
  assert.ok(/Unknown function/.test(err('SUMM([Sales])').en));
  assert.ok(/needs 1 argument/.test(err('SUM([Sales], [Qty])').en));
  assert.ok(/needs a column/.test(err('SUM(5)').en));
  assert.ok(/did you mean \[Sales\]/.test(err('SUM([Sale])').en));
  assert.ok(/No column or measure/.test(err('SUM([Nope])').en));
  assert.ok(/CALCULATE/.test(err('ALL()').en));
  assert.ok(/closing \]/.test(err('SUM([Sales)').en));
  assert.ok(/not closed/.test(err('"abc').en));
  assert.ok(/too early/.test(err('1 +').en));
  assert.ok(/is not a function/.test(err('Sales + 1').en));
  assert.ok(/Write a formula/.test(err('   ').en));
  assert.ok(err('SUM([Sales]) )').pos >= 0 && err('SUM([Sales]) )').gu.length > 0);          // positions + Gujarati messages exist
  // run-time errors
  const e1 = (() => { try { M('[Sales] + 1'); } catch (e) { return e; } })(); assert.ok(/is a column/.test(e1.en));
  const e2 = (() => { try { M('"abc" + 1'); } catch (e) { return e; } })(); assert.ok(/Cannot use the text/.test(e2.en));
});
t('no code execution', () => {
  for (const evil of ['constructor', 'process.exit()', '__proto__', 'alert(1)', 'this.constructor']) assert.throws(() => M(evil));
  assert.strictEqual(M('"constructor"'), 'constructor');
});
t('catalogue is consistent', () => {
  const names = new Set(D.FUNCTIONS.map(f => f.name)); assert.ok(names.size === D.FUNCTIONS.length);
  for (const f of D.FUNCTIONS) { assert.ok(f.sig && f.en && f.gu && f.ex, f.name); { const env = D.newEnv({ colIndex: new Map([...headers, 'Price', 'Order Date'].map(h => [h.toLowerCase(), h])), measures: new Map(), full: rows, num, date, isNum }); assert.doesNotThrow(() => D.compile(f.ex, env), f.name + ': ' + f.ex); } }
});
t('time intelligence', () => {
  const T = [], add = (d, s, c) => T.push({ Date: d, City: c || 'Surat', Product: 'Pen', Sales: s, Profit: 1, Qty: 1 });
  for (let y = 2024; y <= 2025; y++) for (let m = 1; m <= 12; m++) { add(`${y}-${String(m).padStart(2, '0')}-10`, (y - 2023) * 100 + m); add(`${y}-${String(m).padStart(2, '0')}-20`, 1, 'Rajkot'); }
  const d2 = v => { const p = String(v).split('-').map(Number); return new Date(p[0], p[1] - 1, p[2]); };
  const run = (f, test, cols = ['Date']) => { const env = D.newEnv({ colIndex, measures: new Map(), full: T, num, date: d2, isNum }); return D.evalMeasure(D.compile(f, env), env, T.filter(test), [{ cols: new Set(cols), test }]); };
  const mar25 = r => r.Date.startsWith('2025-03'), S = r => r.reduce((a, x) => a + x.Sales, 0), sum = re => S(T.filter(r => re.test(r.Date)));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), SAMEPERIODLASTYEAR([Date]))', mar25), sum(/^2024-03/));
  assert.strictEqual(run('TOTALYTD(SUM([Sales]), [Date])', mar25), sum(/^2025-0[1-3]/));
  assert.strictEqual(run('TOTALYTD(SUM([Sales]), [Date], 3)', mar25), sum(/^2024-(0[4-9]|1)|^2025-0[1-3]/)); // April-March year
  assert.strictEqual(run('TOTALYTD(SUM([Sales]), [Date], 3)', r => r.Date.startsWith('2025-04')), sum(/^2025-04/));
  assert.strictEqual(run('TOTALQTD(SUM([Sales]), [Date])', r => r.Date.startsWith('2025-05')), sum(/^2025-0[45]/));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), PREVIOUSMONTH([Date]))', r => r.Date.startsWith('2025-01')), sum(/^2024-12/));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), PREVIOUSQUARTER([Date]))', mar25), sum(/^2024-1/));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), PREVIOUSYEAR([Date]))', mar25), sum(/^2024/));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), DATEADD([Date], -2, MONTH))', mar25), sum(/^2025-01/));
  assert.strictEqual(run('CALCULATE(SUM([Sales]), DATESINPERIOD([Date], 3, MONTH))', mar25), sum(/^2025-0[1-3]/));
  assert.strictEqual(run('DIVIDE(1, CALCULATE(SUM([Sales]), SAMEPERIODLASTYEAR([Date])))', () => true), null); // two years selected: no single last year
  const both = r => mar25(r) && r.City === 'Surat', env = D.newEnv({ colIndex, measures: new Map(), full: T, num, date: d2, isNum }); // other filters stay
  assert.strictEqual(D.evalMeasure(D.compile('CALCULATE(SUM([Sales]), SAMEPERIODLASTYEAR([Date]))', env), env, T.filter(both), [{ cols: new Set(['Date']), test: mar25 }, { cols: new Set(['City']), test: r => r.City === 'Surat' }]), 103);
  assert.throws(() => run('SAMEPERIODLASTYEAR([Date])', mar25), /inside CALCULATE/); assert.throws(() => run('CALCULATE(SUM([Sales]), DATEADD([Date], 1, DAY))', mar25));
});
t('rank', () => {
  const byCity = c => { const f = r => r.City === c, env = mk(); return D.evalMeasure(D.compile('RANKX([City], SUM([Sales]))', env), env, rows.filter(f), [{ cols: new Set(['City']), test: f }]); };
  assert.deepStrictEqual(['Rajkot', 'Surat', 'Vadodara'].map(byCity), [1, 2, 3]); assert.strictEqual(M('RANKX([City], SUM([Sales]))'), null);
});
console.log(n + ' engine test groups passed');
