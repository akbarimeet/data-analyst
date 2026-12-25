// Runs the analyst engine outside the browser and prints its results as JSON.   Run:  node tools/analyse.js
// tests/test_crosscheck.py uses it to compare every headline number with pandas and SQL.
const fs = require('fs'), path = require('path'), html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const part = n => html.slice(html.indexOf(`// <${n}>`), html.indexOf(`// </${n}>`));
const { A, S } = new Function(part('analyst-engine') + '\n' + part('sample-data') + '\nreturn { A: DWAnalyst, S: DWSample };')();
const NUM = ['Quantity', 'Unit Price', 'Discount %', 'Sales', 'Cost', 'Profit'];
const H = { type: h => (h === 'Order Date' ? 'date' : NUM.includes(h) ? 'num' : 'cat'), isId: h => / ID$/.test(h), num: v => (v === '' || v === null || v === undefined || isNaN(+v) ? null : +v), date: v => { const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(v); return m ? new Date(+m[1], m[2] - 1, +m[3]) : null; } };
function clean() { // the same steps as the Cleaning tab: trim, one spelling per name, no exact duplicates, and the one typo confirmed
  const { headers, rows } = S.make(); let r = rows.map(x => Object.fromEntries(headers.map(h => [h, typeof x[h] === 'string' ? x[h].trim() : x[h]])));
  const V = A.variants(r, ['Segment', 'City', 'Region', 'Channel', 'Category', 'Product']); [...V.same, ...V.maybe].forEach(v => r.forEach(x => { if (v.from.includes(x[v.col])) x[v.col] = v.to; }));
  const seen = new Set(); r = r.filter(x => { const k = JSON.stringify(x); return seen.has(k) ? false : seen.add(k); }); return { headers, rows: r, V };
}
module.exports = { A, S, H, clean };
if (require.main === module) {
  const { headers, rows } = clean(), R = A.roles(headers, rows, H), fr = A.frame(rows, R, H), x = A.analyse(fr);
  if (x.rfm) x.rfm.list = undefined; process.stdout.write(JSON.stringify({ rows, x }));
}
