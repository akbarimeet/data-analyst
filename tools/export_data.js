// Writes the sample data to data/*.csv.   Run:  node tools/export_data.js
const fs = require('fs'), path = require('path'), root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'frontend', 'index.html'), 'utf8');
const S = new Function(html.slice(html.indexOf('// <sample-data>'), html.indexOf('// </sample-data>')) + '\nreturn DWSample;')();
const csv = rows => { const h = Object.keys(rows[0]), q = v => (/[",\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : v); return [h.join(','), ...rows.map(r => h.map(k => q(r[k])).join(','))].join('\n') + '\n'; };
const out = (n, r) => { fs.writeFileSync(path.join(root, 'data', n), csv(r)); console.log(n, r.length, 'rows'); };
const s = S.star(); out('orders.csv', s.orders); out('customers.csv', s.customers); out('products.csv', s.products); out('sales_messy.csv', S.make().rows);
